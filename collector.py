import argparse
import math
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone

import db

DEFAULT_PORT = os.environ.get("SERIAL_PORT", "/dev/cu.usbserial-A5069RR4")
BAUD = 115200
EXPECTED_VALUES = 9

# Auto-delete readings older than this many days. 0 = keep everything forever.
RETENTION_DAYS = float(os.environ.get("RETENTION_DAYS", "30"))
PRUNE_INTERVAL = 3600  # only run the prune check at most once an hour
_last_prune = 0.0


def utc_now():
    """Naive UTC datetime for the moment we received the reading."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_line(raw):
    parts = raw.split(",")
    if len(parts) != EXPECTED_VALUES:
        return None
    try:
        return [float(p) for p in parts]
    except ValueError:
        return None


def run_serial(port):
    import serial  # imported here so --simulate works without pyserial installed

    while True:
        try:
            print(f"Opening serial port {port} @ {BAUD} ...", flush=True)
            ser = serial.Serial(port, BAUD, timeout=2)
        except serial.SerialException as exc:
            print(f"  could not open port: {exc}. Retrying in 3s ...", flush=True)
            time.sleep(3)
            continue

        print("Connected. Logging readings (Ctrl+C to stop).", flush=True)
        try:
            with db.connect() as conn:
                while True:
                    raw = ser.readline().decode("utf-8", errors="ignore").strip()
                    if not raw:
                        continue
                    values = parse_line(raw)
                    if values is None:
                        continue  # skip partial startup / garbled lines
                    store(conn, values)
        except serial.SerialException as exc:
            print(f"  serial error: {exc}. Reconnecting ...", flush=True)
            time.sleep(3)
        finally:
            try:
                ser.close()
            except Exception:
                pass


def run_simulation():
    print(
        "Simulation mode: writing fake readings every 0.5s (Ctrl+C to stop).",
        flush=True,
    )
    t = 0.0
    with db.connect() as conn:
        while True:
            values = [
                25.0
                + 2.0 * math.sin(t / 10)
                + random.uniform(-0.2, 0.2),  # temperature aht20
                50.0
                + 5.0 * math.sin(t / 15)
                + random.uniform(-0.5, 0.5),  # humidity aht20
                random.uniform(-5, 5),  # gx
                random.uniform(-5, 5),  # gy
                random.uniform(-5, 5),  # gz
                math.sin(t / 5) + random.uniform(-0.05, 0.05),  # ax
                math.cos(t / 5) + random.uniform(-0.05, 0.05),  # ay
                1.0 + random.uniform(-0.05, 0.05),  # az
                36.5 + random.uniform(-0.3, 0.3),  # mpu_temp
            ]
            store(conn, values)
            t += 1
            time.sleep(0.5)


def store(conn, values):
    db.insert_reading(conn, utc_now(), values)
    conn.commit()
    maybe_prune(conn)


def maybe_prune(conn):
    global _last_prune
    if RETENTION_DAYS <= 0:
        return
    now = time.monotonic()
    if now - _last_prune < PRUNE_INTERVAL:
        return
    _last_prune = now
    cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).replace(
        tzinfo=None
    )
    deleted = db.prune_older_than(conn, cutoff)
    if deleted:
        print(
            f"Retention: pruned {deleted} rows older than {RETENTION_DAYS} days.",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description="Log Arduino sensor data to SQLite.")
    parser.add_argument("--port", default=DEFAULT_PORT, help="serial port path")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="generate fake data instead of reading the serial port",
    )
    args = parser.parse_args()

    db.init_db()
    print(f"Database: {db.DB_DESC}", flush=True)

    try:
        if args.simulate:
            run_simulation()
        else:
            run_serial(args.port)
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
        sys.exit(0)


if __name__ == "__main__":
    main()
