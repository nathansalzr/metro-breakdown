"""Smoke tests for the Streamlit app, run on the sample network.

AppTest runs app.py without a browser, so we can pick stations and check what it shows.
After changing a widget, call .run() again (that's what a click does in the real app).
"""

import json
import shutil
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "app.py")


def sample_app():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.sidebar.radio(key="source").set_value("Sample network").run()
    return at


def test_app_starts_without_errors():
    at = sample_app()
    assert not at.exception
    assert len(at.tabs) == 3


def test_app_falls_back_to_the_sample_without_la_data(tmp_path):
    # US-6-AC4 in the backlog workbook: a fresh clone has no data/raw/gtfs_rail.zip until
    # fetch_gtfs.py runs. Copy the app into an empty folder (no LA file) so this test never
    # depends on the download. src/ is copied so the test also runs on its own.
    shutil.copy(ROOT / "app.py", tmp_path / "app.py")
    shutil.copytree(ROOT / "src", tmp_path / "src")
    shutil.copytree(ROOT / "data" / "sample", tmp_path / "data" / "sample")

    at = AppTest.from_file(str(tmp_path / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert at.sidebar.radio(key="source").value == "Sample network"
    assert at.sidebar.markdown[0].value == "10 stations, 11 track sections"

    # Picking LA anyway explains what to run and keeps showing the sample network.
    at.sidebar.radio(key="source").set_value("LA Metro rail").run()
    assert not at.exception
    assert "fetch_gtfs.py" in at.sidebar.warning[0].value
    assert at.sidebar.markdown[0].value == "10 stations, 11 track sections"
    assert len(at.tabs) == 3


def test_trip_planner_shows_the_fastest_route():
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    assert not at.exception
    assert at.tabs[0].metric[0].value == "10 min"


def test_closing_a_station_shows_the_detour():
    # Closing Cedar Junction: 10 -> 13 minutes, +3 (same as tests/test_rerouting.py).
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    at.multiselect(key="closed_sample").select("C").run()
    assert not at.exception
    assert [m.value for m in at.tabs[0].metric] == ["10 min", "13 min"]
    assert at.tabs[0].metric[1].delta == "+3 min"


def test_directions_show_each_line_and_the_change():
    # Alder -> Ginkgo: Red to Cedar Junction, change, Blue to Ginkgo.
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    text = [md.value for md in at.tabs[0].markdown]
    assert any(t.startswith("**Directions** · 1 change of trains") for t in text)
    assert any(":red-badge[Red] Alder → Cedar Junction" in t and "2 stops · 7 min" in t for t in text)
    assert any(":blue-badge[Blue] Cedar Junction → Ginkgo" in t for t in text)
    assert "Change trains at Cedar Junction" in [c.value for c in at.tabs[0].caption]


def test_detour_is_shown_next_to_the_normal_route_with_what_changes():
    # Closing Cedar Junction: A B C G becomes A B D G (Red, then Gold from Birch).
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    at.multiselect(key="closed_sample").select("C").run()
    assert at.tabs[0].info[0].value == "**What changes:** the detour skips Cedar Junction, and goes through Dogwood instead."
    text = [md.value for md in at.tabs[0].markdown]
    assert any(t.startswith("**Normal route**") for t in text)
    assert any(t.startswith("**Detour** · 1 change of trains") for t in text)
    assert any(":yellow-badge[Gold] Birch → Ginkgo" in t for t in text)


def test_la_lines_get_short_labels_and_their_colors():
    from app import line_badge
    assert line_badge("Metro A Line") == ":blue-badge[A Line]"
    assert line_badge("Metro K Line") == ":orange-badge[K Line]"   # no pink badge in Streamlit
    assert line_badge("Shuttle") == ":gray-badge[Shuttle]"


def test_header_has_no_course_name_and_says_not_affiliated():
    at = sample_app()
    header = " ".join(c.value for c in at.caption) + " ".join(m.value for m in at.markdown)
    assert at.title[0].value == "Detour LA"
    assert "CECS 427" not in header and "CSULB" not in header
    assert "not affiliated with LA Metro" in header


def test_every_tab_ends_with_how_it_works_even_before_a_trip_is_picked():
    # The plain-language tabs still name the CECS 427 method behind them.
    at = sample_app()
    for tab, method in zip(at.tabs, ["Dijkstra", "betweenness centrality", "largest connected component"]):
        assert any(c.value.startswith("How it works:") and method in c.value for c in tab.caption)


def test_closing_your_own_start_station_is_unreachable():
    # US-2-AC3: the start and end stay in the closed-stations list.
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    at.multiselect(key="closed_sample").select("A").run()
    assert not at.exception
    assert "Unreachable" in at.tabs[0].error[0].value


def test_from_and_to_start_blank():
    at = sample_app()
    assert at.selectbox(key="start_sample").value is None
    assert at.selectbox(key="end_sample").value is None
    assert "Choose where you're starting" in at.tabs[0].info[0].value
    assert len(at.tabs[0].metric) == 0


def test_closed_list_only_offers_stations_on_the_trip():
    # Alder -> Ginkgo runs A B C G, so only those four can be closed (not Juniper or Ivy).
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    assert sorted(at.multiselect(key="closed_sample").options) == ["Alder", "Birch", "Cedar Junction", "Ginkgo"]
    # After closing Cedar Junction the detour goes through Dogwood, so Dogwood can be closed too.
    at.multiselect(key="closed_sample").select("C").run()
    assert "Dogwood" in at.multiselect(key="closed_sample").options


def test_closures_from_another_trip_are_dropped():
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    at.multiselect(key="closed_sample").select("C").run()
    # Hawthorn -> Ivy doesn't pass Cedar Junction, so that closure no longer applies.
    at.selectbox(key="start_sample").select("H")
    at.selectbox(key="end_sample").select("I").run()
    assert not at.exception
    assert at.multiselect(key="closed_sample").value == []
    assert [m.label for m in at.tabs[0].metric] == ["Fastest route"]


def test_map_zooms_to_the_part_that_changes():
    # Closing Cedar Junction on Alder -> Ginkgo: the map frames Birch to Ginkgo plus Dogwood,
    # not Alder (unchanged) and not a far-away closure like Juniper.
    from app import map_focus
    focus = map_focus(["A", "B", "C", "G"], ["A", "B", "D", "G"], closed=["C", "J"])
    assert sorted(focus) == ["B", "C", "C", "D", "G"]


def test_map_shows_route_detour_and_closed_station():
    # AC4: the map draws the normal route, the detour, and the closed station.
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("G").run()
    at.multiselect(key="closed_sample").select("C").run()
    figure = json.loads(at.get("plotly_chart")[0].proto.spec)
    layers = [trace.get("name") for trace in figure["data"]]
    assert {"Normal route", "Detour", "Closed"} <= set(layers)
    closed = next(t for t in figure["data"] if t.get("name") == "Closed")
    assert closed["text"] == ["Cedar Junction (closed)"]


def test_minutes_text_keeps_half_minutes_so_numbers_add_up():
    # Some LA segments take 1.5 or 2.5 minutes. 40.5 + 3 must show as 43.5, not 40 + 3 = 44.
    from app import minutes_text
    assert minutes_text(62.0) == "62 min"
    assert minutes_text(40.5) == "40.5 min"
    assert minutes_text(43.5) == "43.5 min"
    assert minutes_text(0.5) == "0.5 min"   # a half-minute delay is not "No change"
    assert minutes_text(3.0000000001) == "3 min"   # float noise doesn't show up


def test_closing_a_single_point_of_failure_shows_unreachable():
    # Cedar Junction is Fir's only link, so Alder -> Fir becomes impossible.
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("F").run()
    at.multiselect(key="closed_sample").select("C").run()
    assert not at.exception
    assert "Unreachable" in at.tabs[0].error[0].value


def test_same_start_and_end_asks_for_two_stations():
    at = sample_app()
    at.selectbox(key="start_sample").select("A")
    at.selectbox(key="end_sample").select("A").run()
    assert not at.exception
    assert len(at.tabs[0].metric) == 0
    assert "two different stations" in at.tabs[0].info[0].value


# --- Critical stations tab (US-3) ----------------------------------------------------------

def test_critical_tab_ranks_the_busiest_stations():
    # Same order as the answer key in tests/test_centrality.py: Cedar Junction, Birch, Ginkgo.
    at = sample_app()
    table = at.tabs[1].dataframe[0].value
    assert list(table["Station"][:3]) == ["Cedar Junction", "Birch", "Ginkgo"]
    assert table["Routes that pass through"][0] == "55.6%"   # 20 of the 36 pairs of other stations


def test_critical_tab_counts_single_points_of_failure():
    at = sample_app()
    assert [m.value for m in at.tabs[1].metric] == ["6 of 10", "6 of 11"]


def test_no_backup_list_uses_the_directions_style():
    # A numbered list with each station's line badges, like the trip directions.
    at = sample_app()
    text = [md.value for md in at.tabs[1].markdown]
    listing = next(t for t in text if t.startswith("1. "))
    assert listing.splitlines()[0] == "1. Alder :green-badge[Green] :red-badge[Red]"
    assert len(listing.splitlines()) == 6


def test_closing_the_busiest_station_splits_the_network():
    # The tab starts on the busiest station: closing Cedar Junction cuts off Fir.
    at = sample_app()
    assert "2 pieces: 8 and 1 stations" in at.tabs[1].warning[0].value
    figure = json.loads(at.tabs[1].get("plotly_chart")[0].proto.spec)
    layers = [trace.get("name") for trace in figure["data"]]
    assert "Piece 1 (8 stations)" in layers and "Piece 2 (1 station)" in layers and "Closed" in layers


def test_closing_an_end_station_keeps_one_piece():
    at = sample_app()
    at.selectbox(key="close_sample").select("E").run()
    assert not at.exception
    assert "one piece (9 stations)" in at.tabs[1].success[0].value


# --- Stress test tab (US-4) ----------------------------------------------------------------

def test_stress_tab_plots_three_curves_with_k_plus_1_points():
    at = sample_app()
    at.slider(key="kstress_sample").set_value(3).run()
    assert not at.exception
    figure = json.loads(at.tabs[2].get("plotly_chart")[0].proto.spec)
    assert len(figure["data"]) == 3
    assert all(len(trace["y"]) == 4 and trace["y"][0] == 100 for trace in figure["data"])


def test_stress_tab_targeted_attack_matches_resilience():
    # Closing Cedar Junction first leaves 8 of 10 stations together (tests/test_resilience.py).
    at = sample_app()
    at.slider(key="kstress_sample").set_value(1).run()
    values = {m.label: m.value for m in at.tabs[2].metric}
    assert values["Key crossroads first"] == "80%"
    assert values["Biggest hubs first"] == "80%"


def test_stress_tab_lists_both_targeted_orders():
    at = sample_app()
    at.slider(key="kstress_sample").set_value(2).run()
    lines = [md.value for md in at.tabs[2].markdown if md.value.startswith(("**Biggest", "**Key"))]
    assert lines == [
        "**Biggest hubs first:** Cedar Junction > Dogwood",
        "**Key crossroads first:** Cedar Junction > Dogwood",
    ]
