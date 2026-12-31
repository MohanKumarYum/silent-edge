from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "history"

from reader import connect
from datetime import datetime,timezone,timedelta
import csv
db=connect()
with open(DATA / 'magma.csv','w') as f:
    w=csv.writer(f, lineterminator='\n')
    w.writerow(['UTC','Sydney','level','entry','stop','width_pct','notional_for_5_gross_risk_capped_500','low_to_common_exit','exit_close','gross_pct','net_fixed','net_capped'])
    for date,times,end,level in [('27',[('02:39',.1970-.1978*.001),('02:55',.1992),('03:00',.1979)],'03:39',.1978),('30',[('15:47',4.5659),('15:50',4.5659),('15:51',4.5659),('15:55',4.6431),('16:00',4.5178)],'16:50',4.6756)]:
        def dt(h):return datetime.fromisoformat('2026-12-'+date+'T'+h+'+00:00')
        for clock,stop in times:
            if clock=='15:47':
                stop=db.execute("select min(low) from candles_1m where symbol='MAGMAUSDT' and ts>=? and ts<?",(dt('15:45').timestamp()*1000,dt(clock).timestamp()*1000)).fetchone()[0]-.001*level
            data=db.execute("select open,low,close from candles_1m where symbol='MAGMAUSDT' and ts>=? and ts<? order by ts",(dt(clock).timestamp()*1000,dt(end).timestamp()*1000)).fetchall()
            entry=data[0][0];low=min(x[1] for x in data)
            px=stop if low<=stop else data[-1][2]
            risk=1-stop/entry;size=min(500,5/risk)
            net=px/entry-1-.00055*(1+px/entry)
            w.writerow([dt(clock).isoformat(),dt(clock).astimezone(timezone(timedelta(hours=11))).isoformat(),level,entry,stop,round(risk*100,3),round(size,2),low,px,round(100*(px/entry-1),2),round(500*net,2),round(size*net,2)])
