"""Durable LangGraph runtime for the OpsDesk agent.

This is the only module in opsdesk.agent that imports LangGraph.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

import structlog
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg_pool import AsyncConnectionPool

from opsdesk.agent import graph, persistence
from opsdesk.agent.casefile import BudgetState, CaseFile, PrincipalSnapshot
from opsdesk.agent.events import (
    AgentStreamEvent,
    AssistantMessageEvent,
    RunCompletedEvent,
    RunEndedData,
    RunFailedEvent,
    RunStartedData,
    RunStartedEvent,
)
from opsdesk.agent.nodes import NodeHooks
from opsdesk.agent.schemas import AgentMessage, AgentRun, RunStatus
from opsdesk.ai.public import get_gateway
from opsdesk.core import tenancy
from opsdesk.core.config import get_settings
from opsdesk.core.events import EventEnvelope
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now

log = structlog.get_logger(__name__)


def _psycopg_dsn(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@dataclass
class _WorkItem:
    kind: str  # "message" | "resume"
    principal: Principal
    session_id: str
    run_id: str
    message: AgentMessage | None = None
    payload: dict[str, Any] | None = None


class AgentRuntime:
    """Manages the LangGraph Postgres checkpointer, per-session execution queue, and event stream."""

    def __init__(self, database_url: str | None = None) -> None:
        self._database_url = database_url
        self._pool: AsyncConnectionPool[Any] | None = None
        self._checkpointer: AsyncPostgresSaver | None = None
        self._compiled: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._start_lock: asyncio.Lock | None = None

        # shortcut: in-process stream log, lost on restart; persist when needed
        self._session_events: dict[str, list[AgentStreamEvent]] = {}
        self._run_events: dict[str, list[AgentStreamEvent]] = {}
        self._session_notify: dict[str, asyncio.Condition] = {}

        # One active run per session: FIFO queue + single worker task per session.
        self._queues: dict[str, deque[_WorkItem]] = {}
        self._workers: dict[str, asyncio.Task[None]] = {}
        self._active_run_id: dict[str, str] = {}
        self._bg_tasks: set[asyncio.Task[None]] = set()
        self._handled_event_ids: set[str] = set()

    async def start(self) -> None:
        """Open the Postgres checkpointer pool and compile the LangGraph StateGraph."""
        loop = asyncio.get_running_loop()
        if self._compiled is not None and self._loop is loop:
            return
        if self._pool is not None and self._loop is not loop:
            # Event loop changed (e.g. across pytest tests): discard stale pool references.
            self._pool = None
            self._checkpointer = None
            self._compiled = None
            self._start_lock = None
            self._session_notify.clear()
            self._workers.clear()
            self._queues.clear()

        if self._start_lock is None:
            self._start_lock = asyncio.Lock()

        async with self._start_lock:
            if self._compiled is not None and self._loop is loop:
                return
            dsn = _psycopg_dsn(self._database_url or get_settings().database_url)
            pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
                conninfo=dsn,
                min_size=1,
                max_size=10,
                open=False,
                kwargs={
                    "autocommit": True,
                    "prepare_threshold": 0,
                    "options": "-c search_path=agent_ckpt",
                },
            )
            await pool.open()
            checkpointer = AsyncPostgresSaver(pool)
            # Migration 0002_agent_tables.py already creates agent_ckpt tables; never call setup().
            self._pool = pool
            self._checkpointer = checkpointer
            self._compiled = self._build_graph(checkpointer)
            self._loop = loop

    async def close(self) -> None:
        """Wait for active workers and close the checkpointer connection pool."""
        workers = list(self._workers.values())
        for task in workers:
            if not task.done():
                task.cancel()
        for task in workers:
            with suppress(asyncio.CancelledError, Exception):
                await task
        self._workers.clear()
        self._queues.clear()
        self._active_run_id.clear()
        if self._pool is not None:
            with suppress(Exception):
                await self._pool.close()
        self._pool = None
        self._checkpointer = None
        self._compiled = None
        self._loop = None
        self._start_lock = None

    def clear_stream_logs(self) -> None:
        self._session_events.clear()
        self._run_events.clear()
        self._handled_event_ids.clear()

    def _emit(self, session_id: str, event: AgentStreamEvent) -> None:
        self._session_events.setdefault(session_id, []).append(event)
        run_id = self._active_run_id.get(session_id)
        if run_id is not None:
            self._run_events.setdefault(run_id, []).append(event)
        cond = self._session_notify.get(session_id)
        if cond is not None:
            task = asyncio.create_task(self._notify_all(cond))
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)

    @staticmethod
    async def _notify_all(cond: asyncio.Condition) -> None:
        async with cond:
            cond.notify_all()

    def _build_graph(self, checkpointer: AsyncPostgresSaver) -> Any:
        hooks = NodeHooks(emit=self._emit, interrupt=interrupt)
        builder = StateGraph(CaseFile)

        for name, fn in graph.NODES.items():

            def _make_node(node_fn: graph.NodeFn) -> Any:
                async def _wrapped(state: CaseFile) -> CaseFile:
                    out = await node_fn(state, hooks)
                    gateway_spent = get_gateway().budget.spent.get(out.run_id, Money.zero()).amount_minor
                    if gateway_spent > out.budget.spent_minor:
                        out.budget.spent_minor = gateway_spent
                    return out

                return _wrapped

            builder.add_node(name, _make_node(fn))

        builder.add_edge(START, graph.ENTRY_NODE)
        builder.add_conditional_edges(
            "understand",
            graph.route_after_understand,
            {"resolve_context": "resolve_context", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "resolve_context",
            graph.route_after_resolve_context,
            {"plan": "plan", "await_clarify": "await_clarify", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "await_clarify",
            graph.route_after_clarify,
            {"plan": "plan", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "plan",
            graph.route_after_plan,
            {"investigate": "investigate", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "investigate",
            graph.route_after_investigate,
            {"analyse_documents": "analyse_documents", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "analyse_documents",
            graph.route_after_analyse_documents,
            {"reason": "reason", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "reason",
            graph.route_after_reason,
            {"converse": "converse", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "converse",
            graph.route_after_converse,
            {"await_consent": "await_consent", "execute": "execute", "handoff": "handoff", "end": END},
        )
        builder.add_conditional_edges(
            "await_consent",
            graph.route_after_await_consent,
            {"execute": "execute", "consent_remind": "consent_remind"},
        )
        builder.add_conditional_edges(
            "consent_remind",
            graph.route_after_consent_remind,
            {"await_consent": "await_consent", "handoff": "handoff"},
        )
        builder.add_conditional_edges(
            "execute",
            graph.route_after_execute,
            {
                "verify": "verify",
                "reason": "reason",
                "await_external": "await_external",
                "handoff": "handoff",
                "end": END,
            },
        )
        builder.add_conditional_edges(
            "await_external",
            graph.route_after_await_external,
            {"reason": "reason", "execute": "execute", "verify": "verify", "handoff": "handoff", "end": END},
        )
        builder.add_conditional_edges(
            "verify",
            graph.route_after_verify,
            {"handoff": "handoff", "end": END},
        )
        builder.add_edge("handoff", END)
        return builder.compile(checkpointer=checkpointer)

    def _ensure_worker(self, session_id: str) -> None:
        existing = self._workers.get(session_id)
        if existing is None or existing.done():
            self._workers[session_id] = asyncio.create_task(self._worker_loop(session_id))

    async def handle_message(self, principal: Principal, session_id: str, message: AgentMessage) -> str:
        """Store the user message, enqueue a run for the session, and return run_id immediately."""
        await self.start()
        run_id = message.run_id or new_id("run")
        msg = message if message.run_id == run_id else message.model_copy(update={"run_id": run_id})
        await persistence.add_message(principal, msg)

        run = AgentRun(
            id=run_id,
            session_id=session_id,
            trigger="user_message",
            status="running",
            stage="understand",
            started_at=msg.created_at,
        )
        await persistence.upsert_run(principal, run)

        self._queues.setdefault(session_id, deque()).append(
            _WorkItem(kind="message", principal=principal, session_id=session_id, run_id=run_id, message=msg)
        )
        self._ensure_worker(session_id)
        return run_id

    async def resume(self, principal: Principal, session_id: str, payload: dict[str, Any]) -> str:
        """Resume a paused graph thread (e.g. after a consent decision) in the session's worker."""
        await self.start()
        config = {"configurable": {"thread_id": session_id}}
        snapshot = await self._compiled.aget_state(config)
        resumed_run_id = self._run_id_from_snapshot(snapshot) or new_id("run")

        self._queues.setdefault(session_id, deque()).append(
            _WorkItem(
                kind="resume",
                principal=principal,
                session_id=session_id,
                run_id=resumed_run_id,
                payload=dict(payload),
            )
        )
        self._ensure_worker(session_id)
        return resumed_run_id

    @staticmethod
    def _correlation_key_for_event(event: EventEnvelope) -> str | None:
        if event.type == "supply.waiver.decided":
            val = event.data.get("waiver_id")
            return str(val) if val else None
        if event.type == "supply.side_message.added":
            if str(event.data.get("author_kind") or "") != "supplier":
                return None
            val = event.data.get("side_conversation_id")
            return str(val) if val else None
        if event.type == "transactions.approval.decided":
            val = event.data.get("approval_id")
            return str(val) if val else None
        if event.type == "transactions.operation.state_changed":
            if str(event.data.get("to") or "") not in ("confirmed", "failed"):
                return None
            val = event.data.get("operation_id")
            return str(val) if val else None
        if event.type == "travel.refund.status_changed":
            val = event.data.get("refund_ref")
            return str(val) if val else None
        return None

    async def resume_on_event(self, event: EventEnvelope, *, wait: bool = True) -> int:
        """Resume any runs waiting on `event` (contract §13), idempotently by `event.id`."""
        if event.id in self._handled_event_ids:
            return 0
        correlation_key = self._correlation_key_for_event(event)
        if not correlation_key:
            return 0

        await self.start()
        sys_principal = tenancy.system_principal(event.agency_id)
        waiting = await persistence.find_waiting_runs(sys_principal, correlation_key)
        if not waiting:
            return 0

        resumed = 0
        for rec in waiting:
            config = {"configurable": {"thread_id": rec.session_id}}
            snapshot = await self._compiled.aget_state(config)
            intr_val = self._pending_interrupt_value(snapshot)
            if intr_val is None or intr_val.get("kind") != "external":
                await persistence.resolve_wait(sys_principal, correlation_key)
                continue
            expected_key = str(intr_val.get("correlation_key") or "")
            if expected_key and expected_key != correlation_key:
                continue
            resume_principal = (
                Principal(
                    user_id=rec.user_id,
                    role="agency_user",
                    agency_id=rec.agency_id,
                    display_name="Agency User",
                )
                if rec.user_id
                else sys_principal
            )
            await self.resume(
                resume_principal,
                rec.session_id,
                {
                    "kind": "external",
                    "event_id": event.id,
                    "event_type": event.type,
                    "correlation_key": correlation_key,
                    "data": dict(event.data),
                },
            )
            if wait:
                try:
                    # Stay below core.events.HANDLER_TIMEOUT_S (10s) so slow resumed turns don't trigger relay retries.
                    await self.wait_idle(rec.session_id, timeout_s=8.0)
                except TimeoutError:
                    pass
            resumed += 1
        if resumed > 0:
            self._handled_event_ids.add(event.id)
        return resumed

    async def wait_idle(self, session_id: str, timeout_s: float = 30.0) -> None:
        """Wait until all queued work for session_id finishes or pauses at an interrupt."""
        task = self._workers.get(session_id)
        if task is not None and not task.done():
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout_s)

    def has_active_work(self, session_id: str) -> bool:
        task = self._workers.get(session_id)
        return task is not None and not task.done()

    def session_events(self, session_id: str) -> list[AgentStreamEvent]:
        return list(self._session_events.get(session_id, []))

    def run_events(self, run_id: str) -> list[AgentStreamEvent]:
        return list(self._run_events.get(run_id, []))

    async def stream_session_events(
        self,
        session_id: str,
        after: int = -1,
        *,
        follow: bool = True,
        heartbeat_s: float = 15.0,
    ) -> AsyncIterator[tuple[int, AgentStreamEvent] | None]:
        """Yield (index, event) for session_id after `after`.

        follow=True keeps the stream open for later runs and yields None every `heartbeat_s` while idle (the
        browser client does not reconnect after a clean close). follow=False ends once no run is active.
        """
        cond = self._session_notify.setdefault(session_id, asyncio.Condition())
        cursor = max(0, after + 1)

        while True:
            events = self._session_events.get(session_id, [])
            while cursor < len(events):
                yield cursor, events[cursor]
                cursor += 1

            if not follow and not self.has_active_work(session_id):
                break

            async with cond:
                if cursor < len(self._session_events.get(session_id, [])):
                    continue
                if not follow and not self.has_active_work(session_id):
                    continue
                try:
                    await asyncio.wait_for(cond.wait(), timeout=heartbeat_s)
                except TimeoutError:
                    if follow:
                        yield None
                        continue
                    break

    async def _worker_loop(self, session_id: str) -> None:
        queue = self._queues.setdefault(session_id, deque())
        try:
            while queue:
                item = queue.popleft()
                if item.kind == "message":
                    await self._run_message_item(item)
                elif item.kind == "resume":
                    await self._run_resume_item(item)
        finally:
            self._active_run_id.pop(session_id, None)
            cond = self._session_notify.get(session_id)
            if cond is not None:
                async with cond:
                    cond.notify_all()

    @staticmethod
    def _pending_interrupt_value(snapshot: Any) -> dict[str, Any] | None:
        tasks = getattr(snapshot, "tasks", None) or ()
        for task in tasks:
            for intr in getattr(task, "interrupts", None) or ():
                val = getattr(intr, "value", None)
                if isinstance(val, dict):
                    return dict(val)
        return None

    @classmethod
    def _pending_interrupt_kind(cls, snapshot: Any) -> str | None:
        val = cls._pending_interrupt_value(snapshot)
        if val is not None and isinstance(val.get("kind"), str):
            return str(val["kind"])
        return None

    @staticmethod
    def _run_id_from_snapshot(snapshot: Any) -> str | None:
        values = getattr(snapshot, "values", None)
        if isinstance(values, dict) and isinstance(values.get("run_id"), str):
            return str(values["run_id"])
        if isinstance(values, CaseFile):
            return values.run_id
        return None

    async def _run_message_item(self, item: _WorkItem) -> None:
        assert item.message is not None
        session_id = item.session_id
        principal = item.principal
        config = {"configurable": {"thread_id": session_id}}

        snapshot = await self._compiled.aget_state(config)
        pending_kind = self._pending_interrupt_kind(snapshot)

        # If the session is paused on an external wait (supplier/approval), preserve the checkpoint!
        if pending_kind == "external":
            original_run_id = self._run_id_from_snapshot(snapshot) or item.run_id
            self._active_run_id[session_id] = original_run_id
            reply = AgentMessage(
                id=new_id("amsg"),
                session_id=session_id,
                role="assistant",
                content=(
                    "I am still waiting for the external response before proceeding. "
                    "I will update you as soon as it arrives."
                ),
                created_at=now(),
                run_id=original_run_id,
            )
            await persistence.add_message(principal, reply)
            self._emit(session_id, AssistantMessageEvent(data=reply))
            await persistence.update_session_status(principal, session_id, "waiting_external")
            if item.run_id != original_run_id:
                await persistence.upsert_run(
                    principal,
                    AgentRun(
                        id=item.run_id,
                        session_id=session_id,
                        trigger="user_message",
                        status="completed",
                        stage="done",
                        started_at=item.message.created_at,
                        ended_at=now(),
                    ),
                )
            return

        # If the session is paused waiting for a disambiguation answer or consent decision, resume that interrupt!
        if pending_kind in ("clarify", "consent"):
            original_run_id = self._run_id_from_snapshot(snapshot) or item.run_id
            self._active_run_id[session_id] = original_run_id
            resume_payload = (
                {"kind": "clarify", "answer": item.message.content}
                if pending_kind == "clarify"
                else {"kind": "user_message", "text": item.message.content, "message_id": item.message.id}
            )
            try:
                result = await self._compiled.ainvoke(Command(resume=resume_payload), config=config)
                await self._finalize_after_invoke(principal, session_id, original_run_id, result, config)
                if item.run_id != original_run_id:
                    await persistence.upsert_run(
                        principal,
                        AgentRun(
                            id=item.run_id,
                            session_id=session_id,
                            trigger="user_message",
                            status="completed",
                            stage="done",
                            started_at=item.message.created_at,
                            ended_at=now(),
                        ),
                    )
            except Exception as exc:
                log.error(
                    "agent_wait_resume_failed",
                    pending_kind=pending_kind,
                    session_id=session_id,
                    run_id=original_run_id,
                    exc_info=exc,
                )
                await self._mark_failed(principal, session_id, original_run_id, item.message.created_at)
            return

        # Normal new run for this message.
        self._active_run_id[session_id] = item.run_id
        self._emit(session_id, RunStartedEvent(data=RunStartedData(run_id=item.run_id, trigger="user_message")))

        limit_minor = get_settings().model_budget_inr_per_run * 100
        initial = CaseFile(
            session_id=session_id,
            run_id=item.run_id,
            principal=PrincipalSnapshot.from_principal(principal),
            messages=[item.message],
            budget=BudgetState(spent_minor=0, limit_minor=limit_minor),
        )
        try:
            result = await self._compiled.ainvoke(initial, config=config)
            await self._finalize_after_invoke(principal, session_id, item.run_id, result, config)
        except Exception as exc:
            log.error("agent_run_failed", session_id=session_id, run_id=item.run_id, exc_info=exc)
            await self._mark_failed(principal, session_id, item.run_id, item.message.created_at)

    async def _run_resume_item(self, item: _WorkItem) -> None:
        session_id = item.session_id
        principal = item.principal
        run_id = item.run_id
        config = {"configurable": {"thread_id": session_id}}

        self._active_run_id[session_id] = run_id
        try:
            result = await self._compiled.ainvoke(Command(resume=item.payload or {}), config=config)
            await self._finalize_after_invoke(principal, session_id, run_id, result, config)
        except Exception as exc:
            log.error("agent_resume_failed", session_id=session_id, run_id=run_id, exc_info=exc)
            await self._mark_failed(principal, session_id, run_id, now())

    async def _finalize_after_invoke(
        self,
        principal: Principal,
        session_id: str,
        run_id: str,
        result: Any,
        config: dict[str, Any],
    ) -> None:
        snapshot = await self._compiled.aget_state(config)
        state = result if isinstance(result, CaseFile) else CaseFile.model_validate(result)
        is_interrupted = bool(getattr(snapshot, "next", ()))

        gateway_spent = get_gateway().budget.spent.get(run_id, Money.zero()).amount_minor
        spent_minor = max(state.budget.spent_minor, gateway_spent)
        if spent_minor > state.budget.spent_minor:
            state.budget.spent_minor = spent_minor
        cost = Money(amount_minor=spent_minor)
        if is_interrupted:
            pending_kind = self._pending_interrupt_kind(snapshot)
            is_ext = pending_kind == "external"
            status: RunStatus = "waiting_external" if is_ext else "waiting_user"
            await persistence.upsert_run(
                principal,
                AgentRun(
                    id=run_id,
                    session_id=session_id,
                    trigger="user_message",
                    status=status,
                    stage=state.stage,
                    started_at=state.messages[0].created_at if state.messages else now(),
                    ended_at=None,
                    cost=cost,
                ),
            )
            await persistence.update_session_status(
                principal, session_id, "waiting_external" if is_ext else "waiting_user"
            )
            return

        final_status: RunStatus = state.final_status if state.final_status != "running" else "completed"
        ended = now()
        await persistence.upsert_run(
            principal,
            AgentRun(
                id=run_id,
                session_id=session_id,
                trigger="user_message",
                status=final_status,
                stage="done" if final_status == "completed" else state.stage,
                started_at=state.messages[0].created_at if state.messages else ended,
                ended_at=ended,
                cost=cost,
            ),
        )
        await persistence.update_session_status(principal, session_id, "active")
        self._emit(
            session_id,
            RunCompletedEvent(data=RunEndedData(run_id=run_id, status=final_status, cost=cost)),
        )

    async def _mark_failed(self, principal: Principal, session_id: str, run_id: str, started_at: Any) -> None:
        ended = now()
        cost = get_gateway().budget.spent.get(run_id, Money.zero())
        await persistence.upsert_run(
            principal,
            AgentRun(
                id=run_id,
                session_id=session_id,
                trigger="user_message",
                status="failed",
                stage="done",
                started_at=started_at,
                ended_at=ended,
                cost=cost,
            ),
        )
        await persistence.update_session_status(principal, session_id, "active")
        self._emit(
            session_id,
            RunFailedEvent(data=RunEndedData(run_id=run_id, status="failed", cost=cost)),
        )


_runtime: AgentRuntime | None = None


def get_runtime() -> AgentRuntime:
    global _runtime
    if _runtime is None:
        _runtime = AgentRuntime()
    return _runtime


def set_runtime(runtime: AgentRuntime | None) -> None:
    global _runtime
    _runtime = runtime
