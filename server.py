import asyncio
import csv
import io
import math
import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import db

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
POLL_INTERVAL = 0.25  # seconds between checks for new rows

app = FastAPI(title="Arduino Sensor Dashboard")


class ConnectionManager:

    def __init__(self):
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket):
        self.active.discard(ws)

    async def broadcast(self, message: dict):
        dead = []
        for ws in self.active:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


def fetch_readings(limit=200, since_id=None):
    with db.connect() as conn:
        if since_id is not None:
            rows = conn.execute(
                "SELECT * FROM readings WHERE id > ? ORDER BY id ASC LIMIT ?",
                (since_id, limit),
            ).fetchall()
        else:
            # Grab the newest 'limit' rows, then flip to chronological order.
            rows = conn.execute(
                "SELECT * FROM readings ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            rows = list(reversed(rows))
    return [db.row_to_dict(r) for r in rows]


def _range_where(start, end):
    # Range boundaries arrive as ISO strings; normalize to naive UTC datetimes
    # so they compare correctly against the DATETIME(6) column.
    clauses, params = [], []
    if start:
        clauses.append("ts >= ?")
        params.append(db.parse_iso(start))
    if end:
        clauses.append("ts <= ?")
        params.append(db.parse_iso(end))
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def fetch_range(start=None, end=None, max_points=None):
    where, params = _range_where(start, end)
    with db.connect() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM readings {where}", params
        ).fetchone()["c"]

        stride = 1
        if max_points and total > max_points:
            stride = math.ceil(total / max_points)

        if stride > 1:
            joiner = "AND" if where else "WHERE"
            rows = conn.execute(
                f"SELECT * FROM readings {where} {joiner} (id % ?) = 0 ORDER BY id ASC",
                [*params, stride],
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM readings {where} ORDER BY id ASC", params
            ).fetchall()
    return [db.row_to_dict(r) for r in rows]


def latest_id():
    with db.connect() as conn:
        row = conn.execute("SELECT MAX(id) AS m FROM readings").fetchone()
        return row["m"] or 0

async def poll_new_rows():
    last_seen = latest_id()
    while True:
        await asyncio.sleep(POLL_INTERVAL)
        if not manager.active:
            # Nobody listening, keep last_seen current so we don't flood later.
            last_seen = latest_id()
            continue
        new_rows = fetch_readings(limit=500, since_id=last_seen)
        for row in new_rows:
            last_seen = max(last_seen, row["id"])
            await manager.broadcast(row)


@app.on_event("startup")
async def startup():
    db.init_db()
    asyncio.create_task(poll_new_rows())

@app.get("/")
async def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/latest")
async def api_latest():
    rows = fetch_readings(limit=1)
    return rows[-1] if rows else {}


@app.get("/api/readings")
async def api_readings(
    limit: int = 200,
    since_id: int | None = None,
    start: str | None = None,
    end: str | None = None,
    max_points: int | None = None,
):
    # Time-window query (used by the dashboard's range selector).
    if start or end or max_points:
        max_points = max(1, min(max_points or 500, 5000))
        return fetch_range(start=start, end=end, max_points=max_points)
    # Otherwise: newest N rows (or rows after an id).
    limit = max(1, min(limit, 5000))  # clamp to keep responses sane
    return fetch_readings(limit=limit, since_id=since_id)


@app.get("/api/export.csv")
async def export_csv(start: str | None = None, end: str | None = None):
    """Stream all readings in the (optional) time window as a CSV download."""
    columns = ["id", "ts", *db.VALUE_COLUMNS]
    where, params = _range_where(start, end)

    def generate():
        buf = io.StringIO()
        writer = csv.writer(buf)

        def flush():
            data = buf.getvalue()
            buf.seek(0)
            buf.truncate(0)
            return data

        writer.writerow(columns)
        yield flush()

        with db.connect() as conn:
            for row in conn.execute(
                f"SELECT * FROM readings {where} ORDER BY id ASC", params
            ):
                writer.writerow([row[c] for c in columns])
                yield flush()

    headers = {"Content-Disposition": "attachment; filename=sensor_readings.csv"}
    return StreamingResponse(generate(), media_type="text/csv", headers=headers)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await manager.connect(ws)
    try:
        # Send recent history immediately so the charts aren't empty on connect.
        for row in fetch_readings(limit=100):
            await ws.send_json(row)
        # Then just stay open; the poller does the pushing.
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception:
        manager.disconnect(ws)


# Serve any other static assets (if you add CSS/JS files later).
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
