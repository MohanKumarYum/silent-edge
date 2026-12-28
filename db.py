import sqlite3, json, time

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER, symbol TEXT, direction TEXT, setup TEXT, grade TEXT,
  entry_lo REAL, entry_hi REAL, entry_ref REAL,
  stop REAL, tp1 REAL, tp2 REAL, rr REAL,
  liquidity_tier TEXT, crowd_state TEXT, btc_regime TEXT, rs_flag TEXT,
  gates TEXT, snapshot TEXT,
  alert_sent INTEGER DEFAULT 0, created_at INTEGER
);
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  signal_id INTEGER, action TEXT, ts INTEGER, price REAL
);
CREATE TABLE IF NOT EXISTS paper_trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  signal_id INTEGER, symbol TEXT, direction TEXT,
  entry_ts INTEGER, entry_price REAL, stop REAL, tp1 REAL, tp2 REAL,
  status TEXT, exit_ts INTEGER, exit_price REAL,
  r_multiple REAL, fees REAL, funding_paid REAL,
  tp1_hit INTEGER DEFAULT 0, be_moved INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS gate_evals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER, symbol TEXT, gate TEXT, passed INTEGER, value TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS cooldowns (
  symbol TEXT, direction TEXT, setup TEXT,
  last_fire_ts INTEGER, last_price REAL, last_stop_ts INTEGER,
  PRIMARY KEY (symbol, direction, setup)
);
CREATE TABLE IF NOT EXISTS market_snapshots (
  ts INTEGER PRIMARY KEY, btc_regime TEXT, btc_close REAL
);
"""

class DB:
    def __init__(self, path="silent-edge.db"):
        self.c = sqlite3.connect(path, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.c.executescript(SCHEMA)
        self.c.commit()

    def insert_signal(self, sig, gates, snapshot):
        cur = self.c.execute(
            """INSERT INTO signals (ts,symbol,direction,setup,grade,entry_lo,entry_hi,
               entry_ref,stop,tp1,tp2,rr,liquidity_tier,crowd_state,btc_regime,rs_flag,
               gates,snapshot,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sig.ts, sig.symbol, sig.direction, sig.setup, sig.grade,
             sig.entry_lo, sig.entry_hi, sig.entry_ref, sig.stop, sig.tp1, sig.tp2, sig.rr,
             sig.liquidity_tier, sig.crowd_state, sig.btc_regime, sig.rs_flag,
             json.dumps(gates), json.dumps(snapshot), int(time.time() * 1000)))
        self.c.commit()
        return cur.lastrowid

    def log_decision(self, signal_id, action, price):
        """First Take/Ignore wins, including across restarts and repeated callbacks."""
        if action not in ("take", "ignore"):
            return False
        signal = self.c.execute(
            "SELECT snapshot FROM signals WHERE id=? AND alert_sent=1", (signal_id,)
        ).fetchone()
        if not signal:
            return False
        # Prefer the full precision quote saved at alert time. Older cards lack it.
        price = json.loads(signal["snapshot"] or "{}").get("last", price)
        with self.c:
            cur = self.c.execute(
                """INSERT INTO decisions (signal_id,action,ts,price)
                   SELECT ?,?,?,? WHERE NOT EXISTS
                   (SELECT 1 FROM decisions WHERE signal_id=?)""",
                (signal_id, action, int(time.time() * 1000), price, signal_id))
        return cur.rowcount == 1

    def log_gate(self, ts, symbol, gate, passed, value, detail):
        self.c.execute(
            "INSERT INTO gate_evals (ts,symbol,gate,passed,value,detail) VALUES (?,?,?,?,?,?)",
            (ts, symbol, gate, int(passed), str(value), detail))
        self.c.commit()

    def get_cooldown(self, symbol, direction, setup):
        r = self.c.execute(
            "SELECT * FROM cooldowns WHERE symbol=? AND direction=? AND setup=?",
            (symbol, direction, setup)).fetchone()
        return dict(r) if r else None

    def set_cooldown(self, symbol, direction, setup, price):
        now = int(time.time() * 1000)
        self.c.execute(
            """INSERT INTO cooldowns (symbol,direction,setup,last_fire_ts,last_price,last_stop_ts)
               VALUES (?,?,?,?,?,COALESCE((SELECT last_stop_ts FROM cooldowns
               WHERE symbol=? AND direction=? AND setup=?),0))
               ON CONFLICT(symbol,direction,setup) DO UPDATE SET
               last_fire_ts=excluded.last_fire_ts, last_price=excluded.last_price""",
            (symbol, direction, setup, now, price, symbol, direction, setup))
        self.c.commit()

    def mark_stop(self, symbol, direction, setup):
        now = int(time.time() * 1000)
        self.c.execute(
            "UPDATE cooldowns SET last_stop_ts=? WHERE symbol=? AND direction=? AND setup=?",
            (now, symbol, direction, setup))
        self.c.commit()
