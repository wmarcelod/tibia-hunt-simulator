import inspect

import pytest

from tibia_hunt_sim import formulas as f


def test_every_formula_names_its_source():
    own = [n for n, v in vars(f).items() if inspect.isfunction(v) and v.__module__ == f.__name__]
    assert set(own) == set(f.SOURCES) and all(getattr(f, n).__doc__ for n in own)
    assert {k for k, _ in f.SOURCES.values()} <= {'official', 'official, fan copy', 'fan knowledge', 'emulator'}
    assert all(u.startswith('https://') for _, u in f.SOURCES.values())


def test_level_term():
    assert [f.level_term(l) for l in (300, 500, 800, 1000, 1500)] == [60, 100, 150, 183, 257]
    assert all(f.level_term(l) == l // 5 for l in range(8, 501))                                 # the old rule, up to level 500
    assert f.level_term(1100) - f.level_term(500) == 100                                         # then one point each 6 levels


def test_spells_agree_with_the_older_coefficients():
    slope = lambda p: (f.spell(100, 1100, p) - f.spell(100, 100, p)) / 1000
    assert slope(45) == pytest.approx(1.803, abs=.005) and slope(60) == pytest.approx(2.395, abs=.006)       # strikes and the holy missile
    assert f.spell(100, 0, 45) - 20 == 11 and f.spell(100, 0, 60) - 20 == 15                                 # older constants 10.5 and 14.5
    heal = lambda ml, p: f.spell(100, ml, p) - f.level_term(100)
    assert heal(100, 400) == 16 * 100 + 100 and heal(100, 500) == 20 * 100 + 125                             # the strong paladin heal, before and after June 2026
    assert f.spell(500, 120 * 60, 92, 'weapon') == 100 + int(.092 * 7200 + 23)
    assert f.spell(500, 125, 25, 19.23) == 100 + int(25 / 19.23 * 125 + 6.25)


def test_spread_is_around_the_average():
    low, high = f.spell_range(500, 120, 50, 40)
    assert (low, high) == (100 + int(252.5 * .6), 100 + int(252.5 * 1.4)) and abs((low + high) / 2 - f.spell(500, 120, 50)) <= 1


def test_auto_attack():
    low, mean, high = f.auto_attack(500, 124, 60)                    # 72 * 128 / 28 = 329.14
    assert (low, mean, high) == (264, 429, 758)


def test_criticals():
    assert f.crit_value(0, .5) == 1 and f.crit_value(1, .5) == 1.5 and f.crit_value() == pytest.approx(1.005)
    assert f.crit_value(0, 0, .1) == pytest.approx(1.06) and f.crit_value(1, .5, 1) == pytest.approx(2.1) and f.crit_value(1.3, .5) == 1.5


def test_leech_grows_slowly_with_the_targets():
    assert [round(f.leech_factor(n), 2) for n in (0, 1, 3, 6, 9)] == [0, 1, 1.2, 1.5, 1.8]


def test_armour():
    assert f.armour_block(40) == f.armour_block(41) == (20, 39) and f.armour_block(0) == (0, 0)
    assert f.after_armour(100, 100, 40) == 100 - 29.5 and f.after_armour(0, 10, 40) == 0
    assert f.after_armour(20, 21, 4) == 20.5 - 2.5


def test_protections_are_multiplied_and_rounded_down():
    assert f.after_protections(100, 10, 10) == 81 and f.after_protections(1000, 5, 5) == 902 and f.after_protections(99, 10) == 89
    assert f.after_protections(500) == 500


def test_pierce():
    assert f.with_pierce(.8, .1) == pytest.approx(.9) and f.with_pierce(.9, .2) == pytest.approx(1.05) and f.with_pierce(1.1, .1) == pytest.approx(1.15)
    assert f.with_pierce(0, .3) == 0 and f.with_pierce(.1, .5) == pytest.approx(.2)


def test_a_hit_on_a_monster():
    demon = dict(factors={'fire': 0, 'ice': 1.12, 'physical': .75}, mitigation=2.76, armour=44)
    assert f.on_creature({'fire': 500}, **demon) == 0
    assert f.on_creature({'ice': 500}, **demon) == pytest.approx(500 * 1.12 * .9724)
    assert f.on_creature({'physical': (400, 400)}, **demon) == pytest.approx((300 - 32.5) * .9724)           # 22 to 43 blocked, 32.5 on average
    assert f.on_creature({'physical': 400, 'ice': 100}, bonus=.1, **demon) == pytest.approx((267.5 + 112) * .9724 * 1.1)


def test_step_time():
    assert [f.step_ms(f.player_speed(500), g) for g in (100, 150, 200)] == [100, 150, 200]
    assert [f.step_ms(f.player_speed(300), g) for g in (100, 160)] == [150, 250]
    assert all(f.step_ms(s) % 50 == 0 and f.step_ms(s) >= f.step_ms(s + 1) for s in range(1, 3000))


def test_speed_for_a_step_time():
    assert f.speed_for(50, 100) == 2382                              # the example of the wiki
    for ms, g in ((100, 100), (200, 150), (400, 200)):
        s = f.speed_for(ms, g)
        assert f.step_ms(s, g) <= ms < f.step_ms(s - 1, g)
    assert f.speed_for(50, 100, most=1000) is None


def test_haste():
    assert f.hasted(240, 1.3) == 300 and f.hasted(240, 1.7) == 380


def test_experience():
    assert [f.total_xp(l) for l in (1, 2, 8, 100)] == [0, 100, 4200, 15694800]
    assert f.shared_xp(6000, 5, 5) == f.shared_xp(6000, 5, 4) == 2400 and f.shared_xp(100, 3, 3) == 57 and f.shared_xp(100, 2, 1) == 60 and f.shared_xp(100, 1, 1) == 100
    assert f.level_gains('knight') == (15, 5, 25)
