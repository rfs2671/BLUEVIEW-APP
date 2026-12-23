"""The open-floor check as plan_clash_more calls it: pipes where people walk, and concrete that narrows a corridor (plan_clash_rooms)."""
from __future__ import annotations

from lib import plan_clash_rooms


def clash_more(ctx):
    return plan_clash_rooms.check(ctx)
