"""lib.page_clock.Away (the wait for a reading service that turns us away) on a clock of its own: a pause passes in
no time, and `slept` says how long it was. No test waits on the wall clock."""
import asyncio

from lib import page_clock


def quick_away():
    slept, now = [], [1000.0]

    async def sleep(s):
        slept.append(s)
        now[0] += s
        await asyncio.sleep(0)
    away = page_clock.Away(clock=lambda: now[0], sleep=sleep, rand=lambda: 0.5)
    away.slept, away.time = slept, now
    return away
