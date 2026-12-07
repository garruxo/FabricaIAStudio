"""Measured transfer and production state shared by the API and local workers."""
import asyncio
from contextlib import closing
import logging
import mimetypes
import os
from pathlib import Path
import shutil
import sqlite3
import time
import uuid

from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import FileResponse, JSONResponse
from starlette.websockets import WebSocketDisconnect

LOG = logging.getLogger(__name__)
ROOT = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
CENTRAL = "genesis-central"
FACTORY = "genesis-factory"
STALE_SECONDS = 120


def database():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "synapse.sqlite3", timeout=2)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS transfers (
            id TEXT PRIMARY KEY, task_id TEXT, origin TEXT NOT NULL, destination TEXT NOT NULL,
            name TEXT NOT NULL, kind TEXT NOT NULL, transport TEXT NOT NULL,
            total INTEGER, bytes INTEGER NOT NULL, rate REAL NOT NULL, state TEXT NOT NULL,
            started REAL NOT NULL, updated REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS transfers_updated ON transfers(updated);
        CREATE TABLE IF NOT EXISTS transfer_events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, transfer_id TEXT NOT NULL, state TEXT NOT NULL,
            total INTEGER, bytes INTEGER NOT NULL, rate REAL NOT NULL, timestamp REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS production (
            id TEXT PRIMARY KEY, task_id TEXT NOT NULL, stage TEXT NOT NULL,
            state TEXT NOT NULL, updated REAL NOT NULL
        );
    """)
    return db


def file_kind(name):
    media = (mimetypes.guess_type(name)[0] or "").split("/")[0]
    if media in {"video", "image", "audio"}:
        return media
    suffix = Path(name).suffix.lower()
    if suffix in {".txt", ".md", ".srt", ".vtt"}:
        return "script"
    if suffix in {".json", ".yaml", ".yml"}:
        return "order"
    return "file"


class Transfer:
    def __init__(self, origin, destination, name, total=None, task_id=None, transport="http"):
        self.id = uuid.uuid4().hex
        self.bytes = 0
        self.total = total
        self.recorded = 0
        self.started = self.updated = time.time()
        self.closed = False
        self.persisted = False
        if not origin or not destination or origin == destination:
            return
        try:
            with closing(database()) as db, db:
                db.execute("INSERT INTO transfers VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (self.id, task_id, origin, destination, name, file_kind(name), transport,
                            total, 0, 0, "started", self.started, self.started))
                db.execute("""DELETE FROM transfers WHERE state IN ('complete','cancelled','error')
                    AND id IN (SELECT id FROM transfers ORDER BY updated DESC LIMIT -1 OFFSET 1000)""")
                self.event(db, "started", 0, self.started)
            self.persisted = True
        except (sqlite3.Error, OSError):
            LOG.exception("No se pudo registrar el inicio de transferencia")

    def event(self, db, state, rate, at):
        db.execute("""INSERT INTO transfer_events(transfer_id,state,total,bytes,rate,timestamp)
                      VALUES(?,?,?,?,?,?)""", (self.id, state, self.total, self.bytes, rate, at))
        if state in {"complete", "cancelled", "error"}:
            db.execute("DELETE FROM transfer_events WHERE seq <= (SELECT MAX(seq)-5000 FROM transfer_events)")

    def advance(self, count):
        self.bytes += count
        if time.time() - self.updated >= 0.4:
            self.save("progress")

    def finish(self, state):
        if not self.closed:
            self.closed = True
            self.save(state)

    def save(self, state):
        if not self.persisted:
            return
        now = time.time()
        rate = (self.bytes - self.recorded) / max(0.001, now - self.updated)
        if state == "complete" and rate == 0:
            rate = self.bytes / max(0.001, now - self.started)
        try:
            with closing(database()) as db, db:
                db.execute("UPDATE transfers SET total=?,bytes=?,rate=?,state=?,updated=? WHERE id=?",
                           (self.total, self.bytes, rate, state, now, self.id))
                self.event(db, state, rate, now)
        except (sqlite3.Error, OSError):
            LOG.exception("No se pudo actualizar la transferencia")
        self.updated, self.recorded = now, self.bytes


def production(task_id, stage, state):
    if not task_id:
        return
    try:
        with closing(database()) as db, db:
            db.execute("INSERT OR REPLACE INTO production VALUES(?,?,?,?,?)",
                       (f"{task_id}:{stage}", task_id, stage, state, time.time()))
            db.execute("DELETE FROM production WHERE id IN (SELECT id FROM production ORDER BY updated DESC LIMIT -1 OFFSET 500)")
    except (sqlite3.Error, OSError):
        LOG.exception("No se pudo registrar el procesamiento")


class OrderResponse(JSONResponse):
    def __init__(self, content, node_id, transport):
        super().__init__(content)
        self.node_id = node_id
        self.transport = transport
        self.task = content.get("task")

    async def __call__(self, scope, receive, send):
        if not self.task:
            return await super().__call__(scope, receive, send)
        meter = await run_in_threadpool(Transfer, CENTRAL, self.node_id, "orden.json", len(self.body),
                                        self.task["task_id"], self.transport)
        try:
            await super().__call__(scope, receive, send)
        except BaseException:
            meter.finish("cancelled")
            raise
        meter.bytes = len(self.body)
        await run_in_threadpool(meter.finish, "complete")


class MeteredFile(FileResponse):
    """Count body bytes handed to ASGI, retaining FileResponse range handling."""
    def __init__(self, path, *, origin, destination, task_id=None, transport="http", **options):
        super().__init__(path, **options)
        self.origin, self.destination, self.task_id = origin, destination, task_id
        self.transport = transport

    async def __call__(self, scope, receive, send):
        if scope["method"] == "HEAD" or not self.origin or not self.destination:
            return await super().__call__(scope, receive, send)
        # Disable the sendfile shortcut so ASGI body sizes can be observed.
        scope = {**scope, "extensions": {key: value for key, value in scope.get("extensions", {}).items()
                                         if key != "http.response.pathsend"}}
        transfer = None
        final_body_sent = False

        async def measured(message):
            nonlocal transfer, final_body_sent
            if message["type"] == "http.response.start" and message["status"] in {200, 206}:
                headers = dict(message["headers"])
                if headers.get(b"content-type", b"").startswith(b"multipart/byteranges"):
                    await send(message)
                    return
                raw = headers.get(b"content-length", b"")
                transfer = await run_in_threadpool(Transfer, self.origin, self.destination,
                                                   self.filename or Path(self.path).name,
                                                   int(raw) if raw.isdigit() else None, self.task_id, self.transport)
            if watcher.done():
                raise ClientDisconnect()
            await send(message)
            if message["type"] == "http.response.body":
                final_body_sent = not message.get("more_body", False)
                if transfer:
                    # Account for the accepted body before yielding to the disconnect watcher.
                    transfer.bytes += len(message.get("body", b""))
                    if not final_body_sent and time.time() - transfer.updated >= 0.4:
                        await run_in_threadpool(transfer.save, "progress")

        async def watch_disconnect():
            while (await receive())["type"] != "http.disconnect":
                pass

        watcher = asyncio.create_task(watch_disconnect())
        response = asyncio.create_task(super().__call__(scope, receive, measured))
        try:
            await asyncio.wait((response, watcher), return_when=asyncio.FIRST_COMPLETED)
            if not response.done() and not final_body_sent:
                response.cancel()
                await asyncio.gather(response, return_exceptions=True)
                if transfer:
                    await run_in_threadpool(transfer.finish, "cancelled")
                return
            await response
        except (asyncio.CancelledError, ClientDisconnect, OSError) as exc:
            if transfer:
                transfer.finish("cancelled" if isinstance(exc, (asyncio.CancelledError, ClientDisconnect, BrokenPipeError, ConnectionResetError)) else "error")
            raise
        except Exception:
            if transfer:
                await run_in_threadpool(transfer.finish, "error")
            raise
        else:
            if transfer:
                await run_in_threadpool(transfer.finish, "complete")
        finally:
            watcher.cancel()
            if not response.done():
                response.cancel()
            await asyncio.gather(response, watcher, return_exceptions=True)


def copy_to_production(source, target, task_id, *, origin=CENTRAL, destination=FACTORY):
    """Measure the existing copy from the central artifact store to production output."""
    source = Path(source)
    meter = Transfer(origin, destination, target.name, source.stat().st_size, task_id, "local")
    temporary = target.with_name(f".{target.name}.{meter.id}.part")
    try:
        with source.open("rb") as incoming, temporary.open("wb") as outgoing:
            while chunk := incoming.read(1024 * 1024):
                meter.advance(outgoing.write(chunk))
        shutil.copymode(source, temporary)
        temporary.replace(target)
    except BaseException as exc:
        temporary.unlink(missing_ok=True)
        meter.finish("cancelled" if isinstance(exc, (KeyboardInterrupt, SystemExit)) else "error")
        raise
    meter.finish("complete")


def snapshot():
    now = time.time()
    with closing(database()) as db:
        active = db.execute("""SELECT * FROM transfers WHERE state IN ('started','progress')
                              AND updated>? ORDER BY updated DESC""", (now - STALE_SECONDS,)).fetchall()
        history = db.execute("""SELECT * FROM transfers WHERE state NOT IN ('started','progress')
                              OR updated<=? ORDER BY updated DESC LIMIT 60""", (now - STALE_SECONDS,)).fetchall()
        stages = db.execute("SELECT * FROM production ORDER BY updated DESC LIMIT 60").fetchall()
    return {"type": "snapshot", "active": [dict(row) for row in active],
            "history": [{**dict(row), "state": "interrupted" if row["state"] in {"started", "progress"} else row["state"]}
                        for row in history], "production": [dict(row) for row in stages]}


def events_since(cursor):
    with closing(database()) as db:
        if cursor is None:
            return db.execute("SELECT COALESCE(MAX(seq),0) FROM transfer_events").fetchone()[0], []
        rows = db.execute("""SELECT e.*,t.task_id,t.origin,t.destination,t.name,t.kind,t.transport
                             FROM transfer_events e JOIN transfers t ON t.id=e.transfer_id
                             WHERE e.seq>? ORDER BY e.seq LIMIT 250""", (cursor,)).fetchall()
    return (rows[-1]["seq"] if rows else cursor), [dict(row) for row in rows]


async def stream(websocket, authorized, topology, *, browser_credential=None):
    credential = browser_credential or websocket.headers.get("authorization")
    if websocket.url.scheme != "wss" or not await run_in_threadpool(authorized, credential):
        await websocket.close(code=1008)
        return
    if browser_credential is None:
        await websocket.accept()
    previous = None
    cursor, _ = await run_in_threadpool(events_since, None)
    next_status = 0
    try:
        while True:
            if time.monotonic() >= next_status:
                if not await run_in_threadpool(authorized, credential):
                    await websocket.close(code=1008)
                    return
                await websocket.send_json(await run_in_threadpool(topology))
                next_status = time.monotonic() + 10
            current = await run_in_threadpool(snapshot)
            if current != previous:
                update = {"type": "snapshot", **{key: value for key, value in current.items()
                                                  if previous is None or value != previous[key]}}
                await websocket.send_json(update)
                previous = current
            cursor, events = await run_in_threadpool(events_since, cursor)
            if events:
                await websocket.send_json({"type": "events", "cursor": cursor, "events": events})
            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=0.5)
            except TimeoutError:
                continue
            if message["type"] == "websocket.disconnect":
                return
    except (WebSocketDisconnect, OSError):
        return
