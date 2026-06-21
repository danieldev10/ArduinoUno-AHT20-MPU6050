# Arduino Sensor Dashboard

Logs AHT20 + MPU6050 readings from an Arduino UNO into MySQL and serves a
live web dashboard.

```
Arduino (USB serial)
      │  CSV: temp,humid,gX,gY,gZ,aX,aY,aZ,mpuTemp  @ 2/sec
      ▼
collector.py ──► MySQL (database: dssgroundstation, table: readings)
                      │
                      ▼
                 server.py (FastAPI)  ──► browser dashboard (Chart.js)
                   REST + WebSocket
```

## Files

| File | Role |
|------|------|
| `db.py` | MySQL connection + schema + helpers |
| `collector.py` | Reads serial, writes rows to MySQL (has a `--simulate` mode) |
| `server.py` | FastAPI: REST history + live WebSocket, serves the dashboard |
| `static/index.html` | The dashboard (Chart.js, no build step) |
| `myAHTMPU.ino` | Arduino sketch (unchanged) |
| `visual.py` | Original matplotlib plotter (unchanged) |

## Setup

```bash
cd /Users/daniel/Documents/Arduino/myAHTMPU
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Database connection

Defaults match a local server: `root` with no password on `127.0.0.1:3306`,
database `dssgroundstation`. The table is created automatically on first run.
Override any of these with environment variables:

```bash
MYSQL_HOST=127.0.0.1 MYSQL_PORT=3306 \
MYSQL_USER=root MYSQL_PASSWORD=secret MYSQL_DB=dssgroundstation \
python collector.py
```

## Run

You need **two terminals** (both with the venv activated).

**Terminal 1 — collector** (reads the Arduino):
```bash
python collector.py                      # uses /dev/cu.usbserial-A5069RR4
# or pick a port:
python collector.py --port /dev/cu.xxxx
# or test with no hardware:
python collector.py --simulate
```

**Terminal 2 — web server:**
```bash
uvicorn server:app --port 8000
```

Then open <http://localhost:8000>.

> Tip: try `--simulate` first to confirm the dashboard works, then switch to the
> real Arduino. Make sure `visual.py` is **not** running at the same time —
> only one program can hold the serial port.

## Dashboard features

- **Live view** — real-time rolling charts over WebSocket (default).
- **Time-range selector** — switch to "Last 5 min / hour / 24 hours". Range views
  pull a snapshot from the DB and auto-refresh every 5s. Long windows are
  **downsampled** to ~300 points so the charts stay smooth.
- **Export CSV** — downloads the data; respects the selected time range.

## API

- `GET /api/latest` — most recent reading
- `GET /api/readings?limit=200` — newest N readings (chronological)
- `GET /api/readings?since_id=1234&limit=500` — readings after an id
- `GET /api/readings?start=<iso>&end=<iso>&max_points=300` — time window, downsampled
- `GET /api/export.csv?start=<iso>&end=<iso>` — CSV download (window optional)
- `WS /ws` — live stream of new readings (JSON per message)

## Data retention

The collector auto-deletes readings older than **30 days** (checked hourly).
Change it with an env var (`0` disables pruning entirely):

```bash
RETENTION_DAYS=7 python collector.py        # keep one week
RETENTION_DAYS=0 python collector.py        # keep everything forever
```

## Notes

- Timestamps are stored as `DATETIME(6)` in **UTC**; only the browser converts
  to local time for display.
- Data rate is ~2 rows/sec (~172k/day) — trivial for MySQL. The `ts` column is
  indexed so time-range queries stay fast as the table grows.
- To inspect the DB directly:
  `mysql -u root dssgroundstation -e "SELECT COUNT(*) FROM readings;"`
