"""Technology matrix tests."""

import pytest

from src import technology as t


@pytest.mark.parametrize("options,criteria", [(t.DETECTION, t.DETECTION_CRITERIA), (t.COMMS, t.COMMS_CRITERIA)])
def test_matrix_is_complete_and_valid(options, criteria):
    assert sum(w for w, _ in criteria.values()) == pytest.approx(1)
    for option in options.values():
        assert set(option) == set(criteria)
        for score, evidence, judgement in option.values():
            assert 1 <= score <= 5 and evidence
            # A sourced score must cite a source ID.
            assert judgement or "[T" in evidence


def test_hand_calculation_radar():
    weights = {c: w for c, (w, _) in t.DETECTION_CRITERIA.items()}
    # 0.2x4 + 0.15x5 + 0.1x4 + 0.1x5 + 0.1x4 + 0.05x5 + 0.05x5 + 0.1x4 + 0.15x4 = 4.35
    assert t.weighted(t.DETECTION["Microwave radar"], weights) == 4.35


def test_shifted_weights_still_add_to_one():
    weights = {c: w for c, (w, _) in t.DETECTION_CRITERIA.items()}
    for change in (0.1, -0.1):
        new = t.shifted(weights, "Power", change)
        assert sum(new.values()) == pytest.approx(1) and min(new.values()) >= 0
