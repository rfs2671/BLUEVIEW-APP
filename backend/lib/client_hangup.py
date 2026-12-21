"""A phone that hangs up mid-request is not a server crash.

Starlette's BaseHTTPMiddleware.call_next raises RuntimeError("No response
returned.") when the app below it finishes without ever sending a response
start. That is what a client disconnect looks like from inside a middleware.
Unhandled, it reaches Sentry as a crash.

Only that exact error, and only while the client is verifiably gone, becomes a
499. Anything else propagates unchanged.
"""
import logging
import time

from starlette.responses import Response

logger = logging.getLogger("levelog.request")

CLIENT_CLOSED_REQUEST = 499
_NO_RESPONSE = "No response returned."


async def guard_hangup(request, run):
    started = time.monotonic()
    try:
        return await run()
    except RuntimeError as err:
        if str(err) != _NO_RESPONSE:
            raise
        try:
            gone = await request.is_disconnected()
        except Exception:
            gone = False
        if not gone:
            raise
        logger.info(
            "[hangup] client disconnected %s %s elapsed_ms=%d",
            request.method,
            request.url.path,
            int((time.monotonic() - started) * 1000),
        )
        return Response(status_code=CLIENT_CLOSED_REQUEST)
