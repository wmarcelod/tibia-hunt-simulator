"""Random numbers that stay the same when something else changes.

One stream for everything would drift: a variant that casts one spell more shifts every later draw, and from then on the two
worlds have nothing in common.  So each purpose and each thing (spawn point 17 in its 3rd life, box visit 41, ...) has a stream
of its own, made only from (seed, purpose, thing, life)."""
from __future__ import annotations

from random import Random

PURPOSES = {n: i for i, n in enumerate(('species', 'respawn', 'wake', 'fight', 'target', 'leave', 'attack delay', 'heal delay',
                                        'damage', 'heal', 'phase', 'points', 'stand', 'miss'), 1)}   # new ones only at the end
MASK = (1 << 32) - 1


def stream(seed: int, purpose: str, thing: int = 0, life: int = 0) -> Random:
    """A generator that depends on these four values and on nothing else."""
    return Random((((seed & MASK) << 72 | PURPOSES[purpose] << 64) | (thing & MASK) << 32) | (life & MASK))
