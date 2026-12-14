# Detour LA

**Find your way when an LA rail station closes, and see which stations the network depends on most.**

Repository and code name: `metro-breakdown`. A student project, not affiliated with LA Metro.

CECS 427 Dynamic Networks · California State University, Long Beach · Fall 2026

> **Status: in development.** The real LA Metro rail network loads. Rerouting around closed stations,
> critical-station analysis, and the stress test work and are tested, each with its own tab in the app (see [Roadmap](#roadmap)).

---

## Overview

When a rail station closes because of an outage, an emergency, or maintenance, riders lose
their usual route, and parts of the network can be cut off entirely. Detour LA models
LA Metro's rail system as a network and uses graph algorithms to show how a closure affects
riders and which stations the system depends on most.

### Questions it answers

| Audience | Question | Network method |
|----------|----------|----------------|
| Riders | *"My station is closed. What's my new route, and how much longer will it take?"* | Weighted shortest paths |
| Transit planners | *"Which stations are single points of failure?"* | Betweenness centrality, articulation points, bridges |
| Transit planners | *"Does the network survive random failures better than a targeted disruption of its hubs?"* | Connected components and breakdown curves |

## How the network is modeled

| Element | Represents | Details |
|---------|------------|---------|
| **Node** | A rail station | Name and location (latitude, longitude). Multi-line stations such as 7th St/Metro Center are a single node, so transfers are possible. |
| **Edge** | A rail segment between two consecutive stations | Weighted by scheduled travel time in minutes, and labeled with every line that uses it. |

The network is undirected (trains run both ways) and built with [NetworkX](https://networkx.org).
The data is LA Metro's public rail schedule in the standard [GTFS](https://gtfs.org/schedule/reference/) format.

## Getting started

**Requirements:** Python 3.11+ and Git, on Windows, macOS, or Linux. No accounts or API keys.

```bash
git clone https://github.com/nathansalzr/metro-breakdown.git
cd metro-breakdown
python -m venv .venv
```

Activate the virtual environment, then install the dependencies:

| Windows (PowerShell) | macOS / Linux |
|----------------------|---------------|
| `.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |

```bash
pip install -r requirements-dev.txt
```

Run the tests (all should pass):

```bash
python -m pytest -v
```

Start the app (it opens in your browser at http://localhost:8501):

```bash
python scripts/fetch_gtfs.py   # once, to download the LA data; without it the app uses the sample network
streamlit run app.py
```

`.streamlit/config.toml` keeps the app on your own computer (other devices on the same Wi-Fi
can't open it) and turns off Streamlit's usage statistics and its first-run email question.

## Development phases

Each phase builds on the one before it. Run them in order to follow how the project was built.

### Phase 1: Network foundation

The network is a NetworkX graph. `src/metro/graph.py` adds two transit-specific rules:

- `add_segment(G, u, v, minutes, route)` connects two stations. When several lines share a segment, it keeps the fastest time and records every line.
- `close_stations(G, closed)` returns a copy of the network without the given stations, leaving the original unchanged.

**Try it** (from the project folder, in `python`):

```python
import sys; sys.path.insert(0, "src")
import networkx as nx
from metro.graph import add_segment, close_stations

G = nx.Graph()
add_segment(G, "A", "B", 3, route="Red")
add_segment(G, "B", "C", 4, route="Red")
add_segment(G, "C", "D", 2, route="Red")
add_segment(G, "B", "E", 5, route="Blue")

nx.shortest_path(G, "A", "E", weight="weight")   # ['A', 'B', 'E']
sorted(nx.articulation_points(G))                # single points of failure: ['B', 'C']
list(nx.connected_components(close_stations(G, ["B"])))  # closing B splits the network in 3
```

Tests: `tests/test_graph.py`

### Phase 2: Load LA Metro's schedule

`src/metro/gtfs.py` turns a GTFS schedule into the network with `load_network(path)`:

- Keeps rail lines only (light rail and subway); buses are dropped.
- Merges each station's platforms into one node, and merges stations less than 100 m apart
  (LA lists Expo / Crenshaw twice, once for the E Line and once for the K Line).
- Builds a segment from each pair of consecutive stops; its weight is the median travel time in minutes.

`data/sample/gtfs/` is a made-up 10-station network used to test those rules
(`tests/test_gtfs.py`). Each rule has a matching test.

**Load the real network:**

```bash
python scripts/fetch_gtfs.py        # downloads LA Metro's rail schedule (~1.6 MB) to data/raw/
python scripts/inspect_network.py   # builds the network and prints a sanity report
```

Expected: about 110 stations, 112 segments, 6 lines (A, B, C, D, E, K), 1 connected piece, and
no duplicate stations. Run `python scripts/inspect_network.py --gtfs data/sample/gtfs` to see the
same report for the sample network.

### Phase 3: Trip planning and rerouting

`src/metro/rerouting.py` answers the rider's question with NetworkX's weighted shortest path:

- `find_route(G, start, end)` returns the fastest route and its minutes, or `None` if there is no route.
- `reroute(G, start, end, closed)` compares the normal route with the route after closing stations and reports the added minutes, or `None` when the trip becomes impossible.

**Try it** (sample network, in `python`):

```python
import sys; sys.path.insert(0, "src")
from metro.gtfs import load_network
from metro.rerouting import reroute

G = load_network("data/sample/gtfs")
reroute(G, "A", "G", ["C"])   # closing Cedar Junction: 10 -> 13 minutes, +3
```

Tests: `tests/test_rerouting.py`. App: the **Get around a closure** tab (see [Start the app](#getting-started)).

### Phase 4: Critical stations

`src/metro/centrality.py` answers the planner's question:

- `top_stations(G, k)` ranks stations by betweenness centrality: how many fastest routes pass through each one.
- `single_points_of_failure(G)` lists the stations (articulation points) and segments (bridges) whose closure splits the network.
- `pieces_after_closing(G, station)` shows the separate pieces left after closing one station, largest first.

**Try it** (sample network, in `python`):

```python
import sys; sys.path.insert(0, "src")
from metro.gtfs import load_network
from metro.centrality import top_stations, pieces_after_closing

G = load_network("data/sample/gtfs")
top_stations(G, 3, normalized=False)   # Cedar Junction 20, Birch 14, Ginkgo 14
pieces_after_closing(G, "C")           # Fir is cut off from the other 8 stations
```

On LA data the top 3 are 7th St/Metro Center, Pico, and Union Station.
69 of 110 stations are single points of failure (articulation points), and 70 of 112 segments
are bridges. Tests: `tests/test_centrality.py`. App: the **Stations LA can't lose** tab.

### Phase 5: Stress test

`src/metro/resilience.py` compares random failures with a targeted attack on the hubs:

- `breakdown_curve(G, k, strategy, seed=0)` closes k stations one at a time and returns the share of
  stations still in the largest connected piece after each closure (k + 1 numbers, starting at 1.0).
- Strategies: `"random"` (average of 20 runs; the same seed gives the same curve), `"degree"` (most
  connections first), and `"betweenness"` (busiest station first). The targeted ones re-pick after every closure.
- `removal_order(G, k, strategy)` lists the stations a targeted strategy closes, in order.

**Try it** (sample network, in `python`):

```python
import sys; sys.path.insert(0, "src")
from metro.gtfs import load_network
from metro.resilience import breakdown_curve

G = load_network("data/sample/gtfs")
breakdown_curve(G, 1, "betweenness")   # [1.0, 0.8]: closing Cedar Junction cuts off Fir
```

On LA data, after 10 closures the largest piece holds 44% of stations under random failures (seed 0),
18% when the most-connected stations go first, and 10% when the busiest stations go first.
Tests: `tests/test_resilience.py`. App: the **How much can it take?** tab.

### Phase 6: The app

`app.py` puts phases 3 to 5 on one page (`streamlit run app.py`; see [Getting started](#getting-started)).
The sidebar picks the LA network or the sample network. The app only displays results; all
network logic stays in `src/metro/`.

| Tab | What you do | What you see |
|-----|-------------|--------------|
| Get around a closure (trip planner) | Pick From and To (both start blank), then any closed stations; only stations on the trip or its detour are offered | Step-by-step directions (which line, where to change), the normal route and the detour side by side with what changes, or "Unreachable", and a map zoomed to the change |
| Stations LA can't lose (critical stations) | Pick how many stations to rank, and one station to close | Where routes pass through (betweenness), every station with no backup route (articulation points) listed with its lines, and the pieces a closure leaves |
| How much can it take? (stress test) | Pick how many stations to close, and a scenario number (random seed) | Three breakdown curves on one chart (bad luck, biggest hubs first, key crossroads first), and which stations the hub scenarios close |

Tests: `tests/test_app.py` drives each tab on the sample network with Streamlit's AppTest.

**Screenshots** (LA data, the demo scenarios; in `docs/screenshots/`):

| Scenario | What it shows |
|----------|---------------|
| [Plan a trip](docs/screenshots/1-trip-planner.jpg) | Downtown Long Beach to Union Station: 62 minutes; A Line, change at 7th St/Metro Center, then B or D Line |
| [Close Pershing Square](docs/screenshots/2-closure-pershing-square.jpg) | Same trip: 65 minutes (+3). The detour stays on the A Line through Grand Ave Arts/Bunker Hill and Little Tokyo; normal route and detour side by side |
| [Close 7th St/Metro Center](docs/screenshots/3-closure-7th-st-unreachable.jpg) | Same trip becomes Unreachable: a single point of failure |
| [Stations LA can't lose](docs/screenshots/4-critical-stations.jpg) | Busiest stations; closing 7th St/Metro Center splits the network into 59, 35, and 15 stations |
| [How much can it take?](docs/screenshots/5-stress-test.jpg) | After 10 closures: bad luck (random) 44%, biggest hubs first 18%, key crossroads first 10% |

**Team guide:** [docs/ROADMAP.md](docs/ROADMAP.md) walks through every use case: what it does, the files,
the steps, and how we know it's done.

## Project structure

```
metro-breakdown/
├── app.py                  Streamlit app: streamlit run app.py
├── .streamlit/config.toml  App settings (localhost only, no usage statistics)
├── src/metro/
│   ├── graph.py            Phase 1: add_segment, close_stations
│   ├── gtfs.py             Phase 2: load_network (GTFS schedule -> network)
│   ├── rerouting.py        Phase 3: find_route, reroute
│   ├── directions.py       Phase 6: route_legs, route_changes (directions for the app)
│   ├── centrality.py       Phase 4: top_stations, single_points_of_failure, pieces_after_closing
│   └── resilience.py       Phase 5: breakdown_curve, removal_order
├── scripts/
│   ├── fetch_gtfs.py       Download LA Metro's rail schedule
│   └── inspect_network.py  Sanity report for a loaded network
├── data/sample/gtfs/       Made-up 10-station network for tests
├── docs/ROADMAP.md         Use-case walkthrough for the team
├── docs/screenshots/       Demo screenshots on LA data
├── CITATIONS.md            Data, libraries, and references
├── tests/                  One test file per module
├── requirements.txt        Libraries the app needs
├── requirements-dev.txt    Plus testing tools
└── pyproject.toml          Project and test settings
```

`data/raw/` (the downloaded LA schedule) is not committed; `fetch_gtfs.py` recreates it.

## Roadmap

| Phase | Deliverable | Status |
|-------|-------------|--------|
| 1 | Network foundation | Complete |
| 2 | Load LA Metro's rail schedule | Complete |
| 3 | Trip planning and rerouting around closed stations | Complete |
| 4 | Critical-station analysis (centrality, single points of failure) | Complete |
| 5 | Resilience experiments: random vs. targeted closures | Complete |
| 6 | Interactive web app with a map | Done (clean-machine test next) |

## Technology

| Purpose | Tool |
|---------|------|
| Language | Python 3.11+ |
| Network modeling and algorithms | NetworkX |
| Web app and map | Streamlit, Plotly |
| Testing | pytest (and Streamlit AppTest for the app) |

## Team

Each member presents the part they built. Roles match [docs/ROADMAP.md](docs/ROADMAP.md#2-who-owns-what).

| Name | Role | Contributions |
|------|------|---------------|
| Nathan Salazar | Project manager | Network foundation (`graph.py`), GTFS loader (`gtfs.py`) and data scripts, critical stations (`centrality.py`), stress test (`resilience.py`), Streamlit app (`app.py`), US-2 acceptance tests, reviews and merges, ROADMAP and README |
| Paula Awad | R2 Routing | Trip planning and rerouting (`rerouting.py`, US-2) |
| *TBD* | R1 Data | |
| Stacy Manuella Nanyondwa | R3 Centrality |Analyzed the LA Metro network to identify critical stations and connections using betweenness centrality, articulation points, and bridge detection |
| Evan Gonzalez | R4 Resilience | Analyzed how repeated station closures affect network connectivity and compared random closures with targeted closures of highly connected or critical stations |
| Nathalia Coronado | R5 App | Developed the Streamlit interface for exploring trip routes, station closures, and network resilience results |
| Krrish Kohli | R6 QA and Docs | Full test run on LA data (98 passing), performance timings (loading, routing, ranking), report figure checks, project report, presentation slides |

## Acknowledgments

Full list of data, libraries, and references: [CITATIONS.md](CITATIONS.md).

- **LA Metro** for publishing its rail schedule as open data ([gitlab.com/LACMTA/gtfs_rail](https://gitlab.com/LACMTA/gtfs_rail)).
- **NetworkX** (BSD-3 license) for graph modeling and algorithms.
- Developed for **CECS 427 Dynamic Networks**, taught by Prof. Kate Nguyen at California State University, Long Beach.
