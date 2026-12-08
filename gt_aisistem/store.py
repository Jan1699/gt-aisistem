"""SQLite persistence with a shared connection for true in-memory databases."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path
from threading import RLock


class Store:
    def __init__(self, path: str = "gt_aisistem.sqlite3"):
        self.path = path
        self.lock = RLock()
        self._memory = path == ":memory:"
        if not self._memory:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._memory_db = sqlite3.connect(":memory:", timeout=10, check_same_thread=False) if self._memory else None
        with self.lock, self.connect() as db:
            db.executescript("""
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS snapshots(instrument TEXT PRIMARY KEY, payload TEXT NOT NULL, received_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS positions(id INTEGER PRIMARY KEY AUTOINCREMENT, instrument TEXT NOT NULL,
                  side TEXT NOT NULL CHECK(side IN ('long','short')), quantity REAL NOT NULL CHECK(quantity>0),
                  entry REAL NOT NULL, stop REAL NOT NULL, target REAL NOT NULL, opened_at TEXT NOT NULL,
                  status TEXT NOT NULL CHECK(status IN ('open','closed')), closed_at TEXT, exit_price REAL, pnl REAL);
                CREATE UNIQUE INDEX IF NOT EXISTS one_open_position_per_instrument
                  ON positions(instrument) WHERE status='open';
                CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, instrument TEXT NOT NULL,
                  created_at TEXT NOT NULL, signal TEXT NOT NULL, score REAL NOT NULL, reason TEXT NOT NULL, action TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,
                  created_at TEXT NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS evaluation_state(instrument TEXT PRIMARY KEY, observed_at TEXT NOT NULL,
                  opposite_count INTEGER NOT NULL DEFAULT 0);
            """)

    def connect(self):
        if self._memory:
            self._memory_db.row_factory = sqlite3.Row
            return self._memory_db
            
        db = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _read(self, sql, params=()):
        with self.lock:
            row = self.connect().execute(sql, params).fetchall()
            return row

    def save_snapshot(self, snapshot):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO snapshots VALUES(?,?,datetime('now')) ON CONFLICT(instrument) DO UPDATE SET payload=excluded.payload, received_at=datetime('now')",
                       (snapshot.instrument, json.dumps(snapshot.as_dict())))

    def get_snapshot(self, instrument):
        rows = self._read("SELECT payload FROM snapshots WHERE instrument=?", (instrument.upper(),))
        return json.loads(rows[0]["payload"]) if rows else None

    def instruments(self):
        return [r["instrument"] for r in self._read("SELECT instrument FROM snapshots ORDER BY instrument")]

    def rows(self, table, where="1=1", params=()):
        if table not in {"positions", "decisions", "events", "snapshots"}:
            raise ValueError("invalid table")
        # where is only used internally; callers must not pass untrusted SQL.
        with self.lock:
            return [dict(r) for r in self.connect().execute(f"SELECT * FROM {table} WHERE {where} ORDER BY id DESC", params)]

    def event(self, kind, message, now):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO events(created_at,kind,message) VALUES(?,?,?)", (now.isoformat(), kind, message))

    def decision(self, instrument, now, signal, score, reason, action):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO decisions(instrument,created_at,signal,score,reason,action) VALUES(?,?,?,?,?,?)",
                       (instrument, now.isoformat(), signal, score, reason, action))

    def open_positions(self):
        with self.lock:
            return [dict(r) for r in self.connect().execute("SELECT * FROM positions WHERE status='open' ORDER BY id")]

    def open_position(self, instrument, side, quantity, entry, stop, target, now):
        """Atomic duplicate guard. Risk validation is done in the same robot lock before this insert."""
        with self.lock, self.connect() as db:
            try:
                db.execute("INSERT INTO positions(instrument,side,quantity,entry,stop,target,opened_at,status) VALUES(?,?,?,?,?,?,?,'open')",
                           (instrument, side, quantity, entry, stop, target, now.isoformat()))
                return True
            except sqlite3.IntegrityError:
                return False

    def close_position(self, position_id, price, pnl, now):
        with self.lock, self.connect() as db:
            cursor = db.execute("UPDATE positions SET status='closed',closed_at=?,exit_price=?,pnl=? WHERE id=? AND status='open'",
                                (now.isoformat(), price, pnl, position_id))
            return cursor.rowcount == 1

    def realized_pnl(self):
        rows = self._read("SELECT COALESCE(SUM(pnl),0) AS value FROM positions WHERE status='closed'")
        return float(rows[0]["value"])

    def daily_pnl(self, day):
        rows = self._read("SELECT COALESCE(SUM(pnl),0) AS value FROM positions WHERE status='closed' AND substr(closed_at,1,10)=?", (day,))
        return float(rows[0]["value"])

    def evaluation_state(self, instrument):
        rows = self._read("SELECT observed_at,opposite_count FROM evaluation_state WHERE instrument=?", (instrument,))
        return dict(rows[0]) if rows else None

    def set_evaluation_state(self, instrument, observed_at, opposite_count):
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO evaluation_state VALUES(?,?,?) ON CONFLICT(instrument) DO UPDATE SET observed_at=excluded.observed_at, opposite_count=excluded.opposite_count",
                       (instrument, observed_at, opposite_count))
