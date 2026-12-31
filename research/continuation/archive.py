"""Store aggregate research outputs under the shared experiment schema. No raw market edits."""
import csv,hashlib,json,sqlite3,time
from pathlib import Path
here=Path(__file__).resolve().parent
db=sqlite3.connect((here.parents[1]/'bt_trace/breakaway/audit_store.db').as_uri()+'?mode=rw',uri=True,timeout=30)
files=['coverage','folds','direction','portfolio','daily','deciles','inference','liquidity','liquidity_folds','extra_thresholds','magma_screen','retest_audit']
result={}
for name in files:
    with (here.parent/'data'/'continuation'/(name+'.csv')).open() as f:
        result[name]=json.dumps(list(csv.DictReader(f)),separators=(',',':'))
settings=json.dumps(dict(protocol=(here/'protocol.md').read_text(),extra='liquidity, geometry, runner and followRank exploratory after initial comparisons',source='batch 2',directory='research/continuation'))
version='continuation-'+hashlib.sha256((settings+str(result)).encode()).hexdigest()[:16]
with db:
    match=db.execute('select id from experiment_runs where version=?',(version,)).fetchone()
    if not match:
        run=db.execute('insert into experiment_runs(created,version,settings) values(?,?,?)',(int(time.time()),version,settings)).lastrowid
        db.executemany('insert into experiment_results values(?,?,?)',[(run,k,v) for k,v in result.items()])
    else:run=match[0]
assert dict(db.execute('select cohort,metrics from experiment_results where run_id=?',(run,)))==result
print('Stored and checked',run,version,len(result),'tables')
db.close()
