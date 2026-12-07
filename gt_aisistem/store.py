"""SQLite persistence for input observations and auditable paper-trading actions."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path
from threading import RLock


class Store:
    def __init__(self, path: str = "gt_aisistem.sqlite3"):
        self.path = path
        self.lock = RLock()
        Path(path).parent.mkdir(parents=True, exist_ok=True) if path != ":memory:" else None
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS snapshots(instrument TEXT PRIMARY KEY, payload TEXT NOT NULL, received_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS positions(id INTEGER PRIMARY KEY AUTOINCREMENT, instrument TEXT NOT NULL,
                  side TEXT NOT NULL, quantity REAL NOT NULL, entry REAL NOT NULL, stop REAL NOT NULL, target REAL NOT NULL,
                  opened_at TEXT NOT NULL, status TEXT NOT NULL, closed_at TEXT, exit_price REAL, pnl REAL);
                CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, instrument TEXT NOT NULL,
                  created_at TEXT NOT NULL, signal TEXT NOT NULL, score REAL NOT NULL, reason TEXT NOT NULL, action TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
                  kind TEXT NOT NULL, message TEXT NOT NULL);
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def save_snapshot(self, snapshot):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO snapshots VALUES(?,?,datetime('now')) ON CONFLICT(instrument) DO UPDATE SET payload=excluded.payload, received_at=datetime('now')",
                       (snapshot.instrument, json.dumps(snapshot.as_dict())))

    def get_snapshot(self, instrument):
        with self.connect() as db:
            row = db.execute("SELECT payload FROM snapshots WHERE instrument=?", (instrument.upper(),)).fetchone()
        return json.loads(row["payload"]) if row else None

    def rows(self, table, where="1=1", params=()):
        allowed = {"positions", "decisions", "events", "snapshots"}
        if table not in allowed:
            raise ValueError("invalid table")
        with self.connect() as db:
            return [dict(r) for r in db.execute(f"SELECT * FROM {table} WHERE {where} ORDER BY id DESC", params)]

    def event(self, kind, message, now):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO events(created_at,kind,message) VALUES(?,?,?)", (now.isoformat(), kind, message))

    def decision(self, instrument, now, signal, score, reason, action):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO decisions(instrument,created_at,signal,score,reason,action) VALUES(?,?,?,?,?,?)",
                       (instrument, now.isoformat(), signal, score, reason, action))

    def open_positions(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM positions WHERE status='open' ORDER BY id")]

    def open_position(self, instrument, side, quantity, entry, stop, target, now):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO positions(instrument,side,quantity,entry,stop,target,opened_at,status) VALUES(?,?,?,?,?,?,?,'open')",
                       (instrument, side, quantity, entry, stop, target, now.isoformat()))

    def close_position(self, position_id, price, pnl, now):
        with self.lock, self.connect() as db:
            db.execute("UPDATE positions SET status='closed',closed_at=?,exit_price=?,pnl=? WHERE id=? AND status='open'",
                       (now.isoformat(), price, pnl, position_id))

    def daily_pnl(self, day):
        with self.connect() as db:
            row = db.execute("SELECT COALESCE(SUM(pnl),0) AS value FROM positions WHERE status='closed' AND substr(closed_at,1,10)=?", (day,)).fetchone()
            return float(row["value"])
