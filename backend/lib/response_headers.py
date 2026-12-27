"""Browser protections on every answer the API gives.

Set only where the route has not set its own. `frame-ancestors` names our own
sites, because the web app shows the API's PDFs in a frame; nobody else may.
There is no script policy here: the gate page and the printed reports carry
inline script, and one that broke the gate would stop men checking in.
"""
from __future__ import annotations

from typing import Iterable


class ResponseHeadersMiddleware:
    def __init__(self, app, frame_origins: Iterable[str] = ()):
        self.app = app
        framers = " ".join(["'self'", *[o for o in frame_origins if o.startswith("https://")]])
        self.headers = [
            (b"strict-transport-security", b"max-age=31536000"),
            (b"x-content-type-options", b"nosniff"),
            (b"content-security-policy", f"frame-ancestors {framers}".encode()),
        ]

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with(message):
            if message["type"] == "http.response.start":
                have = {k.lower(): v for k, v in message.get("headers") or []}
                # A page's address can be the key to it (a gate, a punch link),
                # so no other site is told it. Not `no-referrer`: that would
                # also blank the Origin on our own forms.
                page = have.get(b"content-type", b"").startswith(b"text/html")
                referrer = b"same-origin" if page else b"strict-origin-when-cross-origin"
                message = {**message, "headers": [
                    *(message.get("headers") or []),
                    *[h for h in [*self.headers, (b"referrer-policy", referrer)]
                      if h[0] not in have]]}
            await send(message)

        await self.app(scope, receive, send_with)
