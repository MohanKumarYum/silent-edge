from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "breakaway22"

import numpy as np
import pandas as pd
a=pd.read_pickle(DATA / 'events.pkl')
def save(x,name):pd.DataFrame(x).to_csv(DATA / (name+'.csv'),index=False,float_format='%.7g')
rng=np.random.default_rng(331)
a['hour']=a.t_ms//3600000
a['weight']=np.minimum(1,1/a.risk)
a['spring']=(a.preD<=0)&(a.preU>=1)
a['dip']=(a.b15<0)|(a.btc<-.5)
a['dec']=a.rho<=.1
a['air']=a.air60.where(a.air60<999,1000).where(a.air60.notna())
a['sl60']=a.sl_min.le(60)
a['sl120']=a.sl_min.le(120)
a['runner']=(a.hitR2<=120)&(a.hitR2<a.SL)
a['accel']=a.move15<-.2
up=a[a.side=='UP'];down=a[a.side=='DOWN']
nf=a[a.focus==0];focus=a[a.focus==1]
cont=down[(down.kind=='continuation')&(down.eff_risk_pct<=3)]
groups=dict(all=a,UP=up,DOWN=down,focus=focus,other=nf,cont=cont)
for k,d in a.groupby('highest_level'):groups[k]=d
H=[5,15,30,60,120,240]
ex='hold R R15 R2 P1 P2 P3 T5 T15 BE'.split()
er=[];haz=[];out=[];splits=[]
for label,d in groups.items():
    for h in H:
        f=d[d.obs_mins>=h];k=str(h)
        for name,b in [('available',f),('common',f[f.obs_mins>=240])]:
            er.append(dict(group=label,h=h,panel=name,n=len(b),ER=b['F'+k].mean()/b['A'+k].mean(),net=b['hold'+k].mean(),stop=b.sl_min.le(h).mean()))
        if h in [15,60,120]:
            for key in ['raw','hold','T15','P2','P3'] if h!=15 else ['raw','hold']:
                y=f[key+k];b=f[('market' if key=='raw' else 'fac'+key)+k]
                splits.append(dict(group=label,h=h,exit=key,n=len(f),mean=y.mean(),factor=b.mean(),residual=(y-b).mean()))
    for target in ['SL','R','P2','P3']:
        end=d.SL.values if target=='SL' else np.minimum(d.SL,d['hit'+target]).values
        risk=np.bincount(end).astype(float)
        sl=np.bincount(end[end==d.SL.values],minlength=len(risk))
        tp=risk-sl
        cens=np.bincount(end[end>d.obs_mins.values],minlength=len(risk))
        surv=1.;loss=win=0.
        for i,N in enumerate(risk[::-1].cumsum()[::-1]):
            if i<1 or N==cens[i]:continue
            N-=cens[i];hs=(sl[i]-cens[i])/N;ht=tp[i]/N
            loss+=surv*hs;win+=surv*ht;surv*=1-hs-ht
            haz.append([label,target,i,N,hs,ht,loss,win,surv])
    for h in [0,60,120,240]:
        f=d[d.obs_mins>=h]
        for key in ex:
            k=key+str(h)
            y=f[k];b=f['fac'+k]
            out.append(dict(group=label,h=h,exit=key,n=len(f),open=f['open'+k].sum(),total=y.sum(),mean=y.mean(),factor=b.mean(),residual=(y-b).mean(),stress=f['stress'+k].mean(),scaled=(y*f.weight).mean(),scaledStress=(f['stress'+k]*f.weight).mean(),notional=500*f.weight.mean()))
save(out,'exits');save(er,'edge');save(splits,'split')
save(pd.DataFrame(haz,columns='group target minute risk hSL hTP cifSL cifTP survival'.split()),'hazard')
# Hourly sign randomization and separate pairs bootstraps for the registered contrasts.
tests=[]
def test(label,d,key,other=None,flag=None):
    d=d[d[key].notna()]
    y=d[key].to_numpy(float).copy()
    b=d['fac'+key].values.copy() if 'fac'+key in d else np.zeros(len(d))
    if other:
        y-=d[other].values;b-=d['fac'+other].values
    w=np.ones(len(d)) if flag is None else d[flag].values.astype(float)
    u=1-w
    def est(Y,N,Z,M):return Y/N-(Z/M if u.sum() else 0)
    vals=np.c_[y*w,w,y*u,u]
    point=est(*vals.sum(0))
    res=dict(test=label,n=w.sum(),control=u.sum(),mean=point,factor=est(b@w,w.sum(),b@u,u.sum()))
    for tag,ids in [('30',d.t_ms//1800000),('60',d.hour),('sym',d.symbol)]:
        sums=pd.DataFrame(vals).groupby(ids.values).sum().values
        G=len(sums);res['G'+tag]=G
        with np.errstate(invalid='ignore',divide='ignore'):
            bs=est(*(rng.multinomial(G,np.ones(G)/G,3000)@sums).T)
            jack=est(*(vals.sum(0)-sums).T)
        res['lo'+tag],res['hi'+tag]=np.nanquantile(bs,[.025,.975])
        res['min'+tag],res['max'+tag]=np.nanmin(jack),np.nanmax(jack)
        if tag=='60':
            score=sums[:,0]/w.sum()
            if u.sum():score-=sums[:,2]/u.sum()
            res['p']=(1+(abs(rng.choice([-1,1],(19999,G))@score)>=abs(point)-1e-10).sum())/20000
    tests.append(res)
for k,d,key in [('UP',up,'T15'),('cont',cont,'hold'),('other',nf,'P2'),('DOWN',down,'P2'),('focus',focus,'hold')]:
    for h in ['0','120']:test(k+key+h,d,key+h)
for k,d in [('UP',up),('DOWN',down)]:
    for h in ['0','120']:
        for target in ['P2','P3']:test(k+' trail minus '+target+' '+h,d,'T15'+h,target+h)
    f=d[(d.obs_mins>=120)&(d.symbol!='BTCUSDT')].copy()
    f['clear']=f.air>3
    f['sky']=f.pos20>1 if k=='UP' else f.pos20<0
    f['tight']=f.compression<.15
    for flag in ['spring','clear','sky','tight','focus']:
        z=f.dropna(subset=['air']) if flag=='clear' else f
        if z[flag].sum():test(k+' '+flag,z,'hold120',flag=flag)
    test(k+' clear runners',f.dropna(subset=['air']),'runner',flag='clear')
test('decouple',up[up.dip&up.rho.notna()],'hold120',flag='dec')
test('focus hold',a,'hold120',flag='focus')
test('focus P2',a,'P2120',flag='focus')
tests=pd.DataFrame(tests).sort_values('p')
tests['q']=np.minimum(1,(tests.p*len(tests)/np.arange(1,len(tests)+1))[::-1].cummin()[::-1])
save(tests,'inference')
# Nonlinear maps. The full cache remains in exits, hazard and edge.
"""Ancillary uncertainty bands on the descriptive tables."""
gen=np.random.default_rng(43)
checks=[]
def bands(label,f,keys):
    ys=f[keys].to_numpy(float)
    items=[dict(label=label,outcome=k,n=len(f),mean=y.mean()) for k,y in zip(keys,ys.T)]
    for tag,ids in [('30',f.t_ms//1800000),('60',f.hour),('120',f.hour//2),('symbol',f.symbol)]:
        sums=pd.DataFrame(np.c_[ys,np.ones(len(f))]).groupby(ids.values).sum().values
        n=len(sums)
        if n<2:continue
        sample=gen.multinomial(n,np.ones(n)/n,1500)@sums
        jack=sums.sum(0)-sums
        for k,lo,hi,mn,mx in zip(items,*np.quantile(sample[:,:-1]/sample[:,[-1]],[.025,.975],axis=0),
                                 (jack[:,:-1]/jack[:,[-1]]).min(0),(jack[:,:-1]/jack[:,[-1]]).max(0)):
            k.update({tag+'Lo':lo,tag+'Hi':hi,tag+'Min':mn,tag+'Max':mx})
    checks.extend(items)
alt=a[(a.symbol!='BTCUSDT')&(a.obs_mins>=120)].copy()
alt['long']=alt.side.eq('UP').astype(int)
alt['res']=alt.hold120-alt.fachold120
alt['sky']=np.where(alt.long,alt.pos20>1,alt.pos20<0)
alt['scaled']=alt.weight*alt.hold120
alt['tail']=alt.F120.ge(2)
maps=[];lags=[];stats=[];quant=[];cv=[]
features='long risk focus run extension body compression pos20 pos60 air st btc b15 rv beta rho preU preD preSpread preAbs preQuad'.split()
for side,d in alt.groupby('side'):
    for var in ['state','focus','spring','sky','highest_level','pos20','pos60','air','st','compression','extension','body','preQuad','preSpread','run','risk','dipDec','acceleration','riskFocus','stateFocus']:
        data=d
        bounds=dict(pos20=[0,.2,.8,1],pos60=[0,.2,.8,1],air=[1,3,10,999],st=[-20,-5,0,5,20],compression=[.15,.3,.6],extension=[0,1,2,3],body=[.5,1,1.5],preQuad=[-5,0,5],preSpread=[-1,0,1],run=[0,1,3],risk=[.5,1,2,3,5])
        if var in bounds:cat=pd.cut(d[var],[-np.inf]+bounds[var]+[np.inf])
        elif var in ['dipDec','acceleration']:
            if side=='DOWN':continue
            data=d[d.dip]
            cat=data.dec.astype(str)
            if var=='acceleration':cat=cat+'_'+data.accel.astype(str)
        elif var=='riskFocus':cat=pd.cut(d.risk,[0,1,2,3,5,100]).astype(str)+'_'+d.focus.astype(str)
        elif var=='stateFocus':cat=d.state+'_'+d.focus.astype(str)
        else:cat=d[var]
        batches=list(data.groupby(cat,observed=True,dropna=False))
        # Method of moments random group means with pooled within-cell variance.
        batches=[(k,f) for k,f in batches if len(f)]
        ns=np.array([len(f) for _,f in batches])
        mu=np.array([f.hold120.mean() for _,f in batches])
        sigma=sum((len(f)-1)*np.nan_to_num(f.hold120.var()) for _,f in batches)/max(1,len(data)-len(ns))
        tau=max(0,np.var(mu)-sigma*np.mean(1/ns))
        for k,f in batches:
            w=tau/(tau+sigma/len(f))
            item=dict(side=side,feature=var,bin=k,n=len(f),hours=f.hour.nunique(),EB=w*f.hold120.mean()+(1-w)*data.hold120.mean(),medianRisk=f.risk.median(),medianNet=f.hold120.median(),ER=f.F120.mean()/f.A120.mean())
            for key in ['sl60','sl120','runner','scaled','res','facT15120','facP2120','preU','preD','postU','postD','preAbs','preQuad','rho','raw15','raw60','raw120','market120','move15','move60']+[x+'120' for x in ex]:
                item[key]=f[key].mean()
            maps.append(item)
            bands(side+" "+var+" "+str(k),f,["hold120","T15120","P2120","res","runner","scaled"])
    for label,f in [('all',d),('dec',d[d.dip&d.dec]),('spring',d[d.spring])]:
        for l in range(-10,11):
            z=f['lag'+str(l)]
            lags.append([side,label,l,z.count(),z.mean(),z.median()])
    for key in features[1:]:
        for outcome in ['hold120','res','runner']:
            data=d[[key,outcome,'eff_risk_pct','btc']].dropna().astype(float)
            X=data.iloc[:,:2].rank().values
            Z=np.c_[np.ones(len(data)),data.iloc[:,2:].rank().values]
            rem=X-Z@np.linalg.lstsq(Z,X,rcond=None)[0]
            def bins(col):return np.minimum(4,((col-.5)*5/len(col)).astype(int))
            p=np.histogram2d(*map(bins,X.T),bins=np.arange(6))[0]/len(X)
            expected=p.sum(1)[:,None]*p.sum(0)
            mask=p>0
            stats.append([side,key,outcome,len(X),np.corrcoef(X.T)[0,1],np.corrcoef(rem.T)[0,1],np.sum(p[mask]*np.log(p[mask]/expected[mask]))])
    # Profile the intercept as a quantile and minimize convex check loss.
    for h in ['15','60','120']:
        x=d['move'+h].values
        for key in ['raw','F']:
            y=d[key+h].values
            for q in [.25,.5,.75,.9]:
                def loss(b):
                    r=y-x*b;r-=np.quantile(r,q)
                    return np.maximum(q*r,(q-1)*r).sum()
                lo,hi=-500,500
                for _ in range(55):
                    l=(2*lo+hi)/3;r=(lo+2*hi)/3
                    if loss(l)<loss(r):hi=r
                    else:lo=l
                quant.append([side,h,key,q,np.quantile(y-x*l,q),l])
save(maps,'map')
save(pd.DataFrame(lags,columns='side group lag n mean median'.split()),'lags')
save(pd.DataFrame(stats,columns='side feature y n spearman partial MI'.split()),'dependence')
save(pd.DataFrame(quant,columns='side h y q intercept slope'.split()),'quantiles')
# Purged expanding CART. Minimum 100 rows per leaf, prior weight 100.
def tree(train,test,depth=2):
    parent=train.res.mean()
    best=0;rule=None
    for k in features:
        x=train[k].values
        for cut in np.unique(np.quantile(x,[.2,.4,.6,.8])):
            mask=x<=cut
            if min(mask.sum(),(~mask).sum())<100:continue
            gain=(train.res.values[mask].sum()-mask.sum()*parent)**2*(1/mask.sum()+1/(~mask).sum())
            if gain>best:best=gain;rule=(k,cut)
    pred=pd.Series(parent,index=test.index)
    if rule:
        k,cut=rule
        for branch in [True,False]:
            f=train[(train[k]<=cut)==branch];z=test[(test[k]<=cut)==branch]
            if depth>1:pred.loc[z.index]=tree(f,z,depth-1)[0]
            else:pred.loc[z.index]=(f.res.sum()+100*parent)/(len(f)+100)
    return pred,rule
for hour in range(a.hour.min()+8,a.hour.max()-1,3):
    t=hour*3600000
    train=alt[alt.t_ms+7200000<=t].copy()
    testset=alt[(alt.t_ms>=t)&(alt.t_ms<t+10800000)].copy()
    for k in features:
        med=train[k].median()
        for d in [train,testset]:d[k]=d[k].fillna(med)
    pred,rule=tree(train,testset)
    y=testset.res
    cv.append([pd.to_datetime(t,unit='ms'),len(train),len(y),rule[0],rule[1],np.mean((y-pred)**2),np.mean((y-train.res.mean())**2),pred.corr(y)])
save(pd.DataFrame(cv,columns='UTC train test split cut MSE nullMSE corr'.split()),'cv')
save(a[['time_utc','symbol','side','obs_mins','focus','highest_level','state']+features[1:2]+features[3:]+['postU','postD','postSpread','postAbs','postQuad','days','preBars','dailyAge','longU','longD','longBeta','air20','air60','SL','hitR','hitP2','hitP3','hold120','T15120','P2120']],'sample')

for group,f in groups.items():
    for h in [0,60,120,240]:
        z=f[f.obs_mins>=h]
        bands(group+' '+str(h),z,[k+str(h) for k in ex]+['stress'+k+str(h) for k in ex])
save(checks,'bands')
heads=[]
for group,f,k,old in [('UP',up,'T150','trail_15m_net_usd'),('cont',cont,'hold0','mtm_net_usd'),('other',nf,'P20','b2pct_net_usd')]:
    q=f.dropna(subset=['longBeta'])
    heads.append(dict(group=group,n=len(f),legacy=f[old].sum(),net=f[k].sum(),marked=f.loc[f['open'+k]==1,k].sum(),factor=f['fac'+k].sum(),matched=len(q),shortBetaMean=q['fac'+k].mean(),longBetaMean=q['longFac'+k].mean(),matchedMean=q[k].mean()))
save(heads,'headlines')
for k,old in zip(ex,['mtm','b1r','b15r','b2r','b1pct','b2pct','b3pct','trail_5m','trail_15m','be_trail15']):
    gross=2*a[k+'0']-a['stress'+k+'0']
    assert (gross-.00055*(1000+gross)-a[old+'_net_usd']).abs().max()<.00501,k
assert a.closeError.max()==0 and a.dailyAge.eq(1).all()
assert (a.loc[cont.index,'risk']<=3).all()
assert np.allclose(np.array(haz,dtype=object)[:,6:].astype(float).sum(1),1)
