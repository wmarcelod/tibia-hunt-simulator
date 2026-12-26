"""The list of ideas and the verdicts, with a small hunt."""
import pytest

from tibia_hunt_sim import ideas as im
from tibia_hunt_sim.engine import run
from tibia_hunt_sim.experiment import changed
from tibia_hunt_sim.scenario import check, load

S = load('party-circuit')
R = run(S, 1, 6)
M = R.metrics
BOX = {b: i for i, b in enumerate(S['route'])}


def test_every_idea_changes_the_scenario_and_fits():
    I = im.ideas(S, M, BOX)
    assert len({i.key for i in I}) == len(I) >= 15 and {i.kind for i in I} == {'habit', 'leader', 'route', 'gear'}
    for i in I:
        new = changed(S, i.sets)
        check(new)
        assert new != S, i.key
    assert not any('Zo' in i.text or '{' in i.text for i in I)


def test_weakest_boxes_are_skipped():
    skip = [i for i in im.ideas(S, M, BOX) if i.key.startswith('skip')]
    assert [i.key for i in skip] == [f'skip.{b}' for b in S['route'][:2]] and all(b not in changed(S, i.sets)['route'] for i, b in zip(skip, S['route']))


def row(low, pct=2.):
    return {'low': low, 'pct': pct, 'diff': 1.}


def test_together_leaves_out_what_hurts_and_what_collides():
    a, b, c, d = (im.Idea(k, f'{k} (hoje 1)', [s], 'habit') for k, s in (('a', 'x.y=1'), ('b', 'x.y*=2'), ('c', 'z=1'), ('d', 'w=1')))
    one = im.together([(a, row(1.), None), (b, row(1.), None), (c, row(1.), row(1., 20.)), (d, row(1.), row(-1., 20.))])
    assert one.sets == ['x.y=1', 'w=1'] and one.text == 'as 2 melhores juntas: a; d'
    assert im.together([(a, row(1.), None), (d, row(-1.), None)]) is None, 'one idea alone is no combination'


def test_an_idea_of_the_reader():
    i = im.own('druid atrás: players.druid.follow.distance=5; leader.leave.rate*=1.2')
    assert i.text == 'druid atrás' and i.sets == ['players.druid.follow.distance=5', 'leader.leave.rate*=1.2']
    for bad in ('x', 'x:', ': a=1', 'x: a'):
        with pytest.raises(im.argparse.ArgumentTypeError):
            im.own(bad)
    with pytest.raises(ValueError, match='no idea'):
        im.study(load('solo-loop'), minutes=1, ready=False)


@pytest.mark.slow
def test_a_study_finds_a_planted_mistake():
    """A paladin who waits long before every attack: not to wait helps, and it stays true on new seeds; to wait even longer does not."""
    s = changed(load('solo-loop'), ['players.paladin.delay.median_s=1.5'])
    mine = [im.own('sem espera: players.paladin.delay.median_s=0.1'), im.own('mais espera: players.paladin.delay.median_s=3')]
    d = im.study(s, minutes=10, seeds=6, proof=8, keep=2, j=4, mine=mine, ready=False)
    v = {r['text']: r for r in d['rows']}
    assert v['sem espera']['verdict'] in ('confirmada', 'depende') and v['sem espera']['new_seeds'] and v['mais espera']['verdict'] == 'piora' and d['proof'] == 8
    assert 'sem espera' in im.text(d, [['volta, s', 100., 90., -10]])
