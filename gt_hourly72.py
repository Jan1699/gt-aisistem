import re,html,json,csv,math,urllib.request,datetime as dt,xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor
urls71={k:'https://fred.stlouisfed.org/graph/fredgraph.csv?id='+k for k in ('SP500','DCOILWTICO','CBBTCUSD')}
urls71.update(AAPL='https://query1.finance.yahoo.com/v8/finance/chart/AAPL?interval=1d&range=3mo',fed='https://www.federalreserve.gov/feeds/press_all.xml',flows='https://farside.co.uk/btc/')
def fetch71(k):
    try:
        req=urllib.request.Request(urls71[k],headers={'User-Agent':'Mozilla/5.0 (compatible; GTResearch/7.1)'})
        with urllib.request.urlopen(req,timeout=12) as f:return f.read().decode('utf-8-sig')
    except Exception as e:
        if 'fred.stlouisfed.org' in urls71[k]:
            import time
            time.sleep(2)
            try:
                with urllib.request.urlopen(urls71[k],timeout=25) as f:return f.read().decode('utf-8-sig')
            except Exception:pass
        print(k,'výpadek',str(e))
        return ''
def flow71(s):
    out={}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>',s,re.S|re.I):
        cells=[html.unescape(re.sub('<[^>]+>','',x)).strip() for x in re.findall(r'<td\b[^>]*>(.*?)</td>',row,re.S|re.I)]
        if len(cells)<4 or not re.fullmatch(r'\d{1,2} [A-Za-z]{3} \d{4}',cells[0]):continue
        if any(not re.fullmatch(r'[-(]?[\d,]+(?:\.\d+)?\)?',x) for x in cells[1:]):continue
        nums=[float(x.replace(',','').replace('(','-').replace(')','')) for x in cells[1:]]
        if abs(sum(nums[:-1])-nums[-1])<.8:out[dt.datetime.strptime(cells[0],'%d %b %Y').date()]=nums[-1]
    return out
def panel71(raw,today):
    series={}
    for k,s in raw.items():
        try:
            if k=='fed':
                items=sorted([(parsedate_to_datetime(x.findtext('pubDate')),x.findtext('title'),x.findtext('link')) for x in ET.fromstring(s).findall('./channel/item')],reverse=True)
                if not items:raise ValueError('prázdný kanál')
                for t,title,url in items[:3]:print(t.isoformat(),title,url)
                continue
            if k=='flows':
                flows={d:v for d,v in flow71(s).items() if d<today}
                last=max(flows)
                print('BTC ETF · poslední kompletní řádek · mil. USD',last,flows[last], 'starší data' if (today-last).days>5 else '')
                continue
            if k=='AAPL':
                obj=json.loads(s)['chart']['result'][0]
                if obj['meta']['symbol']!=k:raise ValueError(k)
                pairs=zip([dt.datetime.fromtimestamp(t,dt.timezone.utc).date() for t in obj['timestamp']],obj['indicators']['quote'][0]['close'])
            else:
                pairs=((dt.date.fromisoformat(r['observation_date']),r[k]) for r in csv.DictReader(s.splitlines()))
            vals={d:float(v) for d,v in pairs if d<today and v not in (None,'','.')}
            if len(vals)<6 or any(not math.isfinite(v) for v in vals.values()):raise ValueError('neplatná řada')
            print(k,'poslední datum',max(vals))
            series[k]=vals
        except Exception as e:print(k,'nedostupné',str(e))
    if len(series)!=4:return print('Porovnání vynecháno, chybí trh.')
    common=sorted(set.intersection(*(set(v) for v in series.values())))
    if len(common)<6 or (today-common[-1]).days>5:return print('Chybí aktuální společné období.')
    a,b=common[-6],common[-1]
    print('Změna cen',a,'→',b)
    result={k:round((v[b]/v[a]-1)*100,2) for k,v in series.items() if v[a]>0}
    for k in sorted(result,key=result.get,reverse=True):print(k,result[k],'%')
    return result
def refresh71():
    with ThreadPoolExecutor(6) as pool:raw=dict(zip(urls71,pool.map(fetch71,urls71)))
    return panel71(raw,dt.datetime.now(dt.timezone.utc).date())
import json,time,urllib.request
import numpy as np
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
markets=('BTC','ETH','SOL','XRP')
def fetch7(s,interval='5m'):
    url=f'https://data-api.binance.vision/api/v3/klines?symbol={s}USDT&interval={interval}&limit=1000'
    with urllib.request.urlopen(url,timeout=12) as f:return json.load(f)
def validate7(raw,now,ms=300000):
    data={}
    for s in markets:
        rows=[r for r in raw[s] if r[6]<now]
        a=np.array([r[:6] for r in rows],float)
        if len(a)<300 or not np.isfinite(a).all() or np.any(a[:,1:5]<=0) or np.any(a[:,5]<0):raise ValueError(s+' neplatné hodnoty')
        t,o,h,l,c,v=a.T
        if np.any(h<np.maximum(o,c)) or np.any(l>np.minimum(o,c)) or np.any(np.diff(t)!=ms) or any(r[0]%ms or r[6]!=r[0]+ms-1 for r in rows):raise ValueError(s+' mezera nebo neplatná svíčka')
        if not 0<=now-t[-1]-ms<ms+15000:raise ValueError(s+' stará data')
        data[s]=a
    if any(not np.array_equal(a[:,0],data['BTC'][:,0]) for a in data.values()):raise ValueError('Nesouhlasí časy trhů')
    return data
def live7(interval='5m'):
    with ThreadPoolExecutor(4) as pool:
        raw=dict(zip(markets,pool.map(lambda s:fetch7(s,interval),markets)))
    return validate7(raw,int(time.time()*1000),{'1m':60000,'5m':300000}[interval])
import math
"""Validated domain models for externally sourced market data."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


def parse_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class Factor:
    name: str
    value: float
    impact: float
    observed_at: datetime
    source: str
    direct: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Factor":
        value = float(data["value"])
        impact = float(data["impact"])
        if not (-1 <= impact <= 1):
            raise ValueError("factor impact must be between -1 and 1")
        source = str(data["source"]).strip()
        if not source:
            raise ValueError("factor source is required")
        return cls(str(data["name"]), value, impact, parse_time(str(data["observed_at"])), source,
                   bool(data.get("direct", True)))


@dataclass(frozen=True)
class Snapshot:
    instrument: str
    asset_class: str
    price: float
    currency: str
    observed_at: datetime
    source: str
    bars: tuple[float, ...] = ()
    factors: tuple[Factor, ...] = ()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Snapshot":
        instrument = str(data["instrument"]).strip().upper()
        asset_class = str(data["asset_class"]).strip().lower()
        allowed = {"equity", "commodity", "crypto", "fx", "bond"}
        if not instrument or asset_class not in allowed:
            raise ValueError("instrument is required and asset_class must be equity, commodity, crypto, fx, or bond")
        price = float(data["price"])
        if not math.isfinite(price) or price <= 0:
            raise ValueError("price must be positive")
        source = str(data["source"]).strip()
        if not source:
            raise ValueError("source is required")
        bars = tuple(float(x) for x in data.get("bars", []))
        if any(not math.isfinite(x) or x <= 0 for x in bars):
            raise ValueError("bar prices must be positive")
        factors = tuple(Factor.from_dict(x) for x in data.get("factors", []))
        return cls(instrument, asset_class, price, str(data.get("currency", "USD")),
                   parse_time(str(data["observed_at"])), source, bars, factors)

    def as_dict(self) -> dict[str, Any]:
        return {"instrument": self.instrument, "asset_class": self.asset_class, "price": self.price,
                "currency": self.currency, "observed_at": self.observed_at.isoformat(), "source": self.source,
                "bars": list(self.bars), "factors": [{"name": f.name, "value": f.value, "impact": f.impact,
                "observed_at": f.observed_at.isoformat(), "source": f.source, "direct": f.direct} for f in self.factors]}

"""Transparent deterministic analysis; never fabricates market observations."""

from datetime import datetime, timezone


def analyze(snapshot: Snapshot, *, now: datetime | None = None, max_age_seconds: int = 900) -> dict:
    now = now or datetime.now(timezone.utc)
    age = (now - snapshot.observed_at).total_seconds()
    stale = age < 0 or age > max_age_seconds
    valid_factors = [f for f in snapshot.factors if 0 <= (now - f.observed_at).total_seconds() <= max_age_seconds * 24]
    fundamental = (sum(f.impact for f in valid_factors) / len(valid_factors)) if valid_factors else 0.0
    # Simple momentum from explicitly supplied, chronologically ordered closes.
    prices = list(snapshot.bars)
    if not prices or prices[-1] != snapshot.price:
        prices.append(snapshot.price)
    technical = 0.0
    if len(prices) >= 2:
        technical = max(-1.0, min(1.0, (prices[-1] / prices[0] - 1) * 10))
    components = {"fundamental": round(fundamental, 4), "technical_momentum": round(technical, 4)}
    # Equal contribution: normalized score is a transparent conviction index, not a profit probability.
    score = round(max(0, min(100, 50 + 25 * (fundamental + technical))), 1)
    signal = "WAIT" if stale or (not valid_factors and len(prices) < 2) else ("BUY" if score >= 60 else "SELL" if score <= 40 else "WAIT")
    reasons = [f"Fundamentální komponenta: {fundamental:+.2f} z {len(valid_factors)} platných faktorů.",
               f"Technické momentum: {technical:+.2f} z dodaných závěrečných cen."]
    if stale:
        reasons.append("Cena je zastaralá nebo má čas v budoucnosti; obchodování blokováno.")
    if not valid_factors:
        reasons.append("Fundamentální faktory nejsou k dispozici; žádná data nebyla doplněna odhadem.")
    return {"instrument": snapshot.instrument, "score": score, "signal": signal, "stale": stale,
            "age_seconds": round(age, 1), "components": components, "reasons": reasons,
            "factor_provenance": [{"name": f.name, "value": f.value, "source": f.source,
                                   "direct": f.direct, "impact": f.impact} for f in valid_factors]}


def capital_flows(rows: list[dict]) -> dict:
    """Aggregate submitted flows by asset class, preserving measured vs estimated totals."""
    totals: dict[str, dict[str, float | int]] = {}
    for row in rows:
        asset = str(row["asset_class"]).lower()
        amount = float(row["amount"])
        if not row.get("source"):
            raise ValueError("capital flow source is required")
        bucket = totals.setdefault(asset, {"direct_amount": 0.0, "estimated_amount": 0.0,
                                           "direct_records": 0, "estimated_records": 0})
        key = "direct" if bool(row.get("direct", False)) else "estimated"
        bucket[f"{key}_amount"] += amount
        bucket[f"{key}_records"] += 1
    return {"asset_classes": totals, "note": "Toky jsou pouze dodaná pozorování; odhady nejsou vydávány za přímé toky."}

"""Position sizing and hard demo-account risk limits."""

RISK_PER_TRADE = 0.005 * 0.25
DAILY_LOSS_LIMIT = 0.02
MAX_OPEN_POSITIONS = 6
REWARD_RISK = 2.0


def position_size(equity: float, entry: float, stop: float) -> float:
    if equity <= 0 or entry <= 0 or stop <= 0 or entry == stop:
        return 0.0
    return equity * RISK_PER_TRADE / abs(entry - stop)


def risk_check(*, equity: float, daily_realized_pnl: float, open_count: int) -> tuple[bool, str]:
    if equity <= 0:
        return False, "Neplatná hodnota demo kapitálu."
    if daily_realized_pnl <= -equity * DAILY_LOSS_LIMIT:
        return False, "Byl dosažen denní limit ztráty 2 %."
    if open_count >= MAX_OPEN_POSITIONS:
        return False, "Dosažen limit šesti otevřených pozic."
    return True, "Rizikové limity splněny."

"""SQLite persistence with a shared connection for true in-memory databases."""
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
        if self._memory_db is not None:
            self._memory_db.row_factory = sqlite3.Row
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

"""Conservative demo robot. It never submits orders to a broker."""
from datetime import datetime, timezone
from threading import RLock, Event, Thread


class PaperRobot:
    def __init__(self, store, *, initial_equity: float = 1_000.0, max_age_seconds: int = 900):
        if initial_equity <= 0:
            raise ValueError("initial demo equity must be positive")
        self.store = store
        self.initial_equity = initial_equity
        self.max_age_seconds = max_age_seconds
        self.enabled = False
        self.emergency_stopped = False
        self._lock = RLock()
        self._stop_event = Event()
        self._worker = None

    def _portfolio(self, now):
        positions = self.store.open_positions()
        realized = self.store.realized_pnl()
        unrealized = 0.0
        open_risk = 0.0
        committed = 0.0
        marked = []
        for p in positions:
            raw = self.store.get_snapshot(p["instrument"])
            market_price = Snapshot.from_dict(raw).price if raw else p["entry"]
            signed = 1 if p["side"] == "long" else -1
            u_pnl = (market_price - p["entry"]) * p["quantity"] * signed
            risk = max(0.0, abs(p["entry"] - p["stop"]) * p["quantity"])
            notional = p["entry"] * p["quantity"]
            unrealized += u_pnl
            open_risk += risk
            committed += notional
            marked.append({"id": p["id"], "instrument": p["instrument"], "unrealized_pnl": u_pnl,
                           "risk_at_stop": risk, "committed_capital": notional, "mark_price": market_price})
        equity = self.initial_equity + realized + unrealized
        # Open P/L is included conservatively in the current day's loss guard.
        daily = self.store.daily_pnl(now.date().isoformat()) + sum(x["unrealized_pnl"] for x in marked)
        return {"initial_equity": self.initial_equity, "realized_pnl_all_time": realized,
                "unrealized_pnl": unrealized, "equity": equity, "available_capital": max(0.0, equity - committed),
                "committed_capital": committed, "open_risk_at_stop": open_risk, "daily_pnl_including_open": daily,
                "marked_positions": marked}

    def status(self):
        portfolio = self._portfolio(datetime.now(timezone.utc))
        return {"enabled": self.enabled, "emergency_stopped": self.emergency_stopped, "mode": "paper",
                "live_trading_enabled": False, "open_positions": len(self.store.open_positions()), **portfolio}

    def start(self):
        with self._lock:
            self.emergency_stopped = False
            self.enabled = True
            self._stop_event.clear()
        return self.status()

    def stop(self, emergency=False):
        with self._lock:
            self.enabled = False
            self.emergency_stopped = bool(emergency)
            self._stop_event.set()
        return self.status()

    def start_worker(self, interval_seconds=5):
        """Continuously evaluates newly submitted snapshots while enabled; no market feed is invented."""
        if interval_seconds < 1:
            raise ValueError("interval_seconds must be >= 1")
        with self._lock:
            if self._worker and self._worker.is_alive():
                return
            self._stop_event.clear()
            def run():
                while not self._stop_event.wait(interval_seconds):
                    if not self.enabled or self.emergency_stopped:
                        continue
                    for instrument in self.store.instruments():
                        try:
                            self.tick(instrument)
                        except (KeyError, ValueError):
                            continue
            self._worker = Thread(target=run, name="gt-paper-evaluator", daemon=True)
            self._worker.start()

    def tick(self, instrument: str, *, now: datetime | None = None):
        now = now or datetime.now(timezone.utc)
        with self._lock:
            raw = self.store.get_snapshot(instrument)
            if not raw:
                raise KeyError(f"No submitted market data for {instrument.upper()}")
            snapshot = Snapshot.from_dict(raw)
            result = analyze(snapshot, now=now, max_age_seconds=self.max_age_seconds)
            positions = self.store.open_positions()
            portfolio = self._portfolio(now)
            action, reason = "none", "; ".join(result["reasons"])
            if not self.enabled or self.emergency_stopped:
                action, reason = "blocked", "Robot není spuštěn nebo je nouzově zastaven."
            elif result["stale"]:
                action, reason = "blocked", "Data jsou zastaralá; robot neobchoduje."
            else:
                matching = next((p for p in positions if p["instrument"] == snapshot.instrument), None)
                state = self.store.evaluation_state(snapshot.instrument)
                observed = snapshot.observed_at.isoformat()
                if state and observed <= state["observed_at"]:
                    action, reason = "duplicate_ignored", "Tato tržní pozorování již byla vyhodnocena."
                elif matching:
                    side = matching["side"]
                    hit = (side == "long" and snapshot.price <= matching["stop"]) or (side == "short" and snapshot.price >= matching["stop"])
                    target = (side == "long" and snapshot.price >= matching["target"]) or (side == "short" and snapshot.price <= matching["target"])
                    opposing = (side == "long" and result["signal"] == "SELL") or (side == "short" and result["signal"] == "BUY")
                    momentum = result["components"]["technical_momentum"]
                    momentum_confirms = (side == "long" and momentum < 0) or (side == "short" and momentum > 0)
                    opposite_count = (state["opposite_count"] if state else 0) + 1 if opposing and momentum_confirms else 0
                    self.store.set_evaluation_state(snapshot.instrument, observed, opposite_count)
                    expired = (now - parse_time(matching["opened_at"])).total_seconds() >= 43200
                    if hit or target or expired or opposite_count >= 2:
                        pnl = (snapshot.price - matching["entry"]) * matching["quantity"] * (1 if side == "long" else -1)
                        closed = self.store.close_position(matching["id"], snapshot.price, pnl, now)
                        if closed:
                            action = "closed"
                            reason = "Stop Loss" if hit else "Take Profit" if target else "12 hodin" if expired else "Potvrzený obrat: dva nové protisměrné signály s potvrzením momentem."
                            self.store.event("position_closed", f"{snapshot.instrument}: {reason}; P/L={pnl:.2f}", now)
                elif result["signal"] == "BUY":
                    self.store.set_evaluation_state(snapshot.instrument, observed, 0)
                    ok, risk_reason = risk_check(equity=portfolio["equity"], daily_realized_pnl=portfolio["daily_pnl_including_open"], open_count=len(positions))
                    proposed_side = "long" if result["signal"] == "BUY" else "short"
                    distance = snapshot.price * 0.01
                    stop = snapshot.price - distance if proposed_side == "long" else snapshot.price + distance
                    target = snapshot.price + distance * REWARD_RISK if proposed_side == "long" else snapshot.price - distance * REWARD_RISK
                    quantity = position_size(portfolio["equity"], snapshot.price, stop)
                    proposed_risk = abs(snapshot.price - stop) * quantity
                    proposed_notional = snapshot.price * quantity
                    max_open_risk = portfolio["equity"] * RISK_PER_TRADE * MAX_OPEN_POSITIONS
                    if not ok:
                        action, reason = "blocked", risk_reason
                    elif portfolio["available_capital"] < proposed_notional:
                        action, reason = "blocked", "Nedostatek volného demo kapitálu pro pozici."
                    elif portfolio["open_risk_at_stop"] + proposed_risk > max_open_risk:
                        action, reason = "blocked", "Překročen souhrnný limit rizika otevřených pozic."
                    elif quantity > 0 and self.store.open_position(snapshot.instrument, proposed_side, quantity, snapshot.price, stop, target, now):
                        action, reason = "opened", f"Demo pozice {proposed_side}; score {result['score']}/100; SL/TP dle 1:2 R:R."
                        self.store.event("position_opened", f"{snapshot.instrument}: {reason}", now)
                    else:
                        action, reason = "blocked", "Duplicitní otevřená pozice byla odmítnuta."
                else:
                    self.store.set_evaluation_state(snapshot.instrument, observed, 0)
            self.store.decision(snapshot.instrument, now, result["signal"], result["score"], reason, action)
            return {**result, "action": action, "action_reason": reason,
                    "portfolio": self._portfolio(now), "risk": {"per_trade": RISK_PER_TRADE,
                    "daily_loss_limit": DAILY_LOSS_LIMIT, "max_open_positions": MAX_OPEN_POSITIONS,
                    "reward_risk": REWARD_RISK}}

def cycle(bot,data):
    stamps={}
    for s,a in data.items():
        name=s+'USDT'
        stamp=datetime.fromtimestamp(a[-1,0]/1000+300,timezone.utc)
        state=bot.store.evaluation_state(name)
        if state and stamp.isoformat()<=state['observed_at']:continue
        bot.store.save_snapshot(Snapshot(name,'crypto',float(a[-1,4]),'USDT',stamp,'Binance 5m',tuple(map(float,a[-49:,4]))))
        stamps[name]=stamp.isoformat()
    for name,stamp in stamps.items():
        r=bot.tick(name)
        print(stamp,name,r['signal'],r['action'],r['portfolio']['equity'])
    return len(stamps)

if __name__=='__main__':
    import os
    bot=PaperRobot(Store('state/demo.db'),max_age_seconds=315)
    bot.start()
    data=live7()
    count=cycle(bot,data)
    status=bot.status()
    summary=f"GT 7.2 • PAPER • {count} nových cen • {status['equity']:.2f} USDT • {status['open_positions']} otevřených pozic"
    print(summary)
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
        print(summary,file=f)
