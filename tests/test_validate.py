import json

import pytest

from tibia_hunt_sim import validate as v
from tibia_hunt_sim.scenario import load
from tibia_hunt_sim.spells import DATA

T = v.targets()


@pytest.mark.parametrize('q', [q for n in v.LISTS for q in T[n]], ids=lambda q: q['key'])
def test_tolerance_follows_from_the_rule(q):
    lo, hi = v.pass_range(q)
    size = 1 if hi >= 1000 else .1 if hi >= 100 else .01
    assert q['rule'] in T['rules'] and q['source'] in ('recording', 'video') and q['n']
    assert abs(q['pass'][0] - lo) <= size / 2 + 1e-9 and abs(q['pass'][1] - hi) <= size / 2 + 1e-9


def test_no_value_is_fitted_and_held_out():
    keys = [q['key'] for n in v.LISTS for q in T[n]]
    assert len(keys) == len(set(keys))
    s = load(T['scenario'])
    for path, values in T['fit'].items():                            # the shipped scenario uses values of the fit
        if path != 'help':
            x = s
            for k in path.split('.'):
                x = x[k]
            assert x in values


def test_score_is_zero_in_the_middle():
    middle = {q['key']: v.middle(q) for q in T['fitted']}
    assert v.score(middle) == pytest.approx(0)
    q = T['fitted'][0]
    assert v.score(middle | {q['key']: q['pass'][1]}) == pytest.approx(1, abs=.02)


def test_validate_small():
    r = v.validate(seeds='1', minutes=4, j=1)
    assert [len(r[n]) for n in v.LISTS] == [len(T[n]) for n in v.LISTS]
    by = {q['key']: q for n in v.LISTS for q in r[n]}
    assert by['kills_per_h']['simulated'] > 500 and by['kills_per_h']['runs'] == 1
    assert by['lap_variation_pct']['ok'] is None      # 4 minutes have no three laps
    t = v.text(r)
    assert 'not measured' in t and 'Held-out checks' in t
    json.dumps(r)


def test_targets_file_is_valid_json():
    json.loads((DATA / 'targets.json').read_text('utf-8'))
