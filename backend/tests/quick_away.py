"""lib.page_clock.Away (the wait for a reading service that turns us away) on a clock of its own: a pause passes in
no time, and `slept` says how long it was. No test waits on the wall clock."""
import asyncio

from lib import page_clock


def quick_away(give_up=3600.0):
    """`give_up`: how long an outage may last here (None: as long as in the app). It is walked through a pause at a time,
    and every ask is a few writes."""
    slept, now = [], [1000.0]

    async def sleep(s):
        slept.append(s)
        now[0] += s
        await asyncio.sleep(0)
    away = page_clock.Away(clock=lambda: now[0], sleep=sleep, rand=lambda: 0.5)
    away.LOOK_S = away.MOST_S
    away.GIVE_UP_S = away.GIVE_UP_S if give_up is None else give_up
    away.slept, away.time = slept, now
    return away
