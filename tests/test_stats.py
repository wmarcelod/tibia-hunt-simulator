import numpy as np
import pytest

from tibia_hunt_sim import stats as st


def test_students_t_against_the_table():
    assert [round(st.t_point(.975, k), 3) for k in (1, 2, 4, 9, 19, 60)] == [12.706, 4.303, 2.776, 2.262, 2.093, 2.0]
    assert st.t_point(.975, 501) == pytest.approx(1.96471, abs=1e-4) and abs(st.t_point(.8, 500) - st.t_point(.8, 501)) < 1e-5
    assert st.t_below(0, 7) == .5 and st.t_below(-2.262157, 9) == pytest.approx(.025, abs=1e-6)


def test_sign_test():
    assert st.sign_test(5, 0) == pytest.approx(.0625) and st.sign_test(1, 9) == st.sign_test(9, 1) == pytest.approx(22 / 1024)
    assert st.sign_test(4, 4) == 1 and st.sign_test(0, 0) == 1


def test_paired_takes_the_luck_of_the_world_out():
    r = np.random.default_rng(1)
    world = r.normal(1000, 200, 20)                                  # 20 % between seeds, the change is worth 5 %
    q = st.paired(world, world * 1.05 + r.normal(0, 10, 20))
    assert q['verdict'] == 'up' and q['pct_low'] < 5 < q['pct_high'] < 7 and q['up'] == 20 and q['p'] < 1e-4
    assert q['base'] == pytest.approx(world.mean()) and q['pct'] == pytest.approx(100 * q['diff'] / q['base'])


def test_the_range_holds_the_truth_in_95_of_100_tries():
    r = np.random.default_rng(2)
    for n in (6, 20):
        hit = 0
        for i in range(400):
            world = r.normal(100, 5, n)
            q = st.paired(world + r.normal(0, 3, n), world * 1.02 + r.normal(0, 3, n), boot=1500, seed=i)
            hit += q['pct_low'] <= 2 <= q['pct_high']
        assert .915 <= hit / 400 <= .98                              # the plain bootstrap has about .87 with 6 pairs


def test_sees_is_the_effect_that_the_power_formula_gives():
    r = np.random.default_rng(3)
    d = r.normal(0, 4, 20)
    q = st.paired(np.full(20, 100.), 100 + d)
    assert st.power(float(d.std(ddof=1)), q['sees'], 20, pairs=True) == pytest.approx(.8, abs=.01)


def test_pairs_that_were_not_measured_are_left_out():
    nan = float('nan')
    q = st.paired([1, 2, nan, 4, 5, 6, 7, 8], [2, 3, 9, nan, 6, 7, 8, 9])
    assert q['n'] == 6 and q['diff'] == 1 and q['verdict'] == 'up'
    assert st.paired([nan], [1])['verdict'] == 'not measured' and st.paired([], [])['n'] == 0


def test_few_or_equal_pairs_give_no_verdict():
    assert st.paired([1, 2], [2, 3])['verdict'] == 'too few' and st.paired([1, 2], [2, 3])['low'] is None
    assert st.paired([1, 2, 3, 4, 5], [2, 3, 4, 5, 6])['verdict'] == 'too few'
    q = st.paired([3] * 6, [3] * 6)
    assert q['verdict'] == 'equal' and q['same'] == 6 and q['p'] == 1


def test_no_percentage_of_zero():
    q = st.paired([0] * 8, [0, 1, 0, 2, 0, 1, 0, 1])
    assert q['pct'] is None and q['pct_low'] is None and q['diff'] == .625 and q['low'] is not None


def test_power_against_simulated_tests():
    r = np.random.default_rng(4)
    for n, pairs in ((8, False), (12, True)):
        if pairs:
            d = r.normal(3, 4, (20000, n))
            t = d.mean(1) / d.std(1, ddof=1) * n ** .5
        else:
            a, b = r.normal(0, 4, (20000, n)), r.normal(3, 4, (20000, n))
            t = (b.mean(1) - a.mean(1)) / ((a.var(1, ddof=1) + b.var(1, ddof=1)) / n) ** .5
        assert st.power(4, 3, n, pairs) == pytest.approx((t > st.t_point(.975, n - 1 if pairs else 2 * n - 2)).mean(), abs=.012)


def test_needed_is_the_first_number_that_is_enough():
    n = st.needed(4, 3)
    assert n == 29 and st.power(4, 3, n) >= .8 > st.power(4, 3, n - 1)              # the usual table: 28 with a known variation, 29 with a t test
    assert st.needed(4, 3, pairs=True) == 16 and st.needed(4, .001) is None and st.power(4, 3, 1) == 0


def test_chance_to_be_fooled():
    r = np.random.default_rng(5)
    base, new = r.normal(0, 4, (40000, 3)).mean(1), r.normal(0, 4, (40000, 5, 3)).mean(2)
    assert st.fooled(4, 3, 3) == pytest.approx((new[:, 0] - base >= 3).mean(), abs=.008)
    assert st.fooled(4, 3, 3, tries=5) == pytest.approx((new.max(1) - base >= 3).mean(), abs=.01)
    assert st.fooled(4, 0, 3) == pytest.approx(.5)


def test_plan():
    p = st.plan(4, 3, (1, 3), hunt_sd=3, laps_per_hunt=16)
    assert p['laps_per_group'] == 29 and p['pairs'] == st.needed(4 * 2 ** .5, 3, True) and p['few'][0]['power'] == 0
    assert p['hunts']['sd'] == pytest.approx(10 ** .5) and p['hunts']['per_group'] == st.needed(10 ** .5, 3)
    assert st.plan(4, 3, alike=.75)['pairs'] < p['pairs']
    t = st.plan_text(p)
    assert '29 laps with' in t and 'With 3 laps on each side' in t and '18 % of the tries' in t and 'once in 8 tries' in t
    for bad in (dict(sd=0, effect=3), dict(sd=4, effect=0), dict(sd=4, effect=3, alike=1)):
        with pytest.raises(ValueError):
            st.plan(**bad)
