import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from attrib.domain.attribution import Model, Touch, credits

PATH = [Touch("Paid Social", 20), Touch("Email", 10), Touch("Direct", 3), Touch("Direct", 0)]


def test_hand_calculated_path():
    assert credits(Model.FIRST_TOUCH, PATH) == [1, 0, 0, 0]
    assert credits(Model.LAST_TOUCH, PATH) == [0, 0, 0, 1]
    assert credits(Model.LAST_NON_DIRECT, PATH) == [0, 1, 0, 0]
    assert credits(Model.LINEAR, PATH) == [0.25] * 4
    assert credits(Model.POSITION_BASED, PATH) == pytest.approx([0.4, 0.1, 0.1, 0.4])
    assert [round(c, 8) for c in credits(Model.TIME_DECAY, PATH)] == [0.06127004, 0.16492672, 0.32985344, 0.4439498]


def test_all_direct_falls_back_to_last_touch():
    assert credits(Model.LAST_NON_DIRECT, [Touch("Direct", 5), Touch("Direct", 0)]) == [0, 1]


def test_empty_path():
    assert credits(Model.LINEAR, []) == []


channels = st.sampled_from(["Paid Search", "Paid Social", "Email", "Direct", "Referral"])
paths = st.lists(st.builds(Touch, channels, st.floats(min_value=0, max_value=30)), min_size=1, max_size=15)


@given(paths, st.sampled_from(list(Model)))
def test_every_model_hands_out_exactly_one(path, model):
    c = credits(model, sorted(path, key=lambda t: -t.days_before))
    assert math.isclose(sum(c), 1.0, abs_tol=1e-9)
    assert all(x >= 0 for x in c)
