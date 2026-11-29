"""Turn a route (a list of stations) into rider directions: which line to ride, and where to change.

A route from metro/rerouting.py is just station IDs in order. Riders think in rides instead:
"take the A Line 19 stops, change at 7th Street / Metro Center, take the B or D Line 3 stops".
Each segment in the network remembers every line that runs on it (graph.py, "routes"), so we
group consecutive segments into legs that one line can cover.

How a leg is chosen: keep riding while at least one line serves every segment so far, and
start a new leg (a change of trains) only when no line continues. This greedy rule gives the
fewest changes for that route: staying on a train as long as possible never forces an extra
change later.

Two limits worth knowing: the route itself is picked by minutes (rerouting.py), not by how few
changes it needs; and the network is undirected, so a one-way loop (Downtown Long Beach on the
A Line) can be ridden "backwards" on paper.
"""

from __future__ import annotations

from typing import List, Sequence, Tuple

import networkx as nx


def route_legs(G: nx.Graph, path: Sequence[str]) -> List[dict]:
    """Split a route into legs, one per ride without changing trains.

    Each leg is a dict:
        lines     every line that covers the whole leg, sorted (usually one; two when lines share track)
        stations  the stations of the leg, first to last (the change station ends one leg and starts the next)
        minutes   riding time for the leg
    """
    legs: List[dict] = []
    for a, b in zip(path, path[1:]):
        # A segment with no line name gets its own leg (empty "lines"): we can't tell the rider
        # to stay on a train nobody can name.
        segment_lines = set(G[a][b].get("routes") or ())
        minutes = G[a][b]["weight"]
        if legs and legs[-1]["_lines"] & segment_lines:
            leg = legs[-1]
            leg["_lines"] &= segment_lines   # only the lines that also run this segment
            leg["stations"].append(b)
            leg["minutes"] += minutes
        else:
            legs.append({"_lines": segment_lines, "stations": [a, b], "minutes": minutes})
    return [{"lines": sorted(leg["_lines"]), "stations": leg["stations"], "minutes": float(leg["minutes"])} for leg in legs]


def route_changes(route: Sequence[str], detour: Sequence[str]) -> Tuple[List[str], List[str]]:
    """Stations the detour skips (on the normal route only) and adds (on the detour only), in route order."""
    on_detour, on_route = set(detour), set(route)
    return [s for s in route if s not in on_detour], [s for s in detour if s not in on_route]
