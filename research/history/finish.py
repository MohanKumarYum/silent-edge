"""One-shot completion of the two approved manifests. No scheduling or live API access."""
from contextlib import closing
import fcntl, shutil, time
from sync import HERE,connect,run
from verify import verify

def log(*message):
    print(time.strftime('%FT%T'),*message,flush=True)

if __name__=='__main__':
    with (HERE/'sync.lock').open('a') as lock:
        log('Waiting for the active downloader to release the writer lock')
        fcntl.flock(lock,fcntl.LOCK_EX)
        with closing(connect()) as db:
            for batch,scope in [(2,'all'),(3,'two-year')]:
                if db.execute('select scope from sync_batches where id=?',(batch,)).fetchone()!=(scope,):
                    raise ValueError('Unexpected batch')
                pending=db.execute("select count(*) from sync_coverage where batch=? and state in ('pending','error')",(batch,)).fetchone()[0]
                log('batch',batch,'unprocessed or failed',pending)
                if pending:
                    if shutil.disk_usage(HERE).free<100*1024**3:
                        raise OSError('Insufficient free disk space')
                    run(db,batch)
            for batch in (2,3):
                log('verifying',batch)
                verify(db,batch,check=batch==3)
            log('Finished, see gaps_2.csv and gaps_3.csv')
