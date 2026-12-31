CREATE TABLE IF NOT EXISTS instruments(
 symbol TEXT, observed_ms INTEGER, launch_ms INTEGER, delivery_ms INTEGER,
 status TEXT, metadata TEXT NOT NULL, PRIMARY KEY(symbol,observed_ms)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS open_interest(
 symbol TEXT, ts INTEGER, interval_min INTEGER, contracts REAL NOT NULL,
 PRIMARY KEY(symbol,interval_min,ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS funding_rates(
 symbol TEXT, ts INTEGER, rate REAL NOT NULL, PRIMARY KEY(symbol,ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sync_batches(
 id INTEGER PRIMARY KEY, cutoff INTEGER NOT NULL, observed_ms INTEGER NOT NULL,
 scope TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_coverage(
 batch INTEGER, dataset TEXT, symbol TEXT, start_ms INTEGER, end_ms INTEGER,
 expected INTEGER, stored INTEGER, state TEXT, attempts INTEGER DEFAULT 0,
 error TEXT, updated INTEGER, PRIMARY KEY(batch,dataset,symbol,start_ms)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS progress ON sync_coverage(batch,state,dataset,end_ms);
CREATE TABLE IF NOT EXISTS historical_alerts(
 version TEXT, symbol TEXT, t_ms INTEGER, side TEXT, minutes INTEGER,
 payload TEXT NOT NULL, PRIMARY KEY(version,symbol,t_ms,side,minutes)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS market_regimes(
 version TEXT, ts INTEGER, features TEXT NOT NULL, PRIMARY KEY(version,ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS research_features(
 version TEXT, symbol TEXT, t_ms INTEGER, side TEXT, minutes INTEGER,
 features TEXT NOT NULL, PRIMARY KEY(version,symbol,t_ms,side,minutes)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS experiment_runs(
 id INTEGER PRIMARY KEY, created INTEGER, version TEXT, settings TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS experiment_results(
 run_id INTEGER, cohort TEXT, metrics TEXT NOT NULL, PRIMARY KEY(run_id,cohort)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS covered_windows ON sync_coverage(symbol,dataset,start_ms,end_ms) WHERE state='ok';
