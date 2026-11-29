"""Tests for metro/directions.py on the sample network (drawing at the top of tests/test_gtfs.py)."""

from pathlib import Path

import networkx as nx
import pytest

from metro.directions import route_changes, route_legs, station_lines, stations_on_trip
from metro.graph import add_segment
from metro.gtfs import load_network

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample" / "gtfs"


@pytest.fixture(scope="module")
def sample():
    return load_network(SAMPLE)


def test_one_line_is_one_leg(sample):
    # Alder -> Birch -> Cedar Junction -> Dogwood is all Red.
    assert route_legs(sample, ["A", "B", "C", "D"]) == [
        {"lines": ["Red"], "stations": ["A", "B", "C", "D"], "minutes": 9.0},
    ]


def test_changing_lines_starts_a_new_leg(sample):
    # Alder -> Ivy: Red to Cedar Junction, then change to Blue (3 + 4, then 3 + 6 + 5).
    legs = route_legs(sample, ["A", "B", "C", "G", "H", "I"])
    assert [leg["lines"] for leg in legs] == [["Red"], ["Blue"]]
    assert [leg["stations"] for leg in legs] == [["A", "B", "C"], ["C", "G", "H", "I"]]
    assert [leg["minutes"] for leg in legs] == [7.0, 14.0]


def test_legs_add_up_to_the_whole_trip(sample):
    path = ["J", "A", "B", "D", "G", "H"]   # Green, Red, Gold, Blue
    legs = route_legs(sample, path)
    assert sum(leg["minutes"] for leg in legs) == nx.path_weight(sample, path, "weight")
    assert [leg["lines"] for leg in legs] == [["Green"], ["Red"], ["Gold"], ["Blue"]]


def test_stays_on_a_line_that_serves_the_next_segment_too():
    # X-Y is served by both lines 1 and 2, Y-Z only by 2. Riding 2 the whole way needs no change.
    G = nx.Graph()
    add_segment(G, "X", "Y", 2, route="1")
    add_segment(G, "X", "Y", 2, route="2")
    add_segment(G, "Y", "Z", 3, route="2")
    assert route_legs(G, ["X", "Y", "Z"]) == [{"lines": ["2"], "stations": ["X", "Y", "Z"], "minutes": 5.0}]


def test_shared_segment_lists_every_line_that_works():
    # Either line gets you there, so the rider can take whichever comes first.
    G = nx.Graph()
    add_segment(G, "X", "Y", 2, route="B")
    add_segment(G, "X", "Y", 2, route="D")
    assert route_legs(G, ["X", "Y"])[0]["lines"] == ["B", "D"]


def test_shared_lines_narrow_as_the_trip_goes_on():
    # X-Y: lines 1, 2, 3. Y-Z: 2, 3. Z-W: 3 only. Line 3 covers it all: one leg.
    G = nx.Graph()
    for line in "123":
        add_segment(G, "X", "Y", 1, route=line)
    for line in "23":
        add_segment(G, "Y", "Z", 1, route=line)
    add_segment(G, "Z", "W", 1, route="3")
    assert [leg["lines"] for leg in route_legs(G, ["X", "Y", "Z", "W"])] == [["3"]]


def test_a_segment_with_no_line_name_is_its_own_leg():
    G = nx.Graph()
    add_segment(G, "X", "Y", 1)              # no line recorded
    add_segment(G, "Y", "Z", 1)              # no line recorded
    add_segment(G, "Z", "W", 1, route="A")
    assert [leg["lines"] for leg in route_legs(G, ["X", "Y", "Z", "W"])] == [[], [], ["A"]]


def test_a_trip_with_no_segments_has_no_legs(sample):
    assert route_legs(sample, ["A"]) == []


def test_route_changes_lists_skipped_and_added_stations():
    # Closing Cedar Junction: A B C G becomes A B D G.
    assert route_changes(["A", "B", "C", "G"], ["A", "B", "D", "G"]) == (["C"], ["D"])


def test_same_route_has_no_changes():
    assert route_changes(["A", "B"], ["A", "B"]) == ([], [])


def test_station_lines_lists_every_line_that_stops_there(sample):
    # Cedar Junction is on Red and Blue; Birch is on Red and Gold; Fir only on Blue.
    assert station_lines(sample, "C") == ["Blue", "Red"]
    assert station_lines(sample, "B") == ["Gold", "Red"]
    assert station_lines(sample, "F") == ["Blue"]


def test_stations_on_trip_is_the_route_when_nothing_is_closed(sample):
    assert stations_on_trip(sample, "A", "G", []) == ["A", "B", "C", "G"]


def test_stations_on_trip_adds_the_detour_after_a_closure(sample):
    # Closing Cedar Junction sends Alder -> Ginkgo through Dogwood.
    assert stations_on_trip(sample, "A", "G", ["C"]) == ["A", "B", "C", "G", "D"]


def test_stations_on_trip_does_not_depend_on_the_order_closures_were_picked(sample):
    # Dogwood only matters once Cedar Junction is closed; listing it first must not lose it.
    assert stations_on_trip(sample, "A", "G", ["D", "C"]) == stations_on_trip(sample, "A", "G", ["C", "D"])


def test_stations_on_trip_ignores_closures_from_another_trip(sample):
    # Juniper is nowhere near Alder -> Ginkgo or its detours.
    assert "J" not in stations_on_trip(sample, "A", "G", ["J"])
