"""Agent interface.  Agents (human UI, AI, test bots) only *propose*; the engine judges."""
from __future__ import annotations

import asyncio
from typing import Optional

from .state import Action, Choice


class Agent:
    """Base agent: passes priority, keeps every hand, never attacks."""
    player = None
    name = "agent"

    async def act(self, game, p, legal: list) -> Action:
        return legal[0]

    async def choose(self, game, p, ch: Choice) -> list:
        return list(ch.default or ch.options[:ch.min])

    async def mulligan(self, game, p) -> bool:
        return True

    async def declare_attackers(self, game, p, candidates: list, opponents: list) -> dict:
        return {}

    async def declare_blockers(self, game, p, attackers: list, blockers: list) -> dict:
        return {}

    def notify(self, game, msg: str):
        pass


class RandomAgent(Agent):
    """Plays uniformly random legal moves - used to fuzz the engine."""

    def __init__(self, rng):
        self.rng = rng

    async def act(self, game, p, legal):
        non_pass = [a for a in legal if a.kind != "pass"]
        if non_pass and self.rng.random() < 0.8:
            return self.rng.choice(non_pass)
        return legal[0]

    async def choose(self, game, p, ch):
        n = self.rng.randint(ch.min, ch.max) if ch.max >= ch.min else ch.min
        n = min(n, len(ch.options))
        if ch.kind == "yesno":
            return [self.rng.choice([True, False])]
        return self.rng.sample(ch.options, n)

    async def mulligan(self, game, p):
        lands = sum(1 for o in p.hand if "land" in o.d.types)
        return 2 <= lands <= 5 or p.mulligans >= 2

    async def declare_attackers(self, game, p, cands, opps):
        return {o: self.rng.choice(opps) for o in cands if self.rng.random() < 0.5}

    async def declare_blockers(self, game, p, attackers, blockers):
        out = {}
        used = set()
        for a in attackers:
            if self.rng.random() < 0.5:
                free = [b for b in blockers if b.id not in used and game.can_block(b, a)]
                if free:
                    b = self.rng.choice(free)
                    out[b] = a
                    used.add(b.id)
        return out
