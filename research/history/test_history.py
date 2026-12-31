import sqlite3, unittest
from unittest.mock import patch
from sync import HERE, M, fetch, record, uncovered
from import_local import ingest
from reader import candles

class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        for t in ['candles_1m','candles_1d']:
            self.db.execute(f'create table {t}(symbol,ts,open,high,low,close,volume,turnover,primary key(symbol,ts))')
        for file in ['schema.sql','local.sql']:
            self.db.executescript((HERE/file).read_text())

    def test_venues_and_conflicts(self):
        p='ohlc/phase8/raw/bybit/BTCUSDT.csv.gz'
        raw=b'timestamp,open,high,low,close,turnover\n1970-01-01 00:00:00+00:00,10,12,9,11,40\n'
        import gzip
        for path,x in [(p,raw),(p,raw),(p.replace('bybit','okx'),raw),(p,raw.replace(b'11',b'12'))]:
            ingest(self.db,path,gzip.compress(x))
        self.assertEqual(self.db.execute('select count(*) from source_variants').fetchone()[0],1)
        self.assertEqual(self.db.execute('select count(*) from research_candles').fetchone()[0],2)
        self.assertEqual(next(candles(self.db,'BTCUSDT',240,0,240*M))['close'],11)

    def test_range_gap_and_resume(self):
        job=('candles_1m','BTCUSDT',0,2*M,2)
        self.db.execute("insert into sync_coverage values(1,?,?,?,?,?,0,'pending',0,null,null)",job)
        row=('BTCUSDT',0,10,12,9,11,3,35)
        self.assertEqual(record(self.db,1,job,[row,row]),('gap',1))
        with self.assertRaises(LookupError):list(candles(self.db,'BTCUSDT',1,0,2*M))
        self.assertEqual(record(self.db,1,job,[row,('BTCUSDT',M,*row[2:])]),('ok',2))
        self.assertEqual(len(list(candles(self.db,'BTCUSDT',1,0,M))),1)

    def test_incremental(self):
        self.assertEqual(list(uncovered(1,10,[(2,4),(3,5),(6,8)])),[(1,2),(5,6),(8,10)])
        self.assertEqual(list(uncovered(1,10,[(0,5),(5,12)])),[])
        self.assertEqual(list(uncovered(1,10,[])),[(1,10)])

    def test_validation(self):
        job=('candles_1m','BTCUSDT',0,M,1)
        with patch('sync.api',return_value={'result':{'list':[[0,1,2,1,1,5,5],[M,1,2,1,1,5,5]]}}):
            self.assertEqual(len(fetch(job)),1)
        with patch('sync.api',return_value={'result':{'list':[[0,1,2,1,3,5,5]]}}):
            with self.assertRaises(ValueError):fetch(job)

if __name__=='__main__':unittest.main()
