"""Corridor reference data tests."""

import pytest

from src.corridor import load_sections, travel_time_minutes


def test_sections_join_and_match_exit_numbers():
    sections = load_sections()
    assert len(sections) == 9
    assert sum(item.length_km for item in sections) == pytest.approx(15.951)
    # Exit numbers are kilometre-based, so they give an independent check.
    assert sections[-1].to_exit - sections[0].from_exit == 16


def test_each_length_is_close_to_exit_spacing():
    for item in load_sections():
        assert abs(item.length_km - (item.to_exit - item.from_exit)) <= 0.5


def test_exposure_hand_calculation():
    assert load_sections()[0].vehicle_km_per_day == pytest.approx(416_100 * 3.05)


def test_travel_time():
    assert travel_time_minutes(16, 48) == pytest.approx(20)
    with pytest.raises(ValueError):
        travel_time_minutes(16, 0)


def test_broken_sequence_is_rejected(tmp_path):
    from src.corridor import SECTIONS_FILE
    lines = SECTIONS_FILE.read_text().splitlines()
    bad = tmp_path / "bad.csv"
    bad.write_text("\n".join(lines[:2] + lines[3:]))
    with pytest.raises(ValueError, match="do not join"):
        load_sections(bad)
