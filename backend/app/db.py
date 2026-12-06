from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app.config import DB_PATH

PROJECT_NAME = "址租脉"

# 悬挂闸口两档：窗内可补 / 超时作废
GATE_ALLOW_SUPPLEMENT = "窗内可补"
GATE_TIMEOUT_VOID = "超时作废"
GATE_MODES = (GATE_ALLOW_SUPPLEMENT, GATE_TIMEOUT_VOID)
DEFAULT_HANG_WINDOW_SEC = 30


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def init_schema() -> None:
    with db() as conn:
        conn.executescript(
            '''
            CREATE TABLE IF NOT EXISTS pools(
              id INTEGER PRIMARY KEY,
              name TEXT NOT NULL,
              network TEXT NOT NULL,
              start_host INTEGER NOT NULL,
              end_host INTEGER NOT NULL,
              gateway TEXT NOT NULL,
              note TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS clients(
              id INTEGER PRIMARY KEY,
              mac TEXT NOT NULL UNIQUE,
              hostname TEXT NOT NULL,
              preferred_pool_id INTEGER REFERENCES pools(id),
              note TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS offers(
              id INTEGER PRIMARY KEY,
              client_id INTEGER NOT NULL REFERENCES clients(id),
              pool_id INTEGER NOT NULL REFERENCES pools(id),
              ip TEXT NOT NULL,
              xid TEXT NOT NULL,
              state TEXT NOT NULL,
              at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS leases(
              id INTEGER PRIMARY KEY,
              client_id INTEGER NOT NULL REFERENCES clients(id),
              pool_id INTEGER NOT NULL REFERENCES pools(id),
              offer_id INTEGER REFERENCES offers(id),
              ip TEXT NOT NULL,
              state TEXT NOT NULL,
              bound_at TEXT NOT NULL,
              t1_at TEXT NOT NULL,
              t2_at TEXT NOT NULL,
              expire_at TEXT NOT NULL,
              xid TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS renewals(
              id INTEGER PRIMARY KEY,
              lease_id INTEGER NOT NULL REFERENCES leases(id),
              kind TEXT NOT NULL,
              result TEXT NOT NULL,
              detail TEXT NOT NULL,
              at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS naks(
              id INTEGER PRIMARY KEY,
              client_id INTEGER NOT NULL REFERENCES clients(id),
              reason TEXT NOT NULL,
              at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS half_nego(
              id INTEGER PRIMARY KEY,
              client_id INTEGER NOT NULL REFERENCES clients(id),
              offer_id INTEGER REFERENCES offers(id),
              stage TEXT NOT NULL,
              state TEXT NOT NULL,
              at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS policy(
              id INTEGER PRIMARY KEY CHECK(id=1),
              lease_sec INTEGER NOT NULL,
              t1_ratio REAL NOT NULL,
              t2_ratio REAL NOT NULL,
              early_renew TEXT NOT NULL,
              sticky_ip TEXT NOT NULL,
              conflict_probe TEXT NOT NULL,
              stop_grant TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS occupancy(
              id INTEGER PRIMARY KEY,
              ip TEXT NOT NULL UNIQUE,
              lease_id INTEGER,
              client_mac TEXT,
              state TEXT NOT NULL,
              at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY,
              kind TEXT NOT NULL,
              detail TEXT NOT NULL,
              at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS hang_gate(
              id INTEGER PRIMARY KEY CHECK(id=1),
              mode TEXT NOT NULL,
              window_sec INTEGER NOT NULL,
              updated_at TEXT NOT NULL
            );
            '''
        )

        # 旧库升级：给 offers 补悬挂闸口快照列（同一次晾 Offer 只认开单时那档）
        offer_cols = _table_columns(conn, "offers")
        migrations = [
            ("hang_mode", f"TEXT NOT NULL DEFAULT '{GATE_ALLOW_SUPPLEMENT}'"),
            ("hang_window_sec", f"INTEGER NOT NULL DEFAULT {DEFAULT_HANG_WINDOW_SEC}"),
            ("hang_deadline", "TEXT"),
            ("void_reason", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col, ddl in migrations:
            if col not in offer_cols:
                conn.execute(f"ALTER TABLE offers ADD COLUMN {col} {ddl}")

        # 旧库升级：授址绑定回链 OfferID，六处同窗对账可按 OfferID 核绑定
        lease_cols = _table_columns(conn, "leases")
        if "offer_id" not in lease_cols:
            conn.execute("ALTER TABLE leases ADD COLUMN offer_id INTEGER REFERENCES offers(id)")

        # 旧 Offer 回填悬挂截止时间（按开单时间 + 快照窗秒）
        for r in conn.execute(
            "SELECT id, at, hang_window_sec, hang_deadline FROM offers WHERE hang_deadline IS NULL"
        ).fetchall():
            from app.services.common import add_seconds

            conn.execute(
                "UPDATE offers SET hang_deadline=? WHERE id=?",
                (add_seconds(r["at"], int(r["hang_window_sec"] or DEFAULT_HANG_WINDOW_SEC)), r["id"]),
            )

        # 闸口单行：冷加载即可读；默认窗内可补、窗长 30 秒（窗多久留给实现，可在索址单拨）
        conn.execute(
            "INSERT OR IGNORE INTO hang_gate(id, mode, window_sec, updated_at) VALUES (1, ?, ?, ?)",
            (GATE_ALLOW_SUPPLEMENT, DEFAULT_HANG_WINDOW_SEC, now_text()),
        )
