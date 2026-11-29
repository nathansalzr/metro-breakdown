"""Tests for metro/gtfs.py using the made-up sample feed in data/sample/gtfs, plus a few
tiny feeds written on the fly (write_feed) for the station-merging rules.

Expected network (10 stations, 11 segments, minutes on each segment):

 Juniper(J)                    Fir(F)
    | 3 Green                    | 4 Blue
 Alder(A) -3- Birch(B) -4- Cedar Junction(C) -3- Ginkgo(G) -6- Hawthorn(H) -5- Ivy(I)
                |   Red          | 2 Red          |   Blue
                +--6 Gold-- Dogwood(D) --4 Gold---+
                                | 5 Red
                              Elm(E)
"""

import shutil
from pathlib import Path

import networkx as nx
import pytest

from metro.gtfs import load_network

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample" / "gtfs"


@pytest.fixture(scope="module")
def G():
    return load_network(SAMPLE)


def test_size(G):
    assert G.number_of_nodes() == 10
    assert G.number_of_edges() == 11


def test_buses_are_dropped(G):
    # Bus 9 runs Alder -> Elm directly; that must not become a rail segment.
    assert not G.has_edge("A", "E")


def test_platforms_merge_into_one_station(G):
    assert "C" in G
    assert "C1" not in G and "C2" not in G
    assert G.nodes["C"]["name"] == "Cedar Junction"
    # Red (platform C1) and Blue (platform C2) now meet at the same node, so riders can transfer.
    assert G["B"]["C"]["routes"] == {"Red"} and G["C"]["G"]["routes"] == {"Blue"}


def test_weight_is_the_median_time(G):
    # Birch -> Cedar was observed as 4, 6, and 4 minutes.
    assert G["B"]["C"]["weight"] == 4


def test_waiting_at_a_platform_is_not_riding_time(G):
    # Trip R1 arrives at Cedar 8:07, leaves 8:08, reaches Dogwood 8:10: 2 minutes, not 3.
    assert G["C"]["D"]["weight"] == 2


def test_both_directions_count_as_one_segment(G):
    # R2 runs Elm -> Alder, R1/R3 run Alder -> Elm; still one D-E segment.
    assert G["D"]["E"]["weight"] == 5
    assert G["D"]["E"]["routes"] == {"Red"}


def write_feed(folder, stops, trips):
    """Write a tiny GTFS feed. stops: (id, name, lat, lon). trips: (line, [stop ids in order])."""
    lines = sorted({line for line, _ in trips})
    files = {
        "routes.txt": ["route_id,route_short_name,route_type"] + [f"{l},{l},0" for l in lines],
        "stops.txt": ["stop_id,stop_name,stop_lat,stop_lon"] + [f"{i},{n},{la},{lo}" for i, n, la, lo in stops],
        "trips.txt": ["route_id,trip_id"] + [f"{line},T{k}" for k, (line, _) in enumerate(trips)],
        "stop_times.txt": ["trip_id,stop_sequence,stop_id,arrival_time,departure_time"]
        + [f"T{k},{s},{stop},08:{2 * s:02d}:00,08:{2 * s:02d}:00"
           for k, (_, path) in enumerate(trips) for s, stop in enumerate(path)],
    }
    for name, rows in files.items():
        (folder / name).write_text("\n".join(rows) + "\n", encoding="utf-8")


def test_stations_a_few_steps_apart_merge_into_one(tmp_path):
    # LA's feed lists Expo / Crenshaw twice ("K-Line Station" and "E-Line Station", about 46 m
    # apart) with no parent station linking them. Riders change lines there, so it must be ONE node.
    write_feed(tmp_path,
               stops=[("P", "Park", 34.0000, -118.3000),
                      ("K1", "Hub K-Line Station", 34.0100, -118.3000),
                      ("E1", "Hub E-Line Station", 34.0104, -118.3000),   # about 44 m from K1
                      ("Q", "Quay", 34.0200, -118.3000)],
               trips=[("K", ["P", "K1"]), ("E", ["E1", "Q"])])
    G = load_network(tmp_path)
    assert sorted(G) == ["E1", "P", "Q"]                   # kept under the smaller stop_id
    assert G.nodes["E1"]["name"] == "Hub Station"
    assert nx.shortest_path(G, "P", "Q") == ["P", "E1", "Q"]   # the K -> E transfer works


def test_close_stops_with_a_train_between_them_stay_separate(tmp_path):
    # 80 m apart, but a train runs A -> B: that is a real segment, not one station.
    write_feed(tmp_path,
               stops=[("A", "Ash", 34.0000, -118.3000),
                      ("B", "Bay", 34.00072, -118.3000),   # about 80 m from A
                      ("C", "Cove", 34.0100, -118.3000)],
               trips=[("K", ["A", "B", "C"])])
    G = load_network(tmp_path)
    assert sorted(G.edges()) == [("A", "B"), ("B", "C")]


def test_stations_far_apart_stay_separate(tmp_path):
    # 500 m apart is a different station, even on different lines.
    write_feed(tmp_path,
               stops=[("P", "Park", 34.0000, -118.3000),
                      ("K1", "North K-Line Station", 34.0100, -118.3000),
                      ("E1", "South E-Line Station", 34.0145, -118.3000),  # about 500 m from K1
                      ("Q", "Quay", 34.0200, -118.3000)],
               trips=[("K", ["P", "K1"]), ("E", ["E1", "Q"])])
    G = load_network(tmp_path)
    assert G.number_of_nodes() == 4
    assert not nx.has_path(G, "P", "Q")


def test_station_details(G):
    assert G.nodes["A"]["name"] == "Alder"
    assert G.nodes["A"]["lat"] == pytest.approx(34.05)
    assert G.nodes["A"]["lon"] == pytest.approx(-118.30)


def test_fastest_route_on_the_built_network(G):
    assert nx.shortest_path(G, "A", "I", weight="weight") == ["A", "B", "C", "G", "H", "I"]
    assert nx.shortest_path_length(G, "A", "I", weight="weight") == 21


def test_reads_a_zip_file_too(tmp_path):
    # Real feeds (like LA Metro's) come as a .zip.
    zipped = shutil.make_archive(str(tmp_path / "sample"), "zip", SAMPLE)
    G = load_network(zipped)
    assert G.number_of_nodes() == 10 and G.number_of_edges() == 11


def test_missing_file_gives_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="routes.txt"):
        load_network(tmp_path)
