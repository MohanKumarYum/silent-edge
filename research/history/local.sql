CREATE TABLE IF NOT EXISTS source_files(
 id INTEGER PRIMARY KEY, fingerprint TEXT, kind TEXT, venue TEXT, symbol TEXT,
 minutes INTEGER, records INTEGER, added INTEGER, conflicts INTEGER,
 UNIQUE(fingerprint,kind,venue,symbol,minutes)
);
CREATE TABLE IF NOT EXISTS source_locations(
 location TEXT, source_id INTEGER, PRIMARY KEY(location,source_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS imported_candles(
 venue TEXT,symbol TEXT,minutes INTEGER,ts INTEGER,
 open REAL,high REAL,low REAL,close REAL,volume REAL,turnover REAL,source_id INTEGER,
 PRIMARY KEY(venue,symbol,minutes,ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS imported_funding(
 venue TEXT,symbol TEXT,ts INTEGER,rate REAL,mark_price REAL,interval_min INTEGER,source_id INTEGER,
 PRIMARY KEY(venue,symbol,ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS source_variants(
 source_id INTEGER,ts INTEGER,values_json TEXT,PRIMARY KEY(source_id,ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS research_artifacts(
 source_id INTEGER PRIMARY KEY,encoding TEXT,content BLOB
);
CREATE TABLE IF NOT EXISTS observed_signals(
 source TEXT,ts INTEGER,symbol TEXT,kind TEXT,fields TEXT,
 PRIMARY KEY(source,ts,symbol,kind,fields)
) WITHOUT ROWID;
CREATE VIEW IF NOT EXISTS research_candles AS
 SELECT 'bybit' AS venue,symbol,1 AS minutes,ts,open,high,low,close,volume,turnover,'audit' AS origin FROM candles_1m
 UNION ALL SELECT 'bybit',symbol,1440,ts,open,high,low,close,volume,turnover,'audit' FROM candles_1d
 UNION ALL SELECT venue,symbol,minutes,ts,open,high,low,close,volume,turnover,'local' FROM imported_candles c
 WHERE NOT (venue='bybit' AND ((minutes=1 AND EXISTS(SELECT 1 FROM candles_1m b WHERE b.symbol=c.symbol AND b.ts=c.ts))
 OR (minutes=1440 AND EXISTS(SELECT 1 FROM candles_1d b WHERE b.symbol=c.symbol AND b.ts=c.ts))));
CREATE VIEW IF NOT EXISTS research_funding AS
 SELECT 'bybit' AS venue,symbol,ts,rate,'audit' AS origin FROM funding_rates
 UNION ALL SELECT venue,symbol,ts,rate,'local' FROM imported_funding f
 WHERE venue!='bybit' OR NOT EXISTS(SELECT 1 FROM funding_rates b WHERE b.symbol=f.symbol AND b.ts=f.ts);
