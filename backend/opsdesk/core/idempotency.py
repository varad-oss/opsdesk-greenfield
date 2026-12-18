"""Idempotency-Key middleware. Stub at I0: it forwards requests unchanged.

M2-05 stores (key, principal, route, body hash) for 24 h and replays the stored response (contract §9).
Nothing should rely on replay protection until then.
"""

from starlette.types import ASGIApp, Receive, Scope, Send


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.app(scope, receive, send)
