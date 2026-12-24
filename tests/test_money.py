import random

import pytest
from app.money import SplitError, allocate, fmt, settle_plan, split_amounts


def test_allocate_never_loses_a_cent_and_shares_the_extra_one():
    assert sorted(allocate(1000, [1, 1, 1])) == [333, 333, 334]
    who = [allocate(t, [1, 1, 1]).index(t // 3 + 1) for t in (100, 304, 1000, 1003, 2002)]
    assert len(set(who)) > 1
    assert allocate(-1000, [1, 1, 1]) == [-x for x in allocate(1000, [1, 1, 1])]
    assert allocate(5, [0, 1]) == [0, 5]
    with pytest.raises(SplitError):
        allocate(5, [])


def test_split_modes():
    assert split_amounts(3000, "equal", [1, 2, 3]) == {1: 1000, 2: 1000, 3: 1000}
    assert split_amounts(3000, "shares", [], {1: 2, 2: "0,5", 3: 0}) == {1: 2400, 2: 600}
    assert split_amounts(1000, "percent", [], {1: 60, 2: 40}) == {1: 600, 2: 400}
    with pytest.raises(SplitError, match="99"):
        split_amounts(1000, "percent", [], {1: 60, 2: 39})
    # The request from the Tricount reviews: type your part, the other one is worked out
    assert split_amounts(10697, "exact", [1, 2], {2: 2367}) == {2: 2367, 1: 8330}
    with pytest.raises(SplitError):
        split_amounts(1000, "exact", [1, 2], {1: 600, 2: 300})


def test_items_with_tip_and_discount():
    items = [{"amount": 2000, "members": [1]}, {"amount": 1000, "members": [2]}, {"amount": 1000, "members": [1, 2]}]
    assert split_amounts(4400, "items", [1, 2], items=items) == {1: 2750, 2: 1650}      # 10% tip in proportion
    assert split_amounts(3600, "items", [1, 2], items=items) == {1: 2250, 2: 1350}      # 10% off
    assert split_amounts(4000, "items", [1, 2], items=items) == {1: 2500, 2: 1500}


def test_settle_plan_is_minimal_and_settles():
    # Largest-first would need 4 payments here; two pairs that cancel out need only 3 in total
    nets = {1: -500, 2: 500, 3: -300, 4: -400, 5: 700}
    plan = settle_plan(nets)
    assert len(plan) == 3
    rnd = random.Random(1)
    for n in (2, 5, 9, 12, 20):
        nets = {i: rnd.randint(-9999, 9999) for i in range(n - 1)}
        nets[n - 1] = -sum(nets.values())
        for a, b, v in settle_plan(nets):
            assert v > 0
            nets[a] += v
            nets[b] -= v
        assert not any(nets.values())
    assert settle_plan({1: 0, 2: 0}) == []


def test_fmt():
    assert fmt(1234) == "12,34" and fmt(-5) == "-0,05" and fmt(1500, "JPY") == "1500"
