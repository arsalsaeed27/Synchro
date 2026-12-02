"""``WS /ws/runs/{id}?token=...``: the live stream of a run (FRONTEND.md).

Authentication is the ``token`` query parameter, because browsers cannot set headers on a
WebSocket (the access log masks it). The socket is accepted first so that the browser can read
the close code: 4401 bad or missing token, 4404 unknown run, 1000 after ``run_end``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Final

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from synchro.api.deps import AppContext
from synchro.domain.enums import RunStatus
from synchro.errors import AuthError, NotFoundError
from synchro.ids import RunId
from synchro.repositories.entity_repositories import RunRepository, UserRepository
from synchro.runtime.broadcaster import Message, Subscription, run_end_message, status_message
from synchro.services.analytics_service import summary_value

log = logging.getLogger(__name__)

CLOSE_NORMAL: Final = 1000
CLOSE_UNAUTHORISED: Final = 4401
CLOSE_NOT_FOUND: Final = 4404
_FINAL: Final = (RunStatus.COMPLETED, RunStatus.FAILED)

router = APIRouter(tags=["live stream"])


def _opening(context: AppContext, token: str, run_id: RunId) -> tuple[Message, Message | None]:
    """Check the caller and read the run: its status, and ``run_end`` if it is already over."""
    claims = context.tokens.decode(token)  # any signed-in role may watch
    with context.database.session() as session:
        if UserRepository(session).get(claims.user_id) is None:
            raise AuthError("This account no longer exists")
        run = RunRepository(session).require(run_id)
        status = status_message(
            run_id, run.status.value, run.speed.value, run.paused, run.sim_time_sec
        )
        if run.status not in _FINAL:
            return status, None
        return status, run_end_message(
            run.status.value, summary_value(run) if run.summary else None, run.error_message
        )


async def _send(websocket: WebSocket, subscription: Subscription, ready: asyncio.Event) -> None:
    """Forward buffered messages until ``run_end``. A slow client only delays itself."""
    while True:
        ready.clear()
        while (message := subscription.pop()) is not None:
            await websocket.send_json(message)
            if message["type"] == "run_end":
                return
        await ready.wait()


async def _until_disconnect(websocket: WebSocket) -> None:
    """Read (and ignore) client messages so that a closed socket is noticed at once."""
    while (await websocket.receive())["type"] != "websocket.disconnect":
        pass


@router.websocket("/ws/runs/{run_id}")
async def stream_run(websocket: WebSocket, run_id: int, token: str = "") -> None:
    """Status and latest snapshot on connect, then everything until ``run_end``."""
    context: AppContext = websocket.app.state.context
    loop = asyncio.get_running_loop()
    ready = asyncio.Event()

    def wake() -> None:  # called from the follower thread of the run
        with contextlib.suppress(RuntimeError):  # the loop closed during shutdown
            loop.call_soon_threadsafe(ready.set)

    await websocket.accept()
    # subscribe BEFORE reading the database, so that a run ending in between is not missed
    subscription = context.broadcaster.subscribe(RunId(run_id), wake)
    try:
        try:
            status, ended = await run_in_threadpool(_opening, context, token, RunId(run_id))
        except AuthError as e:
            await websocket.close(CLOSE_UNAUTHORISED, e.message)
            return
        except NotFoundError as e:
            await websocket.close(CLOSE_NOT_FOUND, e.message)
            return
        if ended is not None:
            await websocket.send_json(status)
            await websocket.send_json(ended)
            await websocket.close(CLOSE_NORMAL)
            return
        # the live cache is fresher than the database, which is written asynchronously
        await websocket.send_json(context.broadcaster.last_status(RunId(run_id)) or status)
        sender = asyncio.create_task(_send(websocket, subscription, ready))
        receiver = asyncio.create_task(_until_disconnect(websocket))
        try:
            done, _ = await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
            if sender in done:
                sender.result()
                await websocket.close(CLOSE_NORMAL)
        finally:
            sender.cancel()
            receiver.cancel()
            await asyncio.gather(sender, receiver, return_exceptions=True)
    except WebSocketDisconnect:
        pass  # the viewer left; the run goes on
    finally:
        context.broadcaster.unsubscribe(subscription)
        if subscription.dropped:
            log.info("run %s: dropped %s messages for a slow viewer", run_id, subscription.dropped)
