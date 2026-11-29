"""Detour LA web app (the repo and code are named metro-breakdown).

Run from the project folder:  streamlit run app.py

Tabs:
- "Get around a closure" (trip planner, US-1, US-2): directions, and the detour or "Unreachable".
- "Stations LA can't lose" (critical stations, US-3): betweenness, single points of failure, and
  what one closure splits.
- "How much can it take?" (stress test, US-4): random failures vs. targeted attacks on the hubs.

Tab names and text are written for riders; each tab ends with a short "How it works" line that
names the CECS 427 method behind it.

The app only shows results. All network logic lives in src/metro/ and has its own tests.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Iterable, List, Optional

import networkx as nx
import plotly.graph_objects as go
import streamlit as st

APP_NAME = "Detour LA"   # the name people see; the repo and code keep "metro-breakdown"
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from metro.centrality import pieces_after_closing, single_points_of_failure, top_stations  # noqa: E402
from metro.directions import route_changes, route_legs, station_lines, stations_on_trip  # noqa: E402
from metro.gtfs import load_network  # noqa: E402
from metro.resilience import breakdown_curve, removal_order  # noqa: E402
from metro.rerouting import reroute  # noqa: E402

SOURCES = {
    "LA Metro rail": ROOT / "data" / "raw" / "gtfs_rail.zip",
    "Sample network": ROOT / "data" / "sample" / "gtfs",
}


@st.cache_resource(show_spinner="Loading the network...")
def get_network(path: str) -> nx.Graph:
    """Load a network once and reuse it on every click (loading LA data takes a moment)."""
    return load_network(path)


def minutes_text(minutes: float) -> str:
    """Minutes for display: "62 min", or "40.5 min" when a trip ends in a half minute.

    Some LA segments take 1.5 or 2.5 minutes. Showing the half keeps the numbers adding up
    (40.5 + 3 = 43.5); rounding each one on its own could show 40 + 3 = 44.
    """
    minutes = round(minutes, 1)
    return f"{minutes:.0f} min" if minutes == int(minutes) else f"{minutes:.1f} min"


def name(G: nx.Graph, station: str) -> str:
    return G.nodes[station].get("name", station)


@st.cache_resource(show_spinner="Finding the critical stations...")
def get_critical(path: str) -> tuple:
    """Every station ranked by betweenness, plus the single points of failure (computed once)."""
    G = get_network(path)
    return top_stations(G, G.number_of_nodes()), single_points_of_failure(G)


# One color per piece after a closure, largest piece first.
PIECE_COLORS = ["#2ca02c", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22", "#7f7f7f"]


def base_map(G: nx.Graph, show_stations: bool = True) -> go.Figure:
    """Map with every rail segment in grey, and (optionally) every station."""
    fig = go.Figure()

    # All segments in one grey trace. None between segments lifts the pen.
    lats, lons = [], []
    for u, v in G.edges():
        lats += [G.nodes[u]["lat"], G.nodes[v]["lat"], None]
        lons += [G.nodes[u]["lon"], G.nodes[v]["lon"], None]
    fig.add_trace(go.Scattermap(lat=lats, lon=lons, mode="lines", line=dict(width=2, color="#b0b0b0"),
                                hoverinfo="skip", name="Track"))

    if show_stations:
        stations = list(G.nodes())
        fig.add_trace(go.Scattermap(
            lat=[G.nodes[s]["lat"] for s in stations], lon=[G.nodes[s]["lon"] for s in stations],
            mode="markers", marker=dict(size=7, color="#707070"),
            text=[name(G, s) for s in stations], hoverinfo="text", name="Stations",
        ))
    return fig


def add_closed(fig: go.Figure, G: nx.Graph, closed: Iterable[str]) -> None:
    closed = list(closed)
    if closed:
        fig.add_trace(go.Scattermap(
            lat=[G.nodes[s]["lat"] for s in closed], lon=[G.nodes[s]["lon"] for s in closed],
            mode="markers", marker=dict(size=14, color="#d62728"),
            text=[f"{name(G, s)} (closed)" for s in closed], hoverinfo="text", name="Closed",
        ))


def finish_map(fig: go.Figure, G: nx.Graph, focus: Optional[Iterable[str]] = None) -> go.Figure:
    """Center and zoom the map on the focus stations (a trip), or on the whole network."""
    stations = list(focus) if focus else list(G.nodes())
    lats = [G.nodes[s]["lat"] for s in stations]
    lons = [G.nodes[s]["lon"] for s in stations]
    # Each zoom level doubles the scale. These constants fit the box into the 550 px tall map
    # with a margin (checked by eye on LA: the whole network lands near zoom 9).
    lat_span = max(max(lats) - min(lats), 0.005)
    lon_span = max(max(lons) - min(lons), 0.005)
    zoom = min(math.log2(258 / lat_span), math.log2(562 / lon_span))
    fig.update_layout(
        map=dict(
            style="open-street-map",
            center=dict(lat=(min(lats) + max(lats)) / 2, lon=(min(lons) + max(lons)) / 2),
            zoom=min(14.0, max(8.5, zoom)),
        ),
        margin=dict(l=0, r=0, t=0, b=0),
        height=550,
        legend=dict(x=0.01, y=0.99, bgcolor="rgba(255,255,255,0.85)", font=dict(color="#222222")),
    )
    return fig


def route_map(
    G: nx.Graph,
    route: Optional[List[str]] = None,
    detour: Optional[List[str]] = None,
    closed: Iterable[str] = (),
) -> go.Figure:
    """Map of every segment and station, with the route, detour and closed stations on top."""
    fig = base_map(G)
    for path, color, label, width in [(route, "#1f77b4", "Normal route", 9), (detour, "#ff7f0e", "Detour", 4)]:
        if path:
            fig.add_trace(go.Scattermap(
                lat=[G.nodes[s]["lat"] for s in path], lon=[G.nodes[s]["lon"] for s in path],
                # The normal route is drawn wider so it still shows under the detour.
                mode="lines+markers", line=dict(width=width, color=color), marker=dict(size=width + 4, color=color),
                text=[name(G, s) for s in path], hoverinfo="text", name=label,
            ))

    add_closed(fig, G, closed)
    return finish_map(fig, G, focus=map_focus(route, detour, closed))


def map_focus(route: Optional[List[str]], detour: Optional[List[str]], closed: Iterable[str]) -> Optional[List[str]]:
    """Which stations the map zooms to: the part of the trip that changes when there is a
    detour (so it isn't a smudge on a city-wide map), otherwise the whole trip."""
    if not route:
        return None
    if not detour or detour == route:
        return list(route) + list(closed)
    skipped, added = route_changes(route, detour)
    first = min(route.index(s) for s in skipped) if skipped else 0
    last = max(route.index(s) for s in skipped) if skipped else len(route) - 1
    # The changed stations, plus one station on each side where the two routes meet again.
    # Only closures on this route count; one across town would zoom the map back out.
    return route[max(0, first - 1): last + 2] + list(added) + [s for s in closed if s in route]


# Badge color for each line in the directions (LA lines by letter, sample lines by name).
LINE_COLORS = {"A": "blue", "B": "red", "C": "green", "D": "violet", "E": "yellow", "K": "orange",
               "Red": "red", "Blue": "blue", "Green": "green", "Gold": "yellow"}


def line_badge(line: str) -> str:
    """'Metro A Line' -> a blue 'A Line' badge (Streamlit markdown)."""
    label = line.removeprefix("Metro ").strip()
    color = LINE_COLORS.get(label.split()[0], "gray")
    return f":{color}-badge[{label}]"


def short_name(G: nx.Graph, station: str) -> str:
    """Station name without the trailing word "Station", for sentences that list several."""
    return name(G, station).removesuffix(" Station")


def name_list(names: List[str]) -> str:
    """["A"] -> "A"; ["A", "B"] -> "A and B"; ["A", "B", "C"] -> "A, B and C"."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def what_changes(G: nx.Graph, route: List[str], detour: List[str]) -> str:
    """One plain sentence comparing the two routes, built only from the parts that apply."""
    skipped, added = route_changes(route, detour)
    parts = []
    if skipped:
        parts.append("skips " + name_list([short_name(G, s) for s in skipped]))
    if added:
        parts.append("goes through " + name_list([short_name(G, s) for s in added]) + " instead")
    return "**What changes:** the detour " + (", and ".join(parts) or "uses the same stations") + "."


def show_directions(G: nx.Graph, path: List[str], title: str) -> None:
    """A route as rides and changes, like a transit app, with every stop tucked into an expander."""
    if len(path) < 2:
        return
    legs = route_legs(G, path)
    changes = len(legs) - 1
    st.markdown(f"**{title}** · "
                + ("no change of trains" if changes == 0 else f"{changes} change{'s' if changes > 1 else ''} of trains"))
    for i, leg in enumerate(legs):
        first, last = leg["stations"][0], leg["stations"][-1]
        stops = len(leg["stations"]) - 1
        if i:
            st.caption(f"Change trains at {name(G, first)}")
        st.markdown(
            (" or ".join(line_badge(l) for l in leg["lines"]) or ":gray-badge[Unknown line]")
            + f" {name(G, first)} → {name(G, last)}  \n"
            + f"{stops} stop{'s' if stops != 1 else ''} · {minutes_text(leg['minutes'])}"
        )
    with st.expander(f"All {len(path)} stations"):
        st.markdown("\n".join(f"{i}. {name(G, s)}" for i, s in enumerate(path, 1)))


def pieces_map(G: nx.Graph, pieces: List[set], closed: str) -> go.Figure:
    """Map with each piece left after a closure in its own color, and the closed station in red."""
    fig = base_map(G, show_stations=False)
    for i, piece in enumerate(pieces):
        stations = sorted(piece)
        fig.add_trace(go.Scattermap(
            lat=[G.nodes[s]["lat"] for s in stations], lon=[G.nodes[s]["lon"] for s in stations],
            mode="markers", marker=dict(size=9, color=PIECE_COLORS[i % len(PIECE_COLORS)]),
            text=[name(G, s) for s in stations], hoverinfo="text",
            name=f"Piece {i + 1} ({len(piece)} station{'' if len(piece) == 1 else 's'})",
        ))
    add_closed(fig, G, [closed])
    return finish_map(fig, G)


def trip_planner(G: nx.Graph, source: str) -> None:
    key = "sample" if source == "Sample network" else "la"
    options = sorted(G.nodes(), key=lambda s: name(G, s))

    st.caption("Pick your trip. If a station is closed, we'll find the fastest way around it "
               "and tell you how much time it adds.")
    col1, col2 = st.columns(2)
    start = col1.selectbox("From", options, index=None, placeholder="Choose a station",
                           format_func=lambda s: name(G, s), key=f"start_{key}")
    end = col2.selectbox("To", options, index=None, placeholder="Choose a station",
                         format_func=lambda s: name(G, s), key=f"end_{key}")

    if start is None or end is None:
        st.info("Choose where you're starting and where you're going.")
        st.plotly_chart(route_map(G), width="stretch")
        return
    if start == end:
        st.info("Pick two different stations.")
        st.plotly_chart(route_map(G), width="stretch")
        return

    # Only stations on this trip (or its detours) can change it, so only those are offered.
    closed_key = f"closed_{key}"
    on_trip = stations_on_trip(G, start, end, st.session_state.get(closed_key, []))
    st.session_state[closed_key] = [s for s in st.session_state.get(closed_key, []) if s in on_trip]
    closed = st.multiselect(
        "Closed stations on your trip", sorted(on_trip, key=lambda s: name(G, s)),
        format_func=lambda s: name(G, s), key=closed_key, placeholder="None: pick any that are closed",
        help="Only stations on your route, or on its detour, are listed. Closing any other "
             "station doesn't change this trip.",
    )

    result = reroute(G, start, end, closed)
    original, alternative = result["original"], result["alternative"]

    if original is None:
        st.error("These stations aren't connected, even with nothing closed.")
        return

    route, minutes = original
    detour = None
    if not closed:
        st.metric("Fastest route", minutes_text(minutes))
    else:
        col1, col2 = st.columns(2)
        col1.metric("Normal route", minutes_text(minutes))
        if alternative is None:
            st.error(
                f"Unreachable: with {', '.join(name(G, s) for s in closed)} closed, there is no way "
                f"from {name(G, start)} to {name(G, end)}. The closure cuts this trip off."
            )
        else:
            detour, new_minutes = alternative
            extra = result["extra_minutes"]
            if round(extra, 1) == 0:
                # An equally fast way around (a tie): show it without a red arrow.
                col2.metric("With closures", minutes_text(new_minutes), delta="No change", delta_color="off")
            else:
                col2.metric("With closures", minutes_text(new_minutes),
                            delta="+" + minutes_text(extra), delta_color="inverse")

    if detour and detour != route:
        st.info(what_changes(G, route, detour))
        left, right = st.columns(2)
        with left:
            show_directions(G, route, "Normal route")
        with right:
            show_directions(G, detour, "Detour")
    else:
        # No detour to compare: no closures, the trip is cut off, or (rarely) the detour is
        # an equally fast route through the same stations.
        show_directions(G, route, "Directions" if not closed else "Normal route")
        detour = None
    st.plotly_chart(route_map(G, route=route, detour=detour, closed=closed), width="stretch")


def critical_stations(G: nx.Graph, source: str) -> None:
    key = "sample" if source == "Sample network" else "la"
    ranked, spof = get_critical(str(SOURCES[source]))
    n = G.number_of_nodes()

    st.caption("Where the most routes pass through, and which stations have no backup route.")
    st.subheader("Where routes pass through")
    st.caption("The stations that the most station-to-station routes pass through. Close one of "
               "these and the most routes have to change.")
    k = st.slider("How many stations", 1, min(20, n), min(10, n), key=f"k_{key}")
    st.dataframe(
        [{"Rank": i + 1, "Station": station_name, "Routes that pass through": f"{score:.1%}"}
         for i, (_, station_name, score) in enumerate(ranked[:k])],
        hide_index=True,
    )

    st.subheader("No backup route")
    st.caption("Close any one of these and some riders have no rail route left at all.")
    col1, col2 = st.columns(2)
    col1.metric("Stations with no backup", f"{len(spof['stations'])} of {n}")
    col2.metric("Track sections with no backup", f"{len(spof['segments'])} of {G.number_of_edges()}")
    no_backup = sorted(spof["stations"], key=lambda s: name(G, s))
    with st.expander(f"All {len(no_backup)} stations with no backup"):
        st.markdown("\n".join(
            f"{i}. {name(G, s)} " + " ".join(line_badge(l) for l in station_lines(G, s))
            for i, s in enumerate(no_backup, 1)
        ) or "None: every station has a way around it.")

    st.subheader("What if this station closed?")
    options = sorted(G.nodes(), key=lambda s: name(G, s))
    busiest = ranked[0][0]
    closed = st.selectbox("Station", options, index=options.index(busiest),
                          format_func=lambda s: name(G, s), key=f"close_{key}")
    pieces = pieces_after_closing(G, closed)
    counts = [str(len(p)) for p in pieces]
    sizes = counts[0] if len(counts) == 1 else ", ".join(counts[:-1]) + " and " + counts[-1]
    if len(pieces) == 1:
        st.success(f"Closing {name(G, closed)} leaves the network in one piece ({sizes} stations).")
    else:
        st.warning(f"Closing {name(G, closed)} splits the network into {len(pieces)} pieces: "
                   f"{sizes} stations. Riders can't travel between pieces.")
    st.plotly_chart(pieces_map(G, pieces, closed), width="stretch")


# Label and color for each strategy on the chart.
STRESS_LINES = [
    ("random", "Bad luck (random)", "Bad luck: random closures (average of 20 runs)", "#7f7f7f"),
    ("degree", "Biggest hubs first", "Biggest hubs first (most connections)", "#ff7f0e"),
    ("betweenness", "Key crossroads first", "Key crossroads first (most routes through)", "#d62728"),
]


@st.cache_data(show_spinner="Closing stations...")
def get_curve(path: str, k: int, strategy: str, seed: int) -> List[float]:
    """Breakdown curve for one strategy (cached, so switching tabs doesn't recompute it)."""
    return breakdown_curve(get_network(path), k, strategy, seed=seed)


def stress_test(G: nx.Graph, source: str) -> None:
    key = "sample" if source == "Sample network" else "la"
    path = str(SOURCES[source])
    n = G.number_of_nodes()

    st.caption("What happens if stations close one after another? Compare bad luck (random "
               "closures) with closures that hit the biggest hubs first.")
    col1, col2 = st.columns(2)
    k = col1.slider("Stations to close", 1, min(30, n), min(10, n // 2), key=f"kstress_{key}")
    seed = int(col2.number_input("Scenario number", 0, 9999, 0, key=f"seed_{key}",
                                 help="Each number gives a different batch of 20 random closure "
                                      "orders, averaged. Only the bad-luck line changes, and the "
                                      "same number always gives the same result."))

    curves = {strategy: get_curve(path, k, strategy, seed) for strategy, _, _, _ in STRESS_LINES}

    st.write(f"**Stations still in the biggest connected group after {k} closures:**")
    cols = st.columns(3)
    for col, (strategy, short, _, _) in zip(cols, STRESS_LINES):
        col.metric(short, f"{curves[strategy][-1]:.0%}")

    fig = go.Figure()
    for strategy, _, label, color in STRESS_LINES:
        fig.add_trace(go.Scatter(
            x=list(range(k + 1)), y=[share * 100 for share in curves[strategy]],
            mode="lines+markers", name=label, line=dict(color=color, width=3),
        ))
    fig.update_layout(
        xaxis_title="Stations closed", yaxis_title="Stations in the biggest connected group (%)",
        yaxis=dict(range=[0, 105]), height=450, margin=dict(l=0, r=0, t=10, b=0),
        legend=dict(x=0.99, y=0.99, xanchor="right", bgcolor="rgba(255,255,255,0.85)",
                    font=dict(color="#222222")),
    )
    st.plotly_chart(fig, width="stretch")

    with st.expander("Which stations close first when the hubs are hit"):
        for strategy, short, _, _ in STRESS_LINES[1:]:
            order = removal_order(G, k, strategy)
            st.write(f"**{short}:** " + " > ".join(name(G, s) for s in order))


# The CECS 427 method behind each tab, shown in small print at the bottom of the tab.
HOW_IT_WORKS = {
    "trips": "How it works: the fastest route is a weighted shortest path (Dijkstra's algorithm "
             "in NetworkX), with each track section weighted by its scheduled minutes.",
    "critical": "How it works: betweenness centrality (the share of fastest routes between other "
                "stations that pass through each one) for where routes pass through; articulation "
                "points and bridges for stations and track sections with no backup (NetworkX).",
    "stress": "How it works: after each closure we measure the largest connected component (the "
              "biggest group of stations riders can still travel between) as a share of all "
              "stations. Bad luck is the average of 20 random closure orders; the hub scenarios "
              "re-pick the top station by degree or betweenness centrality after every closure.",
}


def main() -> None:
    st.set_page_config(page_title=APP_NAME, layout="wide")
    st.title(APP_NAME)
    st.markdown("**Station closed? Find the fastest way around it, see which stations LA's rail "
                "network can't lose, and find out how much it can take.**")
    st.caption("Independent project; not affiliated with LA Metro.")

    la_ready = SOURCES["LA Metro rail"].exists()
    source = st.sidebar.radio("Network", list(SOURCES), index=0 if la_ready else 1, key="source")
    if source == "LA Metro rail" and not la_ready:
        st.sidebar.warning("LA data not downloaded yet. Run `python scripts/fetch_gtfs.py`, "
                           "then refresh. Showing the sample network for now.")
        source = "Sample network"
    G = get_network(str(SOURCES[source]))
    st.sidebar.caption("Schedule data from LA Metro (GTFS)." if source == "LA Metro rail"
                       else "Made-up sample network used for testing.")
    st.sidebar.write(f"{G.number_of_nodes()} stations, {G.number_of_edges()} track sections")

    trips, critical, stress = st.tabs(["Get around a closure", "Stations LA can't lose", "How much can it take?"])
    for tab, show, how in [(trips, trip_planner, HOW_IT_WORKS["trips"]),
                           (critical, critical_stations, HOW_IT_WORKS["critical"]),
                           (stress, stress_test, HOW_IT_WORKS["stress"])]:
        with tab:
            show(G, source)
            st.caption(how)   # always shown, even before a trip is picked


if __name__ == "__main__":  # streamlit run sets this; lets tests import minutes_text
    main()
