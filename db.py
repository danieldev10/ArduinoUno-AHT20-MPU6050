"""Shared MySQL helpers for the Arduino sensor dashboard.

One small module so the collector and the web server agree on how to reach the
database, what the schema looks like, and how a row maps to JSON.

The CSV order coming off the Arduino is:
    temperature, humidity, gX, gY, gZ, aX, aY, aZ, mpuTemp

Timestamps are stored as DATETIME(6) in UTC (naive). We keep all times in UTC
end to end; only the browser converts to local time for display.
"""

import os
from datetime import datetime, timezone

import pymysql
import pymysql.cursors

# Connection settings. Override any of these with environment variables.
DB_CONFIG = dict(
    host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
    port=int(os.environ.get("MYSQL_PORT", "3306")),
    user=os.environ.get("MYSQL_USER", "root"),
    password=os.environ.get("MYSQL_PASSWORD", ""),
    database=os.environ.get("MYSQL_DB", "dssgroundstation"),
)

# Human-readable description for log messages (no password shown).
DB_DESC = f"mysql://{DB_CONFIG['user']}@{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}"

# Column names in the exact CSV order the Arduino sends them.
VALUE_COLUMNS = [
    "temperature",
    "humidity",
    "gx",
    "gy",
    "gz",
    "ax",
    "ay",
    "az",
    "mpu_temp",
]


class _Conn:
    def __init__(self, raw):
        self._raw = raw
        self._cur = None

    def execute(self, sql, params=()):
        # Escape literal % first, then turn ? into %s for PyMySQL.
        sql = sql.replace("%", "%%").replace("?", "%s")
        if self._cur is not None:
            self._cur.close()
        self._cur = self._raw.cursor()
        self._cur.execute(sql, params)
        return self._cur

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        if self._cur is not None:
            self._cur.close()
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self._raw.commit()
            else:
                self._raw.rollback()
        finally:
            self.close()


def connect():
    raw = pymysql.connect(
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        charset="utf8mb4",
        **DB_CONFIG,
    )
    return _Conn(raw)


def init_db():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS readings (
                id          BIGINT       NOT NULL AUTO_INCREMENT,
                ts          DATETIME(6)  NOT NULL,
                temperature DOUBLE,
                humidity    DOUBLE,
                gx          DOUBLE,
                gy          DOUBLE,
                gz          DOUBLE,
                ax          DOUBLE,
                ay          DOUBLE,
                az          DOUBLE,
                mpu_temp    DOUBLE,
                PRIMARY KEY (id),
                INDEX idx_readings_ts (ts)
            ) ENGINE=InnoDB
            """)
        conn.commit()


def insert_reading(conn, ts, values):
    cols = ", ".join(VALUE_COLUMNS)
    placeholders = ", ".join(["?"] * len(VALUE_COLUMNS))
    cur = conn.execute(
        f"INSERT INTO readings (ts, {cols}) VALUES (?, {placeholders})",
        [ts, *values],
    )
    return cur.lastrowid


def prune_older_than(conn, cutoff):
    cur = conn.execute("DELETE FROM readings WHERE ts < ?", (cutoff,))
    conn.commit()
    return cur.rowcount


def parse_iso(value):
    if value is None:
        return None
    text = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def row_to_dict(row):
    out = {}
    for key, value in row.items():
        if isinstance(value, datetime):
            out[key] = value.replace(tzinfo=timezone.utc).isoformat()
        else:
            out[key] = value
    return out
