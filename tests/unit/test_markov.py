import pytest

from attrib.domain.markov import PathCount, markov_attribution, parse_path


def test_single_channel_gets_everything():
    r = markov_attribution([PathCount(("A",), 1, 0), PathCount(("B",), 0, 1)])
    assert r.conversion_probability == pytest.approx(0.5)
    shares = {e.channel: e.share for e in r.effects}
    assert shares == pytest.approx({"A": 1.0, "B": 0.0})


def test_two_step_path_splits_evenly():
    r = markov_attribution([PathCount(("A", "B"), 1, 0)])
    assert r.conversion_probability == pytest.approx(1.0)
    assert {e.channel: e.removal_effect for e in r.effects} == pytest.approx({"A": 1.0, "B": 1.0})
    assert sum(e.share for e in r.effects) == pytest.approx(1.0)


def test_textbook_example():
    # start -> C1 (2/3) or C2 (1/3); C1 -> C2 (1/2) or null (1/2); C2 -> conversion (2/3) or null (1/3)
    paths = [
        PathCount(("C1", "C2"), 1, 0),
        PathCount(("C1",), 0, 1),
        PathCount(("C2",), 1, 0),
        PathCount(("C1", "C2"), 0, 1),
    ]
    r = markov_attribution(paths)
    # Recount the transitions by hand. start->C1 3, start->C2 1; C1->C2 2, C1->null 1; C2->conv 2, C2->null 1
    p = 0.75 * (2 / 3) * (2 / 3) + 0.25 * (2 / 3)
    assert r.conversion_probability == pytest.approx(p)
    effects = {e.channel: e.removal_effect for e in r.effects}
    assert effects["C2"] == pytest.approx(1.0)
    assert effects["C1"] == pytest.approx(1 - (0.25 * 2 / 3) / p)


def test_no_conversions_gives_no_effects():
    r = markov_attribution([PathCount(("A",), 0, 3)])
    assert r.effects == () and r.conversion_probability == 0.0


def test_parse_path():
    assert parse_path("Paid Search > Direct") == ("Paid Search", "Direct")
