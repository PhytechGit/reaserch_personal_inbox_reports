# Databricks notebook source
# MAGIC %md
# MAGIC # Irrigation shift · pressure optimization report
# MAGIC Builds the per-area report (pressure & weekly schedule + water depth, trunk growth and MDS) and publishes it to the grower's **Phytoweb Personal Area** as an HTML report body with the full PDF attached.
# MAGIC
# MAGIC **How to run**
# MAGIC Standalone: everything (analysis code included) is in this one notebook; fonts are fetched from the jsDelivr CDN on first run.
# MAGIC
# MAGIC 1. Fill the widgets at the top: **Area ID**, **Publish to** (`dev` first), **Dry run** (`true` first).
# MAGIC 2. Run all. The **Recipients** box is filled with the area company's users, the CSM and you. If you change the area, **Run all again** (the list is rebuilt for the new area).
# MAGIC 3. Tick the recipients (or type extra emails in **8 · Add emails**, comma separated — they must be Phytoweb users), check the preview at the bottom, then set **Dry run = false** and run the last cell.
# MAGIC
# MAGIC Order: DEV with yourself only → check the DEV Personal Area → prod (only after the report owner's OK).

# COMMAND ----------

# MAGIC %pip install -q "matplotlib>=3.10" python-bidi fonttools brotli

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("area_id", "", "1 · Area ID")
dbutils.widgets.dropdown("environment", "dev", ["dev", "prod"], "2 · Publish to")
dbutils.widgets.dropdown("dry_run", "true", ["true", "false"], "3 · Dry run (no publish)")
dbutils.widgets.dropdown("weeks", "7", ["3", "5", "7", "9"], "4 · Weeks of data")
dbutils.widgets.text("end_date", "", "5 · End date (blank = today)")
dbutils.widgets.text("min_psi", "14.5", "6 · Fallback minimum PSI")
dbutils.widgets.text("extra_recipients", "", "8 · Add emails (comma separated)")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Library — pressure analysis (no need to edit)
# MAGIC Pump grouping from 10-min pressure, sensitivity to flow, valve diagnosis (OK / SCHEDULE / BLOCK / SETPOINT / EPISODE / MIXED), suggested slot and the pressure chart.

# COMMAND ----------

"""Irrigation shift / pressure optimization scan for one Phytech area.
Subcommands (run in order):
  build   <dir> <valves.json> <spans.json[,..]> <raw.json[,..]>
  pumps   <dir> [--config pumps.csv]          # config = v,pump from Phytech topology; else infer from pressure
  prep    <dir>                               # season spans + same-pump co-flow + per-valve sensitivity
  suggest <dir> <d0> <d1> [--min 14.5]        # auto-find shift slots for SCHEDULE valves -> moves.json
  overlay <dir> <d0> <d1> "<title>" [--min 14.5] [--moves moves.json]
JSON files are databricks MCP results (manifest/result.data_typed_array)."""
import sys, os, json, argparse, numpy as np, pandas as pd, matplotlib
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm
from matplotlib.cm import ScalarMappable
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8.5,'axes.spines.top':False,'axes.spines.right':False})
KPA=6.895

def load(p):
    j=json.load(open(p)); cols=[c['name'] for c in j['manifest']['schema']['columns']]
    if j.get('truncated') or j['manifest'].get('truncated'): print('WARNING: truncated result',p,file=sys.stderr)
    return pd.DataFrame([[v.get('str') for v in r['values']] for r in j['result'].get('data_typed_array',[])],columns=cols)

# ---------------- build
def clean_name(n):   # Phytech often stores 'Block_Block' — keep one copy
    p_=str(n).split('_'); return p_[0].strip() if len(p_)==2 and p_[0].strip()==p_[1].strip() else str(n)

def build_frames(dir_,vm,s,r):
    """same as build, from pandas frames: vm(v,name,typ,ha,mmh,lo) · s(v,st,en,psi,h) · r(v,t,kpa). Used by the Databricks notebook."""
    os.makedirs(dir_,exist_ok=True)
    vm=vm.drop(columns=['pad'],errors='ignore').copy(); vm['v']=vm.v.astype(int); vm['name']=vm.name.map(clean_name)
    for c in ['ha','mmh','lo']: vm[c]=pd.to_numeric(vm[c])
    vm['q']=vm.mmh*vm.ha*10; vm.to_csv(f'{dir_}/valves.csv',index=False)        # nominal m3/h
    s=s.drop(columns=['pad'],errors='ignore').copy(); s['v']=s.v.astype(int)
    for c in ['psi','h']: s[c]=pd.to_numeric(s[c])
    s['st']=pd.to_datetime(s.st); s['en']=pd.to_datetime(s.en)
    s.merge(vm[['v','name','typ','q','lo']],on='v',how='left').drop_duplicates(['v','st']).to_pickle(f'{dir_}/spans_all.pkl')
    r=r.copy(); r['v']=r.v.astype(int); r['kpa']=pd.to_numeric(r.kpa)
    r['t']=pd.to_datetime(r.t); r['psi']=r.kpa/KPA; r.drop_duplicates(['v','t']).to_pickle(f'{dir_}/raw.pkl')
    print(f'valves {len(vm)} spans {len(s)} raw {len(r)} ({r.t.min()} .. {r.t.max()})')

def build(a):
    load_all=lambda fs:pd.concat([load(f) for f in fs.split(',')])
    build_frames(a.dir,load(a.valves),load_all(a.spans),load_all(a.raw))

# ---------------- pumps
def pumps(a):
    vm=pd.read_csv(f'{a.dir}/valves.csv'); nm=vm.set_index('v').name
    if a.config:
        A=pd.read_csv(a.config); A['evidence']='Phytech topology'; A['name']=A.v.map(nm); A.to_csv(f'{a.dir}/assign.csv',index=False); print(A); return
    r=pd.read_pickle(f'{a.dir}/raw.pkl'); r['slot']=r.t.dt.floor('10min')
    P=r.groupby(['slot','v']).psi.mean().unstack(); P=P.reindex(pd.date_range(P.index.min(),P.index.max(),freq='10min'))
    on=P.notna(); st=on&on.shift(1,fill_value=False)&on.shift(-1,fill_value=False)
    D=P.where(st).diff().where(st&st.shift(1,fill_value=False))
    cols=[c for c in D if D[c].notna().sum()>=30]
    C=pd.DataFrame(np.nan,index=cols,columns=cols); N=pd.DataFrame(0,index=cols,columns=cols)
    for i in cols:
        for j in cols:
            if i<j:
                m=D[i].notna()&D[j].notna(); n=int(m.sum()); N.loc[i,j]=N.loc[j,i]=n
                if n>=12 and D[i][m].std()>0 and D[j][m].std()>0: C.loc[i,j]=C.loc[j,i]=np.corrcoef(D[i][m],D[j][m])[0,1]
    par={c:c for c in cols}
    def f(x):
        while par[x]!=x: par[x]=par[par[x]]; x=par[x]
        return x
    for i in cols:
        for j in cols:
            if i<j and C.loc[i,j]>=a.rlink: par[f(i)]=f(j)
    comp=pd.Series({c:f(c) for c in cols}); sz=comp.value_counts(); big=sz[sz>=3].index.tolist()
    lab={c:f'Pump {chr(65+k)}' for k,c in enumerate(big)}
    rows=[]
    for c in cols:
        if comp[c] in big: rows.append((c,lab[comp[c]],f'co-moving pressure (r≥{a.rlink}) with {sz[comp[c]]-1} valves')); continue
        sc={}
        for b in big:
            B=comp[comp==b].index; x=C.loc[c,B].dropna(); w=N.loc[c,x.index]
            if len(x) and w.sum()>=20: sc[lab[b]]=(x*w).sum()/w.sum()
        best=max(sc,key=sc.get) if sc else None
        if best and sc[best]>=0.4 and all(sc[best]-v>=0.25 for k,v in sc.items() if k!=best): rows.append((c,best,f'moderate link r={sc[best]:.2f}'))
        elif len(big)==2 and len(sc)==1 and list(sc.values())[0]<0.15:
            rows.append((c,[lab[b] for b in big if lab[b] not in sc][0],'by elimination (independent of the other pump)'))
        else: rows.append((c,'Independent','no shared pressure signal (regulated block / own supply)'))
    miss=[v for v in vm.v if v not in set(cols)]   # too little 10-min data to correlate: keep them, unlinked
    rows+= [(v,'Independent','too little 10-min pressure data to link to a pump') for v in miss]
    A=pd.DataFrame(rows,columns=['v','pump','evidence']); A['name']=A.v.map(nm); A.to_csv(f'{a.dir}/assign.csv',index=False)
    for x in big:
        for y in big:
            if x<y:
                X=comp[comp==x].index; Y=comp[comp==y].index; s_=C.loc[X,Y].stack(); w=N.loc[X,Y].stack().reindex(s_.index)
                print(f'{lab[x]} vs {lab[y]}: r={((s_*w).sum()/w.sum()):.2f} over {int(w.sum())} slots  (≈0 = independent pumps)')
    print(A.pump.value_counts())

# ---------------- prep: season spans with pump, co-flow, sensitivity
def coflow(s,d0=None,d1=None):
    grid=pd.date_range(s.st.min().floor('D'),s.en.max().ceil('D'),freq='10min'); gi=grid.values
    Q={P:np.zeros(len(grid)) for P in s.P.unique()}; idx=[]
    for r in s.itertuples():
        a=np.searchsorted(gi,np.datetime64(r.st)); b=np.searchsorted(gi,np.datetime64(r.en)); Q[r.P][a:b]+=r.q; idx.append((a,b))
    co=[(Q[P][a:b].mean()-q) if b>a else np.nan for (a,b),P,q in zip(idx,s.P,s.q)]
    return co,Q,grid
def prep(a):
    s=pd.read_pickle(f'{a.dir}/spans_all.pkl'); A=pd.read_csv(f'{a.dir}/assign.csv')
    s['P']=s.v.map(dict(zip(A.v,A.pump))); s=s[s.P.notna()&s.q.notna()].copy()
    s['co'],_,_=coflow(s); s.to_pickle(f'{a.dir}/season_spans.pkl')
    pool={}
    for P,g in s.dropna(subset=['psi','co']).groupby('P'):   # pump-level within-valve slope (PSI per 100 m3/h)
        x=g.co/100-g.groupby('v').co.transform('mean')/100; y=g.psi-g.groupby('v').psi.transform('mean')
        pool[P]=max(-(x*y).sum()/max((x**2).sum(),1e-9),0)
    # 'light load' threshold per pump, scaled to the system: 20% of its typical co-flow, between 5 and 100 m3/h
    LC={P:float(np.clip(0.2*g.co.median(),5,100)) for P,g in s.dropna(subset=['co']).groupby('P')}
    rows=[]
    for (v,n,P),g in s.dropna(subset=['psi','co']).groupby(['v','name','P']):
        own=max(-np.polyfit(g.co/100,g.psi,1)[0],0) if (len(g)>=8 and g.co.std()>0.25*LC[P]) else 0
        lo=g[g.co<=LC[P]]; lowco=lo.psi.median() if len(lo)>=3 else np.nan
        rows.append(dict(v=v,name=n,P=P,sens=max(own,0.5*pool[P]),lowco=lowco,lc=LC[P]))   # conservative: never < half pump-level
    M=pd.DataFrame(rows); M.to_csv(f'{a.dir}/sensitivity.csv',index=False)
    print('pump-level PSI lost per +100 m3/h on the same pump:',{k:round(v,2) for k,v in pool.items()})

# ---------------- diagnosis (shared)
def diagnose(s,S_all,M,MIN0,per_valve=True):
    """MIN = each valve's configured lower threshold (pressure_lower_threshold_psi) when per_valve, else MIN0"""
    sens=M.set_index('v').sens.to_dict(); LCv=M.set_index('v').lc.to_dict() if 'lc' in M else {}; rows=[]
    for (v,n,P),g in s.dropna(subset=['psi']).groupby(['v','name','P']):
        lc=LCv.get(v,100)
        MIN=float(g.lo.iloc[0]) if (per_valve and 'lo' in g and pd.notna(g.lo.iloc[0]) and g.lo.iloc[0]>0) else MIN0
        if len(g)<3: continue
        ga=S_all[S_all.v==v].dropna(subset=['psi','co']); se=sens.get(v,0)
        co=g.co.median(); light=g.psi.median()+se*(co-lc)/100 if co>lc else g.psi.median()
        lowobs=ga[ga.co<=1.2*lc].psi.median() if (ga.co<=1.2*lc).sum()>=3 else np.nan
        if pd.notna(lowobs) and lowobs<MIN: light=min(light,lowobs)
        low=(g.psi<MIN).mean(); gap=light-g.psi.median(); med=g.psi.median()
        gl,gc=g[g.co<=lc],g[g.co>lc]
        crowd_gap=((gc.psi<MIN).mean()-(gl.psi<MIN).mean()) if (len(gl)>=5 and len(gc)>=5) else 0
        light_med=gl.psi.median() if len(gl)>=5 else np.nan
        # EPISODE: low runs bunched in one stretch of days (a fault that came and went), fine outside it
        ep=None; ep_in=ep_out=np.nan; lw=g[g.psi<MIN]
        if len(lw)>=4:
            t=lw.st.sort_values().reset_index(drop=True); span=(g.st.max()-g.st.min()).days or 1
            for i in range(len(t)):
                j=t[(t>=t[i])&(t<=t[i]+pd.Timedelta('21D'))].index.max()
                if (j-i+1)>=0.8*len(t):
                    a_,b_=t[i],t[j]; out=g[(g.st<a_-pd.Timedelta('1D'))|(g.st>b_+pd.Timedelta('1D'))]
                    if (b_-a_).days<=0.5*span and len(out)>=5 and (out.psi<MIN).mean()<0.1:
                        ep=f'{a_:%d %b}–{b_:%d %b}'; inn=g[(g.st>=a_-pd.Timedelta('1D'))&(g.st<=b_+pd.Timedelta('1D'))]
                        ep_in,ep_out=inn.psi.median(),out.psi.median()
                    break
        if low<0.2: dx='OK'
        elif ep: dx='EPISODE'
        elif light>=MIN+0.5 and gap>=1.5: dx='SCHEDULE'
        elif crowd_gap>=0.2 and light_med>=MIN: dx='SCHEDULE'      # mostly fine alone, low mainly when sharing the pump
        elif MIN-1.5<=med<MIN+0.3: dx='SETPOINT'
        elif ga.psi.quantile(.9)<MIN+1 and med<MIN: dx='BLOCK'
        else: dx='MIXED'
        wk=g.groupby(g.st.dt.to_period('W')).psi.apply(lambda x:(x<MIN).any())
        rows.append(dict(v=v,name=n,P=P,runs=len(g),median_psi=med,share_low=low,weeks_low=int(wk.sum()),weeks=len(wk),
                         sens=se,psi_if_light=light,median_h=g.h.median(),diagnosis=dx,min=MIN,low_alone=(gl.psi<MIN).mean() if len(gl) else np.nan,
                         low_shared=(gc.psi<MIN).mean() if len(gc) else np.nan,psi_alone=light_med,episode=ep if dx=='EPISODE' else '',ep_in=ep_in,ep_out=ep_out,
                         start=(g.st.dt.hour*60+g.st.dt.minute).median()))
    return pd.DataFrame(rows)

def apply_moves(s,moves):
    s=s.copy()
    for i,x in s.iterrows():
        if x['name'] in moves:
            a_,b_=moves[x['name']]; day0=(x.st-pd.Timedelta('3h')).normalize()
            ns=day0+pd.Timedelta(a_+':00'); dur=(x.en-x.st) if b_ is None else (pd.Timedelta(b_+':00')-pd.Timedelta(a_+':00'))%pd.Timedelta('1D')
            s.at[i,'st']=ns; s.at[i,'en']=ns+dur
    return s
def project(s,moved,M):
    sens=M.set_index('v').sens.to_dict(); lowco=M.set_index('v').lowco.to_dict(); LCv=M.set_index('v').lc.to_dict() if 'lc' in M else {}
    moved=moved.copy(); moved['co2'],_,_=coflow(moved)
    p=[]
    for x,y in zip(s.itertuples(),moved.itertuples()):
        if pd.isna(x.psi): p.append(np.nan); continue
        v=x.psi+sens.get(x.v,0)*(x.co-y.co2)/100
        if y.co2<=LCv.get(x.v,100) and pd.notna(lowco.get(x.v)): v=min(v,max(lowco[x.v],x.psi))   # never promise more than seen nearly alone
        p.append(v)
    moved['psi2']=p; return moved

# ---------------- suggest
def suggest(a):
    S=pd.read_pickle(f'{a.dir}/season_spans.pkl'); M=pd.read_csv(f'{a.dir}/sensitivity.csv')
    d0,d1=pd.Timestamp(a.d0),pd.Timestamp(a.d1); s=S[(S.st<d1)&(S.en>d0)&(S.h>=0.25)].copy()
    D=diagnose(s,S,M,a.min,not a.global_min); moves={}; report=[]
    for P,dp in D.groupby('P'):
        cand=dp[dp.diagnosis.isin(['SCHEDULE'])|((dp.diagnosis=='BLOCK')&(dp.sens>0.3))]   # BLOCK valves ride along only if they respond to flow
        sched=dp[dp.diagnosis=='SCHEDULE']
        per_day=s[s.v.isin(sched.v)].groupby(['v',s.st.dt.normalize()]).size().median() if len(sched) else 0
        if sched.empty: continue
        if per_day>1.5:
            report.append(f'{P}: {", ".join(sched.name)} run several pulses a day — advise avoiding overlap instead of one fixed slot'); continue
        dur=float(np.ceil(cand.median_h.max()*2)/2)
        best=None
        for start in np.arange(0,24,0.5):
            a_=f'{int(start):02d}:{int(start%1*60):02d}'; e=(start+dur)%24; b_=f'{int(e):02d}:{int(e%1*60):02d}'
            mv={n:[a_,b_] for n in cand.name}
            sm=project(s,apply_moves(s,mv),M); g=sm.groupby('v').psi2.median()
            fix=min(g.get(v,np.nan) for v in sched.v)
            others=[g.get(v) for v in dp[~dp.v.isin(cand.v)].v if pd.notna(g.get(v))]
            base=s.groupby('v').psi.median()
            hurt=max([base[v]-g[v] for v in dp[~dp.v.isin(cand.v)].v if v in g and v in base]+[0])
            mins=dp.set_index('v')['min'].to_dict()
            broken=sum(1 for v in dp[~dp.v.isin(cand.v)].v if v in g and v in base and base[v]>=mins.get(v,a.min)>g[v])
            score=fix-0.5*hurt-5*broken
            if best is None or score>best[0]: best=(score,mv,fix,hurt,a_,b_)
        moves.update(best[1]); report.append(f'{P}: move {", ".join(cand.name)} to {best[4]}–{best[5]} → lowest SCHEDULE valve {best[2]:.1f} PSI; max loss on others {best[3]:.1f} PSI')
    json.dump(moves,open(f'{a.dir}/moves.json','w'),indent=1); print('\n'.join(report) or 'No SCHEDULE valves: re-timing cannot fix pressure here (see BLOCK / SETPOINT).')

# ---------------- Phytech design language (phytech.css tokens)
PT=dict(ink='#0E1A14',ink2='#14241D',bone='#F5F2EA',paper='#F4F1E7',paper2='#FBFAF3',card='#FFFFFF',
        leaf='#2BA24C',bright='#3FC766',label='#1E8A3C',deep='#15642B',amber='#D99A2B',water='#4F8FB0',
        soil='#6B5640',critical='#B3402F',muted=(14/255,26/255,20/255,.62),line=(14/255,26/255,20/255,.10))
DX={'OK':PT['label'],'SCHEDULE':PT['water'],'BLOCK':PT['critical'],'SETPOINT':PT['amber'],'MIXED':PT['soil'],'EPISODE':PT['ink2']}
SANS,MONO='Manrope','JetBrains Mono'
def setup_fonts():
    """Manrope + JetBrains Mono (Phytech design system), downloaded once from the jsDelivr CDN and converted to TTF.
    Falls back to DejaVu Sans when the cluster has no internet."""
    import glob, urllib.request
    from matplotlib import font_manager as fm
    d=os.environ.get('PT_FONT_DIR') or '/local_disk0/tmp/phytech_fonts'; os.makedirs(d,exist_ok=True)
    if len(glob.glob(f'{d}/*.ttf'))<6:
        try:
            from fontTools.ttLib import TTFont
            for pkg,fam,pat,ws in [('manrope','Manrope','manrope-latin-{}-normal',[400,500,600,700]),
                                   ('jetbrains-mono','JetBrains Mono','jetbrains-mono-latin-{}-normal',[400,500])]:
                for w in ws:
                    src=f'{d}/{pat.format(w)}.woff2'
                    urllib.request.urlretrieve(f'https://cdn.jsdelivr.net/npm/@fontsource/{pkg}@5.3.0/files/{pat.format(w)}.woff2',src)
                    f=TTFont(src); f.flavor=None; sub={400:'Regular',500:'Medium',600:'SemiBold',700:'Bold'}[w]
                    for rec in f['name'].names:
                        if rec.nameID in (1,16): rec.string=fam
                        elif rec.nameID in (2,17): rec.string=sub
                        elif rec.nameID==4: rec.string=f'{fam} {sub}'
                    f['OS/2'].usWeightClass=w; f.save(f'{d}/{pat.format(w)}.ttf')
        except Exception as e: print('fonts: falling back to DejaVu (',e,')',file=sys.stderr)
    for f in glob.glob(f'{d}/*.ttf'): fm.fontManager.addfont(f)
    plt.rcParams.update({'font.family':[SANS,'DejaVu Sans'],'text.color':PT['ink'],'axes.labelcolor':PT['muted'],
        'xtick.color':PT['muted'],'ytick.color':PT['muted'],'axes.edgecolor':PT['line'],'axes.facecolor':PT['card'],
        'figure.facecolor':PT['paper'],'savefig.facecolor':PT['paper']})
def pressure_cmap():
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list('pt_pressure',[(0,PT['critical']),(.30,PT['amber']),(.5,'#EFE6C8'),(.72,'#8FB9CF'),(.86,PT['water']),(1,'#24526A')])

# ---------------- overlay chart (Phytech design language)
def grid_sum(s,col):
    """10-min grid totals of `col` (q = nominal m3/h, ha = irrigated area open) per pump."""
    grid=pd.date_range(s.st.min().floor('D'),s.en.max().ceil('D'),freq='10min'); gi=grid.values
    G={P:np.zeros(len(grid)) for P in s.P.unique()}
    for r in s.itertuples():
        a=np.searchsorted(gi,np.datetime64(r.st)); b=np.searchsorted(gi,np.datetime64(r.en)); G[r.P][a:b]+=getattr(r,col)
    return G,grid

def bd(t):
    """matplotlib >= 3.10 lays out right-to-left text (Hebrew/Arabic) itself; older versions need python-bidi"""
    if tuple(int(x) for x in matplotlib.__version__.split('.')[:2])>=(3,10): return str(t)
    try:
        from bidi.algorithm import get_display; return get_display(str(t),base_dir='L')
    except ImportError: return str(t)

def overlay(a):
    setup_fonts()
    from matplotlib.patches import Rectangle, FancyBboxPatch
    MIN=a.min; S=pd.read_pickle(f'{a.dir}/season_spans.pkl'); M=pd.read_csv(f'{a.dir}/sensitivity.csv')
    VM=pd.read_csv(f'{a.dir}/valves.csv'); S['ha']=S.v.map(VM.set_index('v').ha).fillna(0)
    d0,d1=pd.Timestamp(a.d0),pd.Timestamp(a.d1); s=S[(S.st<d1)&(S.en>d0)&(S.h>=0.25)].copy()
    moves=json.load(open(a.moves)) if a.moves else {}
    D=diagnose(s,S,M,MIN,not a.global_min); pumps_=sorted(D.P.unique(),key=lambda p:(p=='Independent',p))
    sm=None; PROJ={}
    if moves:
        sm=project(s,apply_moves(s,moves),M); PROJ=sm.groupby('v').psi2.median().to_dict()
    # display names (RTL-safe); moves are re-keyed to the display names
    rtl=lambda t: any('\u0590'<=ch<='\u06ff' for ch in str(t))
    disp={n:bd(n)+('\u200e' if rtl(n) else '') for n in set(s.name)|set(D.name)}   # LRM keeps following numbers in order
    D['name']=D.name.map(disp); s['name']=s.name.map(disp); moves={disp.get(k,k):v for k,v in moves.items()}
    if sm is not None: sm['name']=sm.name.map(disp)
    a.title=bd(a.title)
    days=pd.date_range(d0.floor('D'),d1.floor('D')-pd.Timedelta('1D'),freq='D'); nweeks=max(len(days)/7,1)
    norm=TwoSlopeNorm(vmin=5,vcenter=MIN,vmax=32); cmap=pressure_cmap()
    WD=['Mon','Tue','Wed','Thu','Fri','Sat','Sun']; T10=pd.Timedelta('10min')
    def per_day(SP,col_p):
        """per calendar day: area open (ha), nominal flow (m3/h), mean pressure of open valves, 144 slots each"""
        out=[]
        for dd in days:
            sub=SP[(SP.en>dd)&(SP.st<dd+pd.Timedelta('1D'))]
            ha=np.zeros(144); q=np.zeros(144); acc=np.zeros(144); cnt=np.zeros(144)
            for r in sub.itertuples():
                i0=max(0,int((r.st-dd)/T10)); i1=min(144,int(np.ceil((r.en-dd)/T10)))
                ha[i0:i1]+=r.ha; q[i0:i1]+=r.q; v=getattr(r,col_p)
                if pd.notna(v): acc[i0:i1]+=v; cnt[i0:i1]+=1
            if ha.sum()>0: out.append((dd,ha,q,np.where(cnt>0,acc/np.maximum(cnt,1),np.nan)))
        return out
    def med(arrs):
        with np.errstate(all='ignore'):
            import warnings; warnings.simplefilter('ignore'); return np.nanmedian(np.array(arrs),axis=0)
    def hhmm(m): m=int(round(m/30)*30)%1440; return f'{m//60:02d}:{m%60:02d}'
    def names(df,k=6): n=df.name.tolist(); return ', '.join(n[:k])+(f' +{len(n)-k} more' if len(n)>k else '')

    # ---- per-valve weekly pattern: weekday dots + typical first start + runs/day
    sched={}
    for v,g in s.groupby('v'):
        g=g.assign(day=g.st.dt.normalize()); first=g.groupby('day').st.min()
        share=[(first.index.dayofweek==k).sum()/nweeks for k in range(7)]
        sched[v]=dict(share=share,start=(first.dt.hour*60+first.dt.minute).median(),perday=g.groupby('day').size().median(),
                      hours=g.groupby('day').h.sum().median())

    # ---- suggested changes
    recs=[]
    for P in pumps_:
        dm=D[(D.P==P)&D.name.isin(list(moves))]
        if len(dm):
            a_,b_=moves[dm.name.iloc[0]]; others=D[(D.P==P)&~D.name.isin(list(moves))]
            loss=max([r.median_psi-PROJ.get(r.v,r.median_psi) for r in others.itertuples()]+[0])
            det='  ·  '.join(f'{r.name}: {r.median_psi:.0f}→{PROJ.get(r.v,np.nan):.0f} PSI' for r in dm.itertuples())
            recs.append(('RE-TIME',f'{P}: move {names(dm)} from ~{hhmm(dm.start.median())} to {a_}'+(f'–{b_}' if b_ else ''),
                         f'{det}  ·  other valves on {P} lose ≤ {loss:.1f} PSI',PT['leaf']))
    for r in D[(D.diagnosis=='SCHEDULE')&~D.name.isin(list(moves))].itertuples():
        g=s[(s.v==r.v)&(s.psi<r.min)]; o=s[(s.P==r.P)&(s.v!=r.v)]; cnt={}
        for x in g.itertuples():
            for nm_ in o[(o.st<x.en)&(o.en>x.st)].name.unique(): cnt[nm_]=cnt.get(nm_,0)+1
        top=sorted(cnt.items(),key=lambda t:-t[1])[:3]
        partners=', '.join(f'{k} ({c/len(g)*100:.0f}% of its low runs)' for k,c in top) if top else 'other valves on the line'
        recs.append(('AVOID OVERLAP',f'{r.name} ({r.P}): don\'t run it together with {", ".join(k for k,_ in top) or "other valves"}',
                     f'alone {r.psi_alone:.0f} PSI, {r.low_alone*100:.0f}% of runs low  ·  shared {r.low_shared*100:.0f}% low  ·  overlaps: {partners}',PT['water']))
    for r in D[D.diagnosis=='BLOCK'].sort_values('median_psi').itertuples():
        recs.append(('FIELD CHECK',f'{r.name} ({r.P})',f'median {r.median_psi:.0f} PSI, {r.share_low*100:.0f}% of runs below its {r.min:g} PSI minimum at any load — check regulator, filter, laterals, sensor'
                     +('  ·  moves with the set but timing alone won\'t fix it' if r.name in moves else ''),DX['BLOCK']))
    for ep,de in D[D.diagnosis=='EPISODE'].groupby('episode'):
        recs.append(('INVESTIGATE',f'Fault {ep}: {names(de)}',
                     '  ·  '.join(f'{r.name}: {r.ep_out:.0f}→{r.ep_in:.0f} PSI' for r in de.itertuples())+'  ·  recovered after; ask what was repaired / changed then',DX['EPISODE']))
    de=D[D.diagnosis=='SETPOINT']
    if len(de): recs.append(('REVIEW',f'Regulator / threshold: {names(de)}','sits within 1.5 PSI under the minimum — regulator set ≈ threshold, or threshold too strict',DX['SETPOINT']))
    de=D[D.diagnosis=='MIXED']
    if len(de): recs.append(('WATCH',f'Intermittent: {names(de)}','low on some runs with no clear load or time pattern — recheck next period',DX['MIXED']))
    de=D[(D.diagnosis=='OK')&(D.median_psi<D['min']+3)]
    if len(de): recs.append(('WATCH',f'Close to the minimum: {names(de)}',f'OK now but within 3 PSI of their minimum — first to drop if load or clogging rises',PT['soil']))
    if os.path.exists(f'{a.dir}/plant/pc.pkl') and not getattr(a,'no_plant',False):
        try:
            inv0={v_:k_ for k_,v_ in disp.items()}
            Tp,_,_,_=plant_table(a.dir,d0,d1,D.assign(name=D.name.map(inv0)))
            Tp['name']=Tp.name.map(lambda n:disp.get(n,n))
            recs+=plant_recs(Tp,PT)
        except Exception as e: print('plant/soil recs skipped:',e,file=sys.stderr)
    if not any(r[0] in ('RE-TIME','AVOID OVERLAP') for r in recs):
        sl=M.groupby('P').sens.median(); sl=', '.join(f'{k} ≈{v:.1f}' for k,v in sl.items() if k!='Independent')
        why=('all valves hold the minimum at current loads' if (D.diagnosis=='OK').all() else 'the low runs are not explained by how many valves run together')
        recs.insert(0,('NO RE-TIMING','No schedule change recommended',f'{why} — moving shifts would not lift pressure'+(f'  ·  PSI lost per +100 m³/h on the same line: {sl}' if sl else ''),PT['water']))

    # ---- which valve rows to draw (cap long lists: flagged + near-minimum first, then lowest OK)
    rows={}
    for P in pumps_:
        dv=D[D.P==P].sort_values('median_psi'); keep=dv[(dv.diagnosis!='OK')|(dv.median_psi<dv['min']+3)|dv.name.isin(list(moves))]
        rest=dv[~dv.v.isin(keep.v)]; take=pd.concat([keep,rest.head(max(a.max_rows-len(keep),0))]).sort_values('median_psi')
        rows[P]=(take,len(dv)-len(take),rest[~rest.v.isin(take.v)])

    # ---- layout (inches)
    HEAD,FOOT,ROW,W=1.45,1.25,.30,19
    REC=.62+.40*len(recs)
    def block_h(n): return .95+1.35+.12+.75+.55+7*.25+.62+n*ROW+(.3 if True else 0)+.45
    H=HEAD+.25+REC+.25+sum(block_h(len(rows[P][0])) for P in pumps_)+FOOT+.1
    fig=plt.figure(figsize=(W,H))
    fy=lambda inch: 1-inch/H                              # inches from top -> figure y
    fig.add_artist(Rectangle((0,fy(HEAD)),1,HEAD/H,transform=fig.transFigure,color=PT['ink'],zorder=-1))
    fig.add_artist(Rectangle((0,0),1,FOOT/H,transform=fig.transFigure,color=PT['ink'],zorder=-1))
    L=max(.06,.012+.0036*D.name.str.len().max()); R,TL,TR=.665,.705,.975
    fig.text(.02,fy(.36),'—  IRRIGATION SHIFT · PRESSURE OPTIMIZATION',family=MONO,fontsize=9.5,color=PT['bright'],va='center',fontweight='medium')
    fig.text(.02,fy(.74),'\u200e'+a.title,fontsize=20,color=PT['bone'],va='center',fontweight='semibold')
    nd_all=len({x.st.normalize() for x in s.itertuples()})
    fig.text(.02,fy(1.08),f'{d0:%d %b} – {(d1-pd.Timedelta("1D")):%d %b %Y} · {nd_all} irrigation days · minimum '+(f'{MIN:g} PSI' if a.global_min or D['min'].nunique()==1 and D['min'].iloc[0]==MIN else 'per valve threshold ('+' / '.join(f'{m:g}' for m in sorted(D['min'].unique(),reverse=True))+' PSI)')+(' · suggested schedule in green' if moves else ''),
             fontsize=10,color=PT['bone'],alpha=.72,va='center')
    kpis=[(f'{len(D)}','valves'),(f'{D.P.nunique()}','pumps / lines'),(f'{(s.psi<s.v.map(D.set_index("v")["min"]).fillna(MIN)).mean()*100:.0f}%','runs below min'),
          (f'{(D.diagnosis!="OK").sum()}','valves flagged'),(f'{sum(r[0] not in ("NO RE-TIMING",) for r in recs)}','actions')]
    for i,(k,l) in enumerate(kpis):
        x=.60+i*.077; fig.text(x,fy(.62),k,fontsize=18,fontweight='semibold',color=PT['bone'],va='center')
        fig.text(x,fy(.98),l.upper(),family=MONO,fontsize=7,color=PT['bright'],va='center')

    # ---- suggested changes card
    top=HEAD+.25
    fig.add_artist(FancyBboxPatch((.02,fy(top+REC)),.955,REC/H,transform=fig.transFigure,boxstyle='round,pad=0,rounding_size=0.006',fc=PT['card'],ec=PT['line'],lw=1,mutation_aspect=W/H))
    fig.add_artist(Rectangle((.02,fy(top+REC)),.004,REC/H,transform=fig.transFigure,color=PT['leaf']))
    fig.text(.035,fy(top+.25),'—  SUGGESTED CHANGES',family=MONO,fontsize=9,color=PT['label'],fontweight='medium',va='center')
    for i,(tag,title,det,c) in enumerate(recs):
        yy=fy(top+.62+.40*i)
        fig.text(.035,yy,f'{i+1}',fontsize=11,fontweight='bold',color=PT['ink'],va='center',ha='center')
        fig.text(.048,yy,tag,family=MONO,fontsize=7.5,color='white',va='center',fontweight='medium',bbox=dict(boxstyle='round,pad=0.35,rounding_size=0.8',fc=c,ec='none'))
        fig.text(.125,yy+.075/H,'\u200e'+title,fontsize=11,fontweight='semibold',color=PT['ink'],va='center')
        fig.text(.125,yy-.11/H,'\u200e'+det,fontsize=8.6,color=PT['muted'],va='center')
    cur=top+REC+.25
    tod=np.arange(0,24,1/6)
    def style(ax,xt=True,grid_y=True):
        ax.set_xlim(0,24); ax.set_xticks(range(0,25,2)); ax.tick_params(length=0,labelsize=7.5)
        ax.set_xticklabels([f'{h:02d}:00' for h in range(0,25,2)] if xt else [],family=MONO)
        for sp_ in ['top','right']: ax.spines[sp_].set_visible(False)
        ax.grid(axis='x',color=PT['line'],lw=.8)
        if grid_y: ax.grid(axis='y',color=PT['line'],lw=.8)
        ax.set_axisbelow(True)
    def side(y_in,h_in,lines):
        for j,(k,v) in enumerate(lines):
            fig.text(TL,fy(y_in+.12+j*.36),k,family=MONO,fontsize=7,color=PT['muted'],va='center')
            fig.text(TL,fy(y_in+.27+j*.36),v,fontsize=10,fontweight='semibold',color=PT['ink'],va='center')

    for P in pumps_:
        dvP=D[D.P==P]; take,nhidden,hidden=rows[P]; n=len(take)
        SP=s[s.P==P]; pdays=per_day(SP,'psi')
        HA=np.array([x[1] for x in pdays]); QQ=np.array([x[2] for x in pdays]); PM=med([x[3] for x in pdays])
        mha=HA.mean(axis=0); mq=QQ.mean(axis=0); share=(HA>0).mean(axis=0)
        moved_here=moves and any(nm_ in moves for nm_ in dvP.name)
        if moved_here:
            pd2=per_day(sm[sm.P==P],'psi2'); HA2=np.array([x[1] for x in pd2]).mean(axis=0); QQ2=np.array([x[2] for x in pd2]).mean(axis=0); PM2=med([x[3] for x in pd2])
        nlow=(dvP.diagnosis!='OK').sum()
        hl={'SCHEDULE':'re-timing can lift pressure','BLOCK':'low at any load — field check','EPISODE':'a fault episode that came and went'}
        msg=('All valves hold the minimum' if nlow==0 else f'{nlow} valve{"s" if nlow>1 else ""} under the minimum'
             +(' · '+', '.join(sorted({hl[d] for d in dvP.diagnosis if d in hl})) if any(d in hl for d in dvP.diagnosis) else ''))
        # section header
        fig.add_artist(Rectangle((.02,fy(cur+.02)),.955,.025/H,transform=fig.transFigure,color=PT['ink'],alpha=.25,zorder=-.5))
        fig.text(.03,fy(cur+.25),f'—  {P.upper()} · {len(pdays)} DAYS · {len(dvP)} VALVES · {VM[VM.v.isin(dvP.v)].ha.sum():.0f} HA',family=MONO,fontsize=8.5,color=PT['label'],fontweight='medium',va='center')
        fig.text(.03,fy(cur+.56),msg,fontsize=13.5,fontweight='semibold',color=PT['ink'],va='center')
        cur+=.95
        # A: irrigated area open (ha) coloured by pressure
        axA=fig.add_axes([L,fy(cur+1.35),R-L,1.35/H])
        for x in HA: axA.plot(tod,x,color=PT['ink'],lw=.5,alpha=.12,drawstyle='steps-post')
        axA.bar(tod,mha,width=1/6,align='edge',color=[cmap(norm(p)) if (q>0 and not np.isnan(p)) else (0,0,0,0) for q,p in zip(mha,PM)],lw=0)
        axA.step(tod,mha,where='post',color=PT['ink'],lw=1.1,label='As run · average area open')
        if moved_here:
            axA.step(tod,HA2,where='post',color=PT['leaf'],lw=2.4,ls=(0,(4,2)),label='Suggested schedule')
            sel=np.where(HA2>0)[0][::3]
            axA.scatter(tod[sel],HA2[sel],c=[cmap(norm(p)) if not np.isnan(p) else (.8,.8,.8,1) for p in PM2[sel]],s=28,edgecolor=PT['deep'],lw=1,zorder=5)
        axA.legend(loc='upper left',fontsize=8,frameon=False,ncol=2)
        style(axA,xt=False); axA.set_ylabel('irrigated area\nopen  ha',fontsize=8,family=MONO)
        axA.set_ylim(0,max(HA.max(),HA2.max() if moved_here else 0)*1.08 if len(HA) else 1)
        pk=int(np.argmax(mha))
        side(cur,1.35,[('PEAK AREA OPEN (AVG DAY)',f'{mha.max():.1f} ha at {tod[pk]:.0f}:00'),('BUSIEST DAY',f'{HA.max():.1f} ha open at once'),
                       ('MEDIAN PSI AT PEAK',f'{PM[pk]:.0f} PSI' if not np.isnan(PM[pk]) else '—')])
        cur+=1.35+.12
        # B: nominal flow line, separate (rate factor × area — indicative only)
        axB=fig.add_axes([L,fy(cur+.75),R-L,.75/H])
        lo,hi=np.percentile(QQ,10,axis=0),np.percentile(QQ,90,axis=0)
        axB.fill_between(tod,lo,hi,step='post',color=PT['water'],alpha=.15,lw=0,label='p10–p90 of days')
        axB.step(tod,mq,where='post',color=PT['water'],lw=1.4,label='Nominal flow · average')
        if moved_here: axB.step(tod,QQ2,where='post',color=PT['leaf'],lw=2,ls=(0,(4,2)),label='Suggested')
        ax2=axB.twinx(); ax2.plot(tod,share*100,color=PT['soil'],lw=1,ls=(0,(2,2)),label='% of days running'); ax2.set_ylim(0,105)
        ax2.tick_params(colors=PT['soil'],labelsize=7,length=0); ax2.set_ylabel('% days',color=PT['soil'],fontsize=7,family=MONO)
        for sp_ in ['top','left']: ax2.spines[sp_].set_visible(False)
        h1,l1=axB.get_legend_handles_labels(); h2,l2=ax2.get_legend_handles_labels(); axB.legend(h1+h2,l1+l2,loc='upper left',fontsize=7.5,frameon=False,ncol=4)
        style(axB); axB.set_ylabel('nominal\nm³/h',fontsize=8,family=MONO); axB.set_ylim(0,max(hi.max(),1)*1.7); ax2.set_ylim(0,170); ax2.set_yticks([0,50,100])
        side(cur,.75,[('NOMINAL FLOW (RATE × AREA)',f'peak {mq.max():.0f} m³/h avg · {QQ.max():.0f} max'),])
        cur+=.75+.55
        # W: weekly schedule — weekday × hour, band height = average area open, colour = median pressure
        fig.text(L,fy(cur-.2),'WEEKLY SCHEDULE  ·  AVERAGE WEEK  ·  BAND HEIGHT = AREA OPEN, COLOUR = PRESSURE',family=MONO,fontsize=7.5,color=PT['label'],va='center')
        axW=fig.add_axes([L,fy(cur+7*.25),R-L,7*.25/H])
        wk_tot=[]
        hmax=max(HA.max(),1e-9)
        for k in range(7):
            idx=[i for i,x in enumerate(pdays) if x[0].dayofweek==k]
            if not idx: wk_tot.append(0); continue
            ha_k=HA[idx].mean(axis=0); pm_k=med([pdays[i][3] for i in idx]); wk_tot.append(ha_k.sum()/6)
            for j in range(144):
                if ha_k[j]>0 and not np.isnan(pm_k[j]):
                    h=.12+.76*min(ha_k[j]/np.percentile(HA[HA>0],95),1); axW.add_patch(Rectangle((j/6,k-h/2),1/6,h,color=cmap(norm(pm_k[j])),lw=0))
            if moved_here:
                idx2=[i for i,x in enumerate(pd2) if x[0].dayofweek==k]
                mv=sm[(sm.P==P)&sm.name.isin(list(moves))&(sm.st.dt.dayofweek==k)]
                if len(mv):
                    a0=(mv.st.dt.hour*60+mv.st.dt.minute).median()/60; dur=(mv.en-mv.st).dt.total_seconds().median()/3600
                    for x0,x1 in [(a0,min(a0+dur,24))]+([(0,a0+dur-24)] if a0+dur>24 else []):
                        axW.add_patch(FancyBboxPatch((x0,k-.44),x1-x0,.88,boxstyle='round,pad=0,rounding_size=0.1',fc='none',ec=PT['leaf'],lw=1.6,ls=(0,(4,2)),zorder=5,mutation_aspect=.3))
            axW.axhline(k+.5,color=PT['line'],lw=.6)
        axW.set_yticks(range(7)); axW.set_yticklabels(WD,fontsize=8.5,color=PT['ink'],family=MONO); axW.set_ylim(6.55,-.55)
        style(axW,grid_y=False)
        axWt=fig.add_axes([TL,fy(cur+7*.25),TR-TL,7*.25/H]); axWt.set_ylim(6.55,-.55); axWt.set_xlim(0,1); axWt.axis('off')
        axWt.text(0,-.9,'AREA-HOURS IRRIGATED (AVG)',family=MONO,fontsize=7,color=PT['muted'])
        mx=max(wk_tot) or 1
        for k,t in enumerate(wk_tot):
            axWt.add_patch(Rectangle((0,k-.28),.55*t/mx,.56,color=PT['leaf'],alpha=.55,lw=0))
            axWt.text(.58,k,f'{t:.0f} ha·h',fontsize=8,va='center',color=PT['ink'] if t else PT['muted'])
        cur+=7*.25+.62
        # V: valves on the 24-h clock + table with weekly pattern
        fig.text(L,fy(cur-.25),'VALVES  ·  BAND HEIGHT = HOW OFTEN IT RUNS THEN, COLOUR = ITS MEDIAN PRESSURE'+(f'  ·  {nhidden} more OK valves not shown ({hidden.median_psi.min():.0f}–{hidden.median_psi.max():.0f} PSI)' if nhidden else ''),
                 family=MONO,fontsize=7.5,color=PT['label'],va='center')
        axV=fig.add_axes([L,fy(cur+n*ROW),R-L,n*ROW/H]); axT=fig.add_axes([TL,fy(cur+n*ROW),TR-TL,n*ROW/H])
        nd=max(len(pdays),1)
        for i,(v,nm_) in enumerate(zip(take.v,take.name)):
            on=np.zeros(144); acc=[[] for _ in range(144)]
            for dd in days:
                m=np.zeros(144,bool)
                for r in s[(s.v==v)&(s.en>dd)&(s.st<dd+pd.Timedelta('1D'))].itertuples():
                    i0=max(0,int((r.st-dd)/T10)); i1=min(144,int(np.ceil((r.en-dd)/T10))); m[i0:i1]=True
                    if pd.notna(r.psi):
                        for j in range(i0,i1): acc[j].append(r.psi)
                on+=m
            fr=on/nd
            for j in range(144):
                if fr[j]>0 and acc[j]:
                    h=.18+.64*min(fr[j]/max(fr.max(),1e-9),1); axV.add_patch(Rectangle((j/6,i-h/2),1/6,h,color=cmap(norm(np.median(acc[j]))),lw=0))
            if nm_ in moves:
                a_,b_=moves[nm_]; ha_=pd.Timedelta(a_+':00')/pd.Timedelta('1h')
                hb=ha_+(take[take.name==nm_].median_h.iloc[0] if b_ is None else ((pd.Timedelta(b_+':00')-pd.Timedelta(a_+':00'))%pd.Timedelta('1D'))/pd.Timedelta('1h'))
                pp=PROJ.get(v,np.nan)
                for x0,x1 in [(ha_,min(hb,24))]+([(0,hb-24)] if hb>24 else []):
                    axV.add_patch(FancyBboxPatch((x0+.03,i-.42),x1-x0-.06,.84,boxstyle='round,pad=0,rounding_size=0.12',facecolor=cmap(norm(pp)),alpha=.55,edgecolor=PT['leaf'],lw=1.6,ls=(0,(4,2)),zorder=4,mutation_aspect=.25))
                axV.text(ha_+.15,i,f'→ {pp:.0f} PSI',fontsize=7.8,color=PT['deep'],fontweight='bold',va='center',zorder=6)
            axV.axhline(i+.5,color=PT['line'],lw=.6)
        axV.set_yticks(range(n)); axV.set_yticklabels(take.name,fontsize=8.5,color=PT['ink'],fontweight='medium'); axV.set_ylim(n-.45,-.55)
        style(axV,grid_y=False)
        axT.set_ylim(axV.get_ylim()); axT.set_xlim(0,1); axT.axis('off')
        cols=[(0,'MEDIAN'),(.1,'LOW'),(.375,'START'),(.51,'DIAGNOSIS'),(.655,'ACTION')]
        for x,h_ in cols: axT.text(x,-.9,h_,family=MONO,fontsize=6.8,color=PT['muted'],va='center')
        for k,d_ in enumerate('MTWTFSS'): axT.text(.185+k*.024,-.9,d_,family=MONO,fontsize=6.8,color=PT['muted'],va='center',ha='center')
        for i,r in enumerate(take.itertuples()):
            c=DX[r.diagnosis]; strong=r.diagnosis!='OK'; sc=sched.get(r.v)
            axT.text(0,i,f'{r.median_psi:.0f} PSI',fontsize=8.5,va='center',fontweight='semibold' if strong else 'regular',color=PT['ink'])
            axT.text(.105,i,f'{r.share_low*100:.0f}%',family=MONO,fontsize=8,va='center',color=PT['ink'] if strong else PT['muted'])
            if sc:
                for k,sh in enumerate(sc['share']):
                    x=.185+k*.024
                    axT.scatter([x],[i],s=22,marker='o',color=PT['leaf'] if sh>=.5 else 'none',edgecolor=PT['leaf'] if sh>=.15 else PT['line'],lw=.9,zorder=3)
                axT.text(.375,i,hhmm(sc['start'])+(f' ×{sc["perday"]:.0f}' if sc['perday']>=1.5 else ''),family=MONO,fontsize=7.8,va='center',color=PT['ink'])
            axT.text(.51,i,r.diagnosis,family=MONO,fontsize=7,va='center',color='white' if strong else c,fontweight='medium',
                     bbox=dict(boxstyle='round,pad=0.3,rounding_size=0.8',fc=c if strong else 'none',ec=c,lw=.8))
            act=(f'Move to {moves[r.name][0]}'+(f'–{moves[r.name][1]}' if moves[r.name][1] else '')+f' → {PROJ.get(r.v,np.nan):.0f} PSI') if r.name in moves else \
                {'BLOCK':'Field check','SETPOINT':'Review regulator / threshold','SCHEDULE':'Avoid overlap (see list)','MIXED':'Watch','EPISODE':f'Fault {r.episode}'}.get(r.diagnosis,'Close to min' if r.median_psi<r.min+3 else '')
            axT.text(.655,i,act,fontsize=8,va='center',color=PT['deep'] if r.name in moves else (c if strong else PT['soil']),fontweight='semibold' if act else 'regular')
            axT.axhline(i+.5,color=PT['line'],lw=.6)
        cur+=n*ROW+.3+.45

    # ---- footer
    cax=fig.add_axes([.02,(FOOT-.45)/H,.22,.13/H]); cb=fig.colorbar(ScalarMappable(norm=norm,cmap=cmap),cax=cax,orientation='horizontal')
    cb.outline.set_visible(False); cax.tick_params(colors=PT['bone'],labelsize=7.5,length=0); cb.set_ticks([5,10,MIN,20,25,30]); cb.set_ticklabels([f'{t:g}' for t in [5,10,MIN,20,25,30]])
    for t in cax.get_xticklabels(): t.set_family(MONO)
    fig.text(.02,(FOOT-.2)/H,f'PRESSURE · PSI · CENTRE = {MIN:g} PSI MINIMUM',family=MONO,fontsize=7.5,color=PT['bright'],va='center')
    fig.text(.27,(FOOT-.27)/H,'Irrigated area = sum of the open valves\' block areas (valve setup). Nominal flow = mm/h rate × area — indicative only, not metered.\n'
             'Day dots: filled = runs that weekday in most weeks, hollow = some weeks. START = typical first start (×N = runs per day).',fontsize=7.8,color=PT['bone'],alpha=.8,va='center',linespacing=1.4)
    for (x,y0),(k_,txt) in zip([(.27,(FOOT-.52)/H),(.56,(FOOT-.52)/H),(.27,(FOOT-.77)/H),(.56,(FOOT-.77)/H),(.80,(FOOT-.52)/H)],[('SCHEDULE','reaches the minimum when its pump is light — re-time'),('BLOCK','low at any load — regulator / filter / lateral / sensor'),
                                            ('SETPOINT','≤1.5 PSI under the minimum — regulator ≈ threshold'),('MIXED','intermittent — watch'),('EPISODE','low in one stretch of days — a fault')]):
        fig.text(x,y0,k_,family=MONO,fontsize=7,color='white',va='center',bbox=dict(boxstyle='round,pad=0.3,rounding_size=0.8',fc=DX[k_],ec=PT['bone'] if k_=='EPISODE' else 'none',lw=.6))
        fig.text(x+.042,y0,txt,fontsize=7.8,color=PT['bone'],alpha=.8,va='center')
    fig.text(.27,(FOOT-1.03)/H,'Projected PSI = measured PSI shifted by the valve\'s own season-long sensitivity to flow on its pump, day by day; never above what it reached running nearly alone. Statistical projection — confirm with a gauge in a trial week.',
             fontsize=7.6,color=PT['bone'],alpha=.6,va='center')
    fig.text(.98,(FOOT-.17)/H,'Phytech',fontsize=14,fontweight='bold',color=PT['bone'],ha='right',va='center')
    out=f'{a.dir}/'+(f'area{a.area}_pressure_report' if a.area else f'overlay{"_suggested" if moves else ""}')
    fig.savefig(out+'.png',dpi=130); fig.savefig(out+'.pdf')
    inv={v_:k_ for k_,v_ in disp.items()}
    D.assign(name=D.name.map(inv),days=[''.join(d if sched.get(v,{'share':[0]*7})['share'][k]>=.5 else '·' for k,d in enumerate('MTWTFSS')) for v in D.v],
             typical_start=[hhmm(sched[v]['start']) if v in sched else '' for v in D.v],
             runs_per_day=[sched[v]['perday'] if v in sched else np.nan for v in D.v]).to_csv(f'{a.dir}/'+(f'area{a.area}_diagnosis.csv' if a.area else 'diagnosis.csv'),index=False)
    print('saved',out+'.png/.pdf'); print(D.diagnosis.value_counts().to_dict())

# COMMAND ----------

"""Plant & soil response for an area: time for irrigation water to reach ~45 cm, trunk growth vs reference, MDS.
Inputs in <dir>/plant/: soil45.pkl (plot_id,sensor_id,stp,d,t,m,r), pc.pkl (date,project_id,plot_id,mds,growth,gref,ps,et), valve_plot.csv (name,v,plot_id)"""
import os, pandas as pd, numpy as np

def save_inputs(dir_,valve_plot,pc,soil):
    """valve_plot(name,v,plot_id) · pc(date,project_id,plot_id,mds,growth,gref,ps,et) · soil(plot_id,sensor_id,stp,d,t,m,r) -> <dir>/plant/"""
    d=f'{dir_}/plant'; os.makedirs(d,exist_ok=True)
    vp=valve_plot.copy(); vp['name']=vp.name.map(clean_name); vp['v']=vp.v.astype(int); vp['plot_id']=pd.to_numeric(vp.plot_id)
    vp[['name','v','plot_id']].to_csv(f'{d}/valve_plot.csv',index=False)
    pc=pc.copy(); pc['date']=pd.to_datetime(pc.date)
    for c in ['mds','growth','gref','ps','et']: pc[c]=pd.to_numeric(pc[c])
    pc[['project_id','plot_id']]=pc[['project_id','plot_id']].astype(int); pc.to_pickle(f'{d}/pc.pkl')
    soil=soil.copy()
    for c in ['plot_id','sensor_id','stp']: soil[c]=soil[c].astype(int)
    for c in ['d','m','r']: soil[c]=pd.to_numeric(soil[c])
    soil['t']=pd.to_datetime(soil.t); soil.to_pickle(f'{d}/soil45.pkl')
def infiltration(dir_,d0,d1,rise=0.5,horizon_h=30):
    S=pd.read_pickle(f'{dir_}/season_spans.pkl'); S=S[(S.st>=d0)&(S.st<d1)]
    vp=pd.read_csv(f'{dir_}/plant/valve_plot.csv'); soil=pd.read_pickle(f'{dir_}/plant/soil45.pkl')
    soil['val']=np.where(soil.m.notna(),soil.m,np.where(soil.stp==124,soil.r,np.nan))   # 124 reports % in raw
    soil=soil.dropna(subset=['val'])
    best=(soil.groupby(['plot_id','sensor_id','d']).size().reset_index(name='n')
          .assign(dd=lambda x:(x.d-45).abs()).sort_values(['plot_id','dd','n'],ascending=[True,True,False]).drop_duplicates('plot_id'))
    rows=[]
    for r in vp.itertuples():
        b=best[best.plot_id==r.plot_id]
        if b.empty: continue
        b=b.iloc[0]; ts=soil[(soil.sensor_id==b.sensor_id)&(soil.d==b.d)].groupby('t').val.mean().sort_index()
        for x in S[S.v==r.v].itertuples():
            st=x.st.floor('h'); pre=ts[st-pd.Timedelta('3h'):st]
            win=ts[st:st+pd.Timedelta(f'{horizon_h}h')]
            if len(pre)<2 or len(win)<horizon_h*0.6: continue
            base=pre.min(); hit=win[win-base>=rise]
            rows.append(dict(name=r.name,v=r.v,plot_id=r.plot_id,sensor=b.sensor_id,depth=b.d,start=x.st,run_h=x.h,psi=x.psi,
                             reached=len(hit)>0,t45=max((hit.index[0]-x.st)/pd.Timedelta('1h'),0) if len(hit) else np.nan,rise=win.max()-base))
    I=pd.DataFrame(rows)
    summ=I.groupby(['name','depth']).agg(events=('reached','size'),reached=('reached','mean'),t45_med=('t45','median'),
         t45_p25=('t45',lambda x:x.quantile(.25)),t45_p75=('t45',lambda x:x.quantile(.75)),run_h=('run_h','median'),rise=('rise','median'),psi=('psi','median')).reset_index()
    return I,summ
def plant_metrics(dir_,d0,d1):
    pc=pd.read_pickle(f'{dir_}/plant/pc.pkl'); vp=pd.read_csv(f'{dir_}/plant/valve_plot.csv')
    pc=pc[(pc.date>=d0)&(pc.date<d1)].merge(vp[['name','plot_id']],on='plot_id')
    pc=pc[pc.growth.notna()|pc.mds.notna()]
    agg=pc.groupby('name').agg(days=('date','nunique'),growth=('growth','mean'),gref=('gref','mean'),mds_med=('mds','median'),mds_p90=('mds',lambda x:x.quantile(.9)),ps=('ps','mean')).reset_index()
    agg['growth_ratio']=agg.growth/agg.gref
    return pc,agg

def plant_table(dir_,d0,d1,D):
    """merge pressure diagnosis D with infiltration + plant metrics per block"""
    I,summ=infiltration(dir_,d0,d1); pcd,agg=plant_metrics(dir_,d0,d1)
    T=D[['name','median_psi','min','share_low','weeks_low','weeks','diagnosis']].merge(summ.drop(columns='psi'),on='name',how='left').merge(agg,on='name',how='left')
    T['flag']=np.where(T.diagnosis!='OK','low',np.where(T.median_psi<T['min']+3,'near',''))
    return T,I,summ,pcd

def plant_recs(T,PT):
    """suggested-change lines from the plant & soil evidence"""
    out=[]; fm_m=T.mds_med.median(); fm_g=T.growth_ratio.median()
    low=T[T.flag=='low']; fl=T[T.flag!='']
    hit=fl[(fl.mds_med>1.2*fm_m)|(fl.growth_ratio<0.7*fm_g)]
    if len(hit): out.append(('TREES SHOW IT',f'Low / near-minimum pressure with stressed trees: {", ".join(hit.name)}',
        '  ·  '.join(f'{r.name}: MDS {r.mds_med:.0f} µm (farm {fm_m:.0f})'+(f', growth {r.growth_ratio:.2f} (farm {fm_g:.2f})' if pd.notna(r.growth_ratio) else '') for r in hit.itertuples())+'  ·  act on these first',PT['critical']))
    ok=low[(low.mds_med<=fm_m)&~low.name.isin(hit.name)]
    if len(ok): out.append(('NO PLANT IMPACT',f'Trees not affected (yet): {", ".join(ok.name)}',
        '  ·  '.join(f'{r.name}: MDS {r.mds_med:.0f} µm' for r in ok.itertuples())+f' — at or below the farm median ({fm_m:.0f} µm); lower priority',PT['label']))
    dry=T[(T.events>=5)&(T.reached<0.2)]
    if len(dry): out.append(('WATER DEPTH',f'Water rarely reaches 45 cm: {", ".join(dry.name)}',
        '  ·  '.join(f'{r.name}: {r.reached*100:.0f}% of {int(r.events)} runs (~{r.run_h:.1f} h)' for r in dry.itertuples())+'  ·  longer / fewer sets, or check the probe position',PT['water']))
    return out

def render_plant(dir_,d0,d1,title,area=None,focus=None,embed=False):
    """Phytech-styled panel: per block pressure · time to 45 cm · growth vs reference · MDS, flagged valves highlighted."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    setup_fonts()
    D=pd.read_csv(f'{dir_}/area{area}_diagnosis.csv' if area else f'{dir_}/diagnosis.csv')
    T,I,summ,pcd=plant_table(dir_,d0,d1,D)
    T=T.sort_values('median_psi').reset_index(drop=True); n=len(T)
    fm_g=T.growth_ratio.median(); fm_m=T.mds_med.median(); fm_t=T.t45_med.median()
    W,ROW=19,.34; HEAD,TOP,BOT=1.25,1.0,3.9
    H=HEAD+TOP+n*ROW+BOT
    fig=plt.figure(figsize=(W,H)); fy=lambda i:1-i/H
    if embed:
        fig.add_artist(Rectangle((.02,fy(.1)),.955,.025/H,transform=fig.transFigure,color=PT['ink'],alpha=.25))
        fig.text(.03,fy(.4),'—  PLANT & SOIL RESPONSE · DO THE LOW-PRESSURE BLOCKS SHOW IT IN THE TREES?',family=MONO,fontsize=8.5,color=PT['label'],va='center')
        fig.text(.03,fy(.72),'Pressure next to water depth, trunk growth and MDS for every block',fontsize=13.5,color=PT['ink'],fontweight='semibold',va='center')
    else:
        fig.add_artist(Rectangle((0,fy(HEAD)),1,HEAD/H,transform=fig.transFigure,color=PT['ink'],zorder=-1))
        fig.text(.02,fy(.36),'—  PLANT & SOIL RESPONSE OF LOW-PRESSURE BLOCKS',family=MONO,fontsize=9.5,color=PT['bright'],va='center')
        fig.text(.02,fy(.74),'\u200e'+title,fontsize=20,color=PT['bone'],fontweight='semibold',va='center')
    fig.text(.02 if not embed else .03,fy(1.06),f'{pd.Timestamp(d0):%d %b} – {pd.Timestamp(d1)-pd.Timedelta("1D"):%d %b %Y} · blocks ordered by median pressure · highlighted = repeatedly under its minimum (red) or within 3 PSI of it (amber)',fontsize=10,color=PT['muted'] if embed else PT['bone'],alpha=1 if embed else .72,va='center')
    cols=[('PRESSURE',.13,.27),('TIME FOR WATER TO REACH 45 CM',.30,.53),('TRUNK GROWTH ÷ REFERENCE',.56,.75),('MDS (µm) · median, p90',.78,.975)]
    y0=fy(HEAD+TOP); y1=fy(HEAD+TOP+n*ROW)
    axes=[]
    for lab,x0,x1 in cols:
        ax=fig.add_axes([x0,y1,x1-x0,y0-y1]); ax.set_ylim(n-.5,-.5); ax.set_yticks([])
        for sp in ['top','right','left']: ax.spines[sp].set_visible(False)
        ax.tick_params(length=0,labelsize=7.5); ax.grid(axis='x',color=PT['line']); ax.set_axisbelow(True)
        fig.text(x0,fy(HEAD+TOP-.3),lab,family=MONO,fontsize=8,color=PT['label'],va='center'); axes.append(ax)
    axP,axI,axG,axM=axes
    for i,r in T.iterrows():
        if r.flag:
            c=PT['critical'] if r.flag=='low' else PT['amber']
            fig.add_artist(Rectangle((.015,y0-(i+1)*(y0-y1)/n),.965,(y0-y1)/n,transform=fig.transFigure,color=c,alpha=.09,zorder=-.5))
        fig.text(.02,y0-(i+.5)*(y0-y1)/n,r['name'],fontsize=9,fontweight='semibold' if r.flag else 'regular',va='center',color=PT['ink'])
        fig.text(.095,y0-(i+.5)*(y0-y1)/n,{'low':'LOW','near':'NEAR MIN'}.get(r.flag,''),family=MONO,fontsize=6.8,va='center',color=PT['critical'] if r.flag=='low' else PT['soil'])
        # pressure
        axP.plot([0,r.median_psi],[i,i],color=PT['line'],lw=1); axP.scatter(r.median_psi,i,s=36,color=DX.get(r.diagnosis,PT['water']),zorder=3)
        axP.plot([r['min']]*2,[i-.35,i+.35],color=PT['critical'],lw=1.4)
        # infiltration
        if pd.isna(r.events): axI.text(.2,i,'no soil probe on this block',fontsize=7.5,color=PT['muted'],va='center')
        elif r.reached==0: axI.text(.2,i,f'not reached in {int(r.events)} irrigations (run ~{r.run_h:.1f} h)',fontsize=7.5,color=PT['amber'],va='center',fontweight='semibold')
        else:
            axI.plot([r.t45_p25,r.t45_p75],[i,i],color=PT['water'],lw=5,alpha=.35,solid_capstyle='round')
            axI.scatter(r.t45_med,i,s=40,color=PT['water'],zorder=3)
            axI.text(min(r.t45_p75,22)+.5,i,f'{r.t45_med:.1f} h · {r.reached*100:.0f}% of {int(r.events)} runs',fontsize=7.5,va='center',color=PT['ink'])
        # growth
        if pd.notna(r.growth_ratio) and r.growth_ratio<=0:
            axG.text(.02,i,f'{r.growth_ratio:.2f} · trunk not growing',fontsize=7.5,color=PT['critical'],va='center')
        elif pd.notna(r.growth_ratio):
            axG.barh(i,r.growth_ratio,height=.55,color=PT['leaf'] if r.growth_ratio>=fm_g else PT['amber'],alpha=.85)
            axG.text(r.growth_ratio+.02,i,f'{r.growth_ratio:.2f}',fontsize=7.5,va='center')
        elif pd.notna(r.growth): axG.text(.02,i,f'{r.growth:.1f} µm/d · no reference',fontsize=7.5,color=PT['muted'],va='center')
        else: axG.text(.02,i,'no dendrometer',fontsize=7.5,color=PT['muted'],va='center')
        # MDS
        if pd.notna(r.mds_med):
            axM.plot([r.mds_med,r.mds_p90],[i,i],color=PT['soil'],lw=1.2); axM.scatter(r.mds_med,i,s=36,color=PT['soil'],zorder=3)
            axM.text(r.mds_p90+2,i,f'{r.mds_med:.0f} · {r.mds_p90:.0f}',fontsize=7.5,va='center',color=PT['ink'])
    axP.set_xlim(0,max(T.median_psi.max()*1.1,20)); axP.set_xlabel('median PSI (red tick = valve minimum)',fontsize=7.5,family=MONO)
    axI.set_xlim(0,26); axI.axvline(fm_t,color=PT['water'],ls=':',lw=1); axI.set_xlabel(f'hours from irrigation start (dotted = farm median {fm_t:.1f} h)',fontsize=7.5,family=MONO)
    axG.set_xlim(0,max(1.1,np.nanmax(T.growth_ratio.clip(upper=3))*1.15)); axG.axvline(fm_g,color=PT['leaf'],ls=':',lw=1); axG.axvline(1,color=PT['line'],lw=1)
    axG.set_xlabel(f'growth ÷ reference (dotted = farm median {fm_g:.2f})',fontsize=7.5,family=MONO)
    axM.set_xlim(0,np.nanmax(T.mds_p90)*1.25); axM.axvline(fm_m,color=PT['soil'],ls=':',lw=1); axM.set_xlabel(f'µm (dotted = farm median {fm_m:.0f}) · higher = more stress',fontsize=7.5,family=MONO)
    # bottom: time series for focus blocks vs farm
    focus=focus or T[T.flag!=''].name.tolist()
    b0=HEAD+TOP+n*ROW+.75
    fig.text(.02,fy(b0),'—  MDS OVER TIME · FLAGGED BLOCKS VS THE REST OF THE FARM (7-DAY MEDIAN)',family=MONO,fontsize=8.5,color=PT['label'],va='center')
    axT=fig.add_axes([.06,fy(b0+2.3),.42,1.95/H])
    p=pcd.pivot_table(index='date',columns='name',values='mds').rolling(7,min_periods=3).median()
    rest=p.drop(columns=[c for c in focus if c in p],errors='ignore')
    axT.fill_between(p.index,rest.quantile(.25,axis=1),rest.quantile(.75,axis=1),color=PT['water'],alpha=.2,label='rest of farm (p25–p75)',lw=0)
    for c,col in zip([c for c in focus if c in p],[PT['critical'],PT['amber'],PT['water'],PT['soil']]):
        axT.plot(p.index,p[c],color=col,lw=2,label=c)
    axT.legend(fontsize=8,frameon=False,loc='upper left'); axT.set_ylabel('MDS µm',fontsize=8,family=MONO)
    for sp in ['top','right']: axT.spines[sp].set_visible(False)
    axT.tick_params(labelsize=7.5); axT.grid(axis='y',color=PT['line'])
    # soil trace example for a focus block with a probe
    soil=pd.read_pickle(f'{dir_}/plant/soil45.pkl'); soil['val']=np.where(soil.m.notna(),soil.m,np.where(soil.stp==124,soil.r,np.nan))
    rk=I.groupby('name').reached.sum().sort_values(ascending=False)
    ex=[c for c in rk.index if c in focus and rk[c]>=3] or [c for c in focus if c in set(I.name)] or ([] if I.empty else [summ.sort_values('t45_med').name.iloc[len(summ)//2]])
    axS=fig.add_axes([.54,fy(b0+2.3),.435,1.95/H])
    if ex:
        e=ex[0]; ev=I[I.name==e]; sid=ev.sensor.iloc[0]; dpt=ev.depth.iloc[0]
        t1=pd.Timestamp(d1); t0=t1-pd.Timedelta('14D')
        ts=soil[(soil.sensor_id==sid)&(soil.d==dpt)&(soil.t>=t0)&(soil.t<t1)].groupby('t').val.mean()
        axS.plot(ts.index,ts.values,color=PT['water'],lw=1.6)
        for x in ev[(ev.start>=t0)&(ev.start<t1)].itertuples():
            axS.axvspan(x.start,x.start+pd.Timedelta(hours=float(x.run_h)),color=PT['leaf'],alpha=.18,lw=0)
            if x.reached: tt=x.start+pd.Timedelta(hours=float(x.t45)); axS.annotate(f'{x.t45:.1f} h',(tt,ts[ts.index<=tt].iloc[-1] if (ts.index<=tt).any() else ts.iloc[0]),fontsize=7,color=PT['deep'],xytext=(0,6),textcoords='offset points',ha='center')
            else: axS.text(x.start,ts.max(),'✕',color=PT['amber'],fontsize=9,ha='center')
        fig.text(.54,fy(b0),f'—  SOIL MOISTURE AT {dpt:.0f} CM · {e} · LAST 14 DAYS (green = irrigation, label = hours to reach {dpt:.0f} cm)',family=MONO,fontsize=8.5,color=PT['label'],va='center')
        axS.set_ylabel('moisture %',fontsize=8,family=MONO)
    for sp in ['top','right']: axS.spines[sp].set_visible(False)
    axS.tick_params(labelsize=7.5); axS.grid(axis='y',color=PT['line'])
    fig.text(.02,fy(H-.25),'Time to 45 cm = hours from irrigation start until moisture at ~45 cm rises ≥0.5 %vol above its pre-irrigation level (30 h window). Growth ratio = mean daily trunk growth ÷ the crop growth reference. '
             'MDS = maximum daily trunk shrinkage (higher = more water stress).',fontsize=7.6,color=PT['muted'],va='center')
    out=f'{dir_}/'+(f'area{area}_plant_soil_response' if area else 'plant_soil_response')+('_section' if embed else '')
    fig.savefig(out+'.png',dpi=130); fig.savefig(out+'.pdf'); T.to_csv(out+'.csv',index=False); print('saved',out); return T

# COMMAND ----------

import os, json, numpy as np, pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyBboxPatch, FancyArrowPatch
from matplotlib.colors import TwoSlopeNorm

def hhmm(m): m = int(round(m / 30) * 30) % 1440; return f'{m//60:02d}:{m%60:02d}'

def _plant_acts(dir_, d0, d1, D):
    """plant & soil evidence as short action lines (tag, colour, who, why)"""
    if not os.path.exists(f'{dir_}/plant/pc.pkl'): return []
    try:
        Tp = plant_table(dir_, d0, d1, D)[0]
    except Exception as e:
        print('page 1: plant/soil lines skipped:', e); return []
    why = {'TREES SHOW IT': 'low pressure and stressed trees (MDS / growth worse than the farm) — act on these first',
           'NO PLANT IMPACT': 'low pressure, trees not affected yet — lower priority',
           'WATER DEPTH': 'water rarely reaches 45 cm — longer / fewer sets, or check the probe position'}
    return [(tag, col, head.split(': ', 1)[-1], why.get(tag, det)) for tag, head, det, col in plant_recs(Tp, PT)]

def page1(dir_, d0, d1, title, area, min_psi=14.5, plant_acts=None, dpi=130):
    setup_fonts()
    S = pd.read_pickle(f'{dir_}/season_spans.pkl'); M = pd.read_csv(f'{dir_}/sensitivity.csv')
    s = S[(S.st < d1) & (S.en > d0) & (S.h >= 0.25)].copy()
    moves = json.load(open(f'{dir_}/moves.json')) if os.path.exists(f'{dir_}/moves.json') else {}
    D = diagnose(s, S, M, min_psi)
    sm = project(s, apply_moves(s, moves), M) if moves else None
    PROJ = sm.groupby('v').psi2.median().to_dict() if moves else {}
    norm = TwoSlopeNorm(vmin=5, vcenter=min_psi, vmax=32); cmap = pressure_cmap()

    # typical window per valve: median first start, median run length, days/week
    nweeks = max((pd.Timestamp(d1) - pd.Timestamp(d0)).days / 7, 1)
    def window(g):
        first = g.groupby(g.st.dt.normalize()).st.min()
        return pd.Series(dict(start=(first.dt.hour * 60 + first.dt.minute).median() / 60, dur=g.h.median(),
                              perweek=first.size / nweeks))
    win = s.groupby('v').apply(window).reset_index()
    D = D.drop(columns=['start'], errors='ignore').merge(win, on='v', how='left')

    pumps_moved = [P for P in sorted(D.P.unique()) if D[(D.P == P) & D.name.isin(list(moves))].size]
    # ---- overlap changes (SCHEDULE valves that can't simply be moved)
    ovl = []
    for r in D[(D.diagnosis == 'SCHEDULE') & ~D.name.isin(list(moves))].itertuples():
        g = s[(s.v == r.v) & (s.psi < r.min)]; o = s[(s.P == r.P) & (s.v != r.v)]; cnt = {}
        for x in g.itertuples():
            for nm_ in o[(o.st < x.en) & (o.en > x.st)].name.unique(): cnt[nm_] = cnt.get(nm_, 0) + 1
        top = sorted(cnt.items(), key=lambda t: -t[1])[:2]
        ovl.append(dict(P=r.P, name=r.name, min=r.min, alone=r.psi_alone, med=r.median_psi, low_alone=r.low_alone,
                        low_shared=r.low_shared, partners=[(k, c / max(len(g), 1)) for k, c in top]))
    n_changes = len(pumps_moved) + len(ovl)
    # ---- the other actions (short list)
    acts = []
    for r in D[D.diagnosis == 'BLOCK'].sort_values('median_psi').itertuples():
        acts.append(('FIELD CHECK', DX['BLOCK'], r.name, f'{r.median_psi:.0f} PSI, below its {r.min:g} PSI minimum on {r.share_low*100:.0f}% of runs at any load — regulator, filter, laterals, sensor'))
    for ep, de in D[D.diagnosis == 'EPISODE'].groupby('episode'):
        acts.append(('INVESTIGATE', DX['EPISODE'], ', '.join(de.name), f'low only {ep}, then recovered — what was repaired or changed then?'))
    de = D[D.diagnosis == 'SETPOINT']
    if len(de): acts.append(('REVIEW', DX['SETPOINT'], ', '.join(de.name), 'sits just under the minimum — regulator set ≈ threshold'))
    de = D[D.diagnosis == 'MIXED']
    if len(de): acts.append(('WATCH', DX['MIXED'], ', '.join(de.name), 'low on some runs, no clear pattern'))
    acts += (plant_acts if plant_acts is not None else _plant_acts(dir_, d0, d1, D))

    # ---- layout
    W = 15; HEAD = 1.35
    card_h = {P: 1.4 + 0.42 * (D.P == P).sum() + 1.35 for P in pumps_moved}
    H = HEAD + 0.35 + sum(card_h.values()) + 0.35 * len(pumps_moved) + 1.75 * len(ovl) + (0.9 if not n_changes else 0) + 0.7 + 0.42 * len(acts) + 0.8
    fig = plt.figure(figsize=(W, H)); fy = lambda i: 1 - i / H
    fig.add_artist(Rectangle((0, fy(HEAD)), 1, HEAD / H, transform=fig.transFigure, color=PT['ink'], zorder=-1))
    fig.text(.03, fy(.38), '—  IRRIGATION SHIFT REVIEW', family=MONO, fontsize=10, color=PT['bright'], va='center')
    fig.text(.03, fy(.78), '‎' + title, fontsize=22, color=PT['bone'], fontweight='semibold', va='center')
    fig.text(.03, fy(1.1), f'{pd.Timestamp(d0):%d %b} – {pd.Timestamp(d1)-pd.Timedelta("1D"):%d %b %Y}  ·  '
             + (f'{n_changes} shift change{"s" if n_changes>1 else ""} suggested' if n_changes else 'no shift change needed')
             + f'  ·  {len(acts)} other action{"s" if len(acts)!=1 else ""}', fontsize=11, color=PT['bone'], alpha=.75, va='center')
    y = HEAD + .35
    L, R = .05, .955
    for P in pumps_moved:
        hgt = card_h[P]; dv = D[D.P == P].sort_values('start').reset_index(drop=True)
        mv = dv[dv.name.isin(list(moves))]; a_, b_ = moves[mv.name.iloc[0]]
        fig.add_artist(FancyBboxPatch((.025, fy(y + hgt)), .95, hgt / H, transform=fig.transFigure, boxstyle='round,pad=0,rounding_size=0.008',
                                      fc=PT['card'], ec=PT['leaf'], lw=2, mutation_aspect=W / H, zorder=-0.5))
        fig.add_artist(Rectangle((.025, fy(y + hgt)), .007, hgt / H, transform=fig.transFigure, color=PT['leaf'], zorder=-0.4))
        fig.text(L, fy(y + .35), f'—  SUGGESTED SHIFT CHANGE  ·  {P.upper()}', family=MONO, fontsize=9.5, color=PT['label'], va='center')
        fig.text(L, fy(y + .78), f'Move {" + ".join(mv.name)} from {hhmm(mv.start.median()*60)} to {a_}–{b_}', fontsize=19, fontweight='bold', color=PT['ink'], va='center')
        others = dv[~dv.name.isin(list(moves))]
        loss = max([r.median_psi - PROJ.get(r.v, r.median_psi) for r in others.itertuples()] + [0])
        fig.text(L, fy(y + 1.1), f'Same run length and days. Gets these blocks off the morning set, when {len(others)} other valves share {P}; '
                 + (f'the other valves lose ≤ {loss:.1f} PSI.' if loss >= .5 else 'the other valves keep their pressure.'), fontsize=10.5, color=PT['muted'], va='center')
        # Gantt: now (grey) vs suggested (green) on a 24 h clock
        n = len(dv); gy0 = y + 1.35; gh = .42 * n
        ax = fig.add_axes([L + .08, fy(gy0 + gh), .52, gh / H]); ax.set_xlim(0, 24); ax.set_ylim(n - .5, -.5)
        for i, r in dv.iterrows():
            moved = r['name'] in moves
            col = cmap(norm(r.median_psi))
            if moved:
                ax.add_patch(Rectangle((r.start, i - .28), r.dur, .56, fc='none', ec=PT['muted'], lw=1, ls=(0, (3, 2)), hatch='////', alpha=.6))
                ns_ = pd.Timedelta(a_ + ':00') / pd.Timedelta('1h'); pp = PROJ.get(r.v, np.nan)
                for x0, x1 in [(ns_, min(ns_ + r.dur, 24))] + ([(0, ns_ + r.dur - 24)] if ns_ + r.dur > 24 else []):
                    ax.add_patch(FancyBboxPatch((x0, i - .3), x1 - x0, .6, boxstyle='round,pad=0,rounding_size=.15', fc=cmap(norm(pp)), ec=PT['leaf'], lw=2.2, mutation_aspect=.3))
                ax.add_patch(FancyArrowPatch((r.start - .1, i), (ns_ + r.dur + .15, i), connectionstyle='arc3,rad=.35', arrowstyle='-|>', mutation_scale=12, color=PT['leaf'], lw=1.4))
                ax.text(ns_ + .2, i, f'{pp:.0f} PSI', fontsize=9, fontweight='bold', color=PT['ink'], va='center')
            else:
                ax.add_patch(Rectangle((r.start, i - .28), r.dur, .56, fc=col, ec='none', alpha=.85))
            ax.text(r.start + r.dur + .2 if not moved else r.start + r.dur + .2, i, '' if moved else f'{r.median_psi:.0f}', fontsize=8, color=PT['muted'], va='center')
        ax.set_yticks(range(n)); ax.set_yticklabels(dv.name, fontsize=10, fontweight='semibold')
        for t, r in zip(ax.get_yticklabels(), dv.itertuples()):
            if r.name in moves: t.set_color(PT['deep'])
        ax.set_xticks(range(0, 25, 3)); ax.set_xticklabels([f'{x:02d}:00' for x in range(0, 25, 3)], family=MONO, fontsize=8)
        ax.grid(axis='x', color=PT['line']); ax.set_axisbelow(True); ax.tick_params(length=0)
        for sp in ['top', 'right', 'left']: ax.spines[sp].set_visible(False)
        ax.add_patch(Rectangle((-1, -1), 0, 0, fc='none', ec=PT['muted'], hatch='////', label='now'))
        ax.add_patch(Rectangle((-1, -1), 0, 0, fc=PT['paper'], ec=PT['leaf'], lw=2, label='suggested'))
        ax.legend(loc='upper right', fontsize=8.5, frameon=False, ncol=2, title='bar colour = median PSI (red = below minimum)', title_fontsize=8)
        # before → after numbers
        bx = .67; by = gy0 + .1
        fig.text(bx, fig_y := fy(gy0 - .05), 'PRESSURE AT THE VALVE  (median PSI)', family=MONO, fontsize=8.5, color=PT['muted'], va='center')
        for j, r in enumerate(mv.itertuples()):
            yy = fy(by + .55 + j * .75); pp = PROJ.get(r.v, np.nan)
            fig.text(bx, yy, r.name, fontsize=13, fontweight='bold', color=PT['ink'], va='center')
            fig.text(bx + .07, yy, f'{r.median_psi:.0f}', fontsize=22, fontweight='bold', color=DX['BLOCK'] if r.median_psi < r.min else PT['ink'], va='center')
            fig.text(bx + .115, yy, '→', fontsize=20, color=PT['muted'], va='center')
            fig.text(bx + .145, yy, f'{pp:.0f}', fontsize=22, fontweight='bold', color=PT['leaf'] if pp >= r.min else PT['amber'], va='center')
            note = 'reaches the minimum' if pp >= r.min > r.median_psi else ('still low — also field-check' if pp < r.min else 'more margin')
            fig.text(bx + .19, yy, f'min {r.min:g}\n{note}', fontsize=8.5, color=PT['muted'], va='center', linespacing=1.3)
        # how to do it
        hy = gy0 + gh + .55
        fig.text(L, fy(hy), 'HOW', family=MONO, fontsize=8.5, color=PT['label'], va='center')
        fig.text(L + .045, fy(hy), f'In the controller, change the start of {" and ".join(mv.name)} to {a_} on the same days; keep the run length. '
                 'Check the pressure on the first two nights in Phytoweb (valve pressure graph).', fontsize=10, color=PT['ink'], va='center')
        fig.text(L, fy(hy + .38), 'NOTE', family=MONO, fontsize=8.5, color=PT['label'], va='center')
        fig.text(L + .045, fy(hy + .38), 'Projected pressure comes from how each valve\'s pressure changed with the load on its pump over the last weeks — a trial week confirms it.',
                 fontsize=9, color=PT['muted'], va='center')
        y += hgt + .35
    for o in ovl:
        hgt = 1.4
        fig.add_artist(FancyBboxPatch((.025, fy(y + hgt)), .95, hgt / H, transform=fig.transFigure, boxstyle='round,pad=0,rounding_size=0.008',
                                      fc=PT['card'], ec=PT['leaf'], lw=2.2, mutation_aspect=W / H, zorder=-0.5))
        fig.add_artist(Rectangle((.025, fy(y + hgt)), .006, hgt / H, transform=fig.transFigure, color=PT['leaf'], zorder=-0.4))
        fig.text(L, fy(y + .3), f'—  SUGGESTED SHIFT CHANGE  ·  {o["P"]}'.upper(), family=MONO, fontsize=9.5, color=PT['label'], va='center')
        who = ' + '.join(k for k, _ in o['partners']) or 'the other valves on its line'
        fig.text(L, fy(y + .72), '‎' + f'Don\'t run {o["name"]}‎ at the same time as {who}‎', fontsize=19, fontweight='semibold', color=PT['ink'], va='center')
        part = '  ·  '.join(f'{k}‎ overlaps {c*100:.0f}% of its low runs' for k, c in o['partners'])
        fig.text(L, fy(y + 1.08), '‎' + f'Alone it gets {o["alone"]:.0f} PSI ({o["low_alone"]*100:.0f}% of runs low); sharing the line it drops to {o["low_shared"]*100:.0f}% low.  {part}',
                 fontsize=10.5, color=PT['muted'], va='center')
        fig.text(.80, fy(y + .55), 'PRESSURE (median PSI)', family=MONO, fontsize=8.5, color=PT['muted'], va='center')
        fig.text(.80, fy(y + .98), f'{o["med"]:.0f}', fontsize=26, fontweight='semibold', color=PT['critical'] if o['med'] < o['min'] else PT['ink'], va='center')
        fig.text(.835, fy(y + .98), '→', fontsize=20, color=PT['muted'], va='center')
        fig.text(.86, fy(y + .98), f'{o["alone"]:.0f}', fontsize=26, fontweight='semibold', color=PT['leaf'] if o['alone'] >= o['min'] else PT['amber'], va='center')
        fig.text(.895, fy(y + .98), f'min {o["min"]:g}\nwhen run alone', fontsize=8.5, color=PT['muted'], va='center')
        y += hgt + .35
    if not n_changes:
        fig.add_artist(FancyBboxPatch((.025, fy(y + .7)), .95, .7 / H, transform=fig.transFigure, boxstyle='round,pad=0,rounding_size=0.008', fc=PT['card'], ec=PT['line'], mutation_aspect=W / H))
        msg = ('No shift change needed — every valve held its minimum pressure in this period.' if not acts
               else 'No shift change suggested — the low readings are not explained by how many valves run together.')
        fig.text(L, fy(y + .35), msg, fontsize=14, fontweight='semibold', color=PT['ink'], va='center')
        y += 1.05
    # other actions
    if acts:
        fig.text(L - .02, fy(y + .25), '—  OTHER ACTIONS', family=MONO, fontsize=9.5, color=PT['label'], va='center'); y += .6
    for tag, c, who, why in acts:
        fig.text(L - .02, fy(y), tag, family=MONO, fontsize=8, color='white', va='center', bbox=dict(boxstyle='round,pad=.35,rounding_size=.8', fc=c, ec=PT['bone'] if tag == 'INVESTIGATE' else 'none'))
        fig.text(L + .1, fy(y), '‎' + who, fontsize=11, fontweight='semibold', color=PT['ink'], va='center')
        fig.text(L + .27, fy(y), '‎' + why, fontsize=9.5, color=PT['muted'], va='center')
        y += .42
    fig.text(L - .02, fy(H - .3), 'Detailed pressure, weekly schedule and plant & soil pages follow.', fontsize=9, color=PT['muted'], va='center')
    out = f'{dir_}/area{area}_page1.png'; fig.savefig(out, dpi=dpi); plt.close(fig); return out

# COMMAND ----------

import types
from PIL import Image

def build_report(dir_,d0,d1,title,area,moves=None,min_psi=14.5,global_min=False,max_rows=30):
    a=types.SimpleNamespace(dir=dir_,d0=d0,d1=d1,title=title,area=str(area),moves=moves,min=min_psi,global_min=global_min,max_rows=max_rows)
    overlay(a)                                             # area{ID}_pressure_report.png + area{ID}_diagnosis.csv
    base=f'{dir_}/area{area}'
    has_plant=os.path.exists(f'{dir_}/plant/pc.pkl')
    if has_plant: render_plant(dir_,d0,d1,title,area=area,embed=True)
    top=Image.open(base+'_pressure_report.png').convert('RGB')
    FOOT=int(round(1.25*130))                                # footer band of the pressure report (px)
    parts=[top.crop((0,0,top.width,top.height-FOOT-3))]
    if has_plant:
        sec=Image.open(base+'_plant_soil_response_section.png').convert('RGB')
        if sec.width!=top.width: sec=sec.resize((top.width,int(sec.height*top.width/sec.width)))
        parts.append(sec)
    parts.append(top.crop((0,top.height-FOOT+2,top.width,top.height)))
    out=Image.new('RGB',(top.width,sum(x.height for x in parts)),(244,241,231)); y=0
    for x in parts: out.paste(x,(0,y)); y+=x.height
    # page 1 = the decision, rendered at the same pixel width as the detail pages
    p1=Image.open(page1(dir_,d0,d1,title.split(' — ')[0],area,min_psi=min_psi,dpi=130*out.width/(15*130))).convert('RGB')
    if p1.width!=out.width: p1=p1.resize((out.width,int(p1.height*out.width/p1.width)))
    p1.save(base+'_page1.png')
    full=Image.new('RGB',(out.width,p1.height+out.height),(244,241,231)); full.paste(p1,(0,0)); full.paste(out,(0,p1.height))
    full.save(base+'_report.png')
    p1.save(base+'_report.pdf',save_all=True,append_images=[out],resolution=130,quality=85)   # PDF: page 1 + details
    print('saved',base+'_report.png/.pdf',full.size)
    return dict(png=base+'_report.png',pdf=base+'_report.pdf',page1=base+'_page1.png',diagnosis=base+'_diagnosis.csv',
                plant=(base+'_plant_soil_response_section.csv') if has_plant else None)

# COMMAND ----------

import os, sys, re, json, types, base64, io, datetime as dt
import pandas as pd, numpy as np

AREA = int(dbutils.widgets.get("area_id").strip() or 0)
assert AREA > 0, "Fill '1 · Area ID' at the top of the notebook."
ENV = dbutils.widgets.get("environment")
DRY_RUN = dbutils.widgets.get("dry_run").strip().lower() not in ("false", "0", "no")
WEEKS = int(dbutils.widgets.get("weeks"))
MIN_PSI = float(dbutils.widgets.get("min_psi") or 14.5)
_end = dbutils.widgets.get("end_date").strip()
D1 = (pd.Timestamp(_end) if _end else pd.Timestamp.today().normalize())          # exclusive end
D0 = D1 - pd.Timedelta(weeks=WEEKS)
RAW0 = D1 - pd.Timedelta(days=21)                                                # 10-min pressure for pump grouping
d0s, d1s, raw0s = D0.strftime("%Y-%m-%d"), D1.strftime("%Y-%m-%d"), RAW0.strftime("%Y-%m-%d")


RUN_DIR = f"/tmp/irrigation_pressure/area{AREA}"
os.makedirs(RUN_DIR, exist_ok=True)
print(f"area {AREA} · {d0s} → {d1s} ({WEEKS} weeks) · env={ENV} · dry_run={DRY_RUN}")

def q(sql):
    return spark.sql(sql).toPandas()

# COMMAND ----------

area = q(f"SELECT area_name, area_timezone FROM prod.gold.gold_dim_phytechdb_areas WHERE area_id={AREA}")
assert len(area), f"Area {AREA} not found"
AREA_NAME = area.area_name.iloc[0]
SYSTEMS = q(f"""SELECT DISTINCT irrigation_system_id s FROM prod.gold.gold_fact_phytechdb_irrigation_spans
                WHERE area_id={AREA} AND date BETWEEN '{d0s}' AND '{d1s}'""").s.astype(int).tolist()
assert SYSTEMS, f"No irrigation spans for area {AREA} between {d0s} and {d1s}"
COMPANIES = q(f"""SELECT DISTINCT company_id c FROM prod.gold.gold_fact_phytechdb_project_calculations
                  WHERE area_id={AREA} AND date BETWEEN '{d0s}' AND '{d1s}' AND company_id > 0""").c.astype(int).tolist()
SYS_SQL = ",".join(map(str, SYSTEMS)); CO_SQL = ",".join(map(str, COMPANIES)) or "-1"
ME = spark.sql("SELECT current_user()").first()[0]
print(AREA_NAME, "· systems", SYSTEMS, "· companies", COMPANIES, "· me", ME)

# COMMAND ----------

rec = q(f"""
WITH company_users AS (
  SELECT u.user_full_name name, lower(u.user_email) email, 'Grower' grp FROM prod.gold.gold_dim_phytechdb_users u
  WHERE u.company_id IN ({CO_SQL}) AND lower(u.user_email) NOT RLIKE '@phytech(-usa|-il)?\\\\.com' AND u.user_role NOT IN ('-9999')
  UNION
  SELECT u.user_full_name, lower(u.user_email), 'Grower' FROM prod.gold.gold_factless_users_areas ua
  JOIN prod.gold.gold_dim_phytechdb_users u ON u.user_id = ua.user_id
  WHERE ua.area_id = {AREA} AND u.user_role = 'client' AND lower(u.user_email) NOT RLIKE '@phytech(-usa|-il)?\\\\.com'),
csm AS (
  SELECT c.csm_name name, lower(c.csm_email) email, 'Phytech CSM' grp FROM prod.gold.gold_factless_company_csm cc
  JOIN prod.gold.gold_dim_phytechdb_csms c ON c.csm_id = cc.csm_id WHERE cc.company_id IN ({CO_SQL}))
SELECT name, email, grp FROM company_users UNION SELECT name, email, grp FROM csm""")
# only existing Phytoweb users can receive a published report
users = q("SELECT lower(user_email) email, max(user_full_name) name FROM prod.gold.gold_dim_phytechdb_users GROUP BY 1")
_me_name = users.set_index("email").name.get(ME.lower(), ME.split("@")[0])
me = pd.DataFrame([dict(name=_me_name, email=ME.lower(), grp="Me")])
rec = pd.concat([me, rec]).drop_duplicates("email")
missing = rec[~rec.email.isin(users.email)]
if len(missing): print("not Phytoweb users (left out):", ", ".join(missing.email))
rec = rec[rec.email.isin(users.email)].copy()
rec["label"] = rec.apply(lambda r: re.sub(r"[,]", " ", f"{r.grp} · {r['name']} · {r.email}"), axis=1)
rec["o"] = rec.grp.map({"Me": 0, "Phytech CSM": 1, "Grower": 2}); rec = rec.sort_values(["o", "name"])
LABEL2EMAIL = dict(zip(rec.label, rec.email))
display(rec[["grp", "name", "email"]])

# COMMAND ----------

_state = f"{RUN_DIR}/../recipients_area.txt"
_prev = open(_state).read().strip() if os.path.exists(_state) else ""
if _prev != str(AREA):
    try:
        dbutils.widgets.remove("recipients")     # a widget cannot be removed and re-created in the same cell
    except Exception:
        pass
open(_state, "w").write(str(AREA))

# COMMAND ----------

_choices = rec.label.tolist()
_default = rec.label.iloc[0]                          # you, by default
dbutils.widgets.multiselect("recipients", _default, _choices, "7 · Recipients")
_sel = [x for x in dbutils.widgets.get("recipients").split(",") if x]
RECIPIENTS = [LABEL2EMAIL[x] for x in _sel if x in LABEL2EMAIL]

# emails typed by hand in '8 · Add emails' (on top of the ticked ones) — must be existing Phytoweb users
_extra = [e.strip().lower() for e in re.split(r"[,;\s]+", dbutils.widgets.get("extra_recipients")) if e.strip()]
_bad_format = [e for e in _extra if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e)]
_not_users = [e for e in _extra if e not in _bad_format and e not in set(users.email)]
if _bad_format: print("not valid emails (ignored):", ", ".join(_bad_format))
if _not_users: print("not Phytoweb users (ignored — create them via support@phytech.com first):", ", ".join(_not_users))
RECIPIENTS += [e for e in _extra if e not in _bad_format and e not in _not_users and e not in RECIPIENTS]
print("recipients:", RECIPIENTS)

# COMMAND ----------

VALVE_IDS = f"""SELECT DISTINCT valve_id FROM prod.gold.gold_fact_phytechdb_irrigation_spans
                WHERE area_id={AREA} AND date BETWEEN '{d0s}' AND '{d1s}'"""
vm = q(f"""SELECT c.id v, c.name, c.irrigation_system_type typ, ROUND(c.size_of_bounds_in_square_meters/10000,2) ha,
                  ROUND(c.irrigation_flow_rate_factor,2) mmh, ROUND(c.pressure_lower_threshold_psi,1) lo,
                  c.plot_id, c.master_pump_id mp, c.main_line_ids ml
           FROM prod.silver.silver_phytechdb_irrigation_components c WHERE c.id IN ({VALVE_IDS})""")
spans = q(f"""SELECT valve_id v, start_timestamp_local st, end_timestamp_local en,
                     CAST(span_psi AS DOUBLE) psi, span_duration h
              FROM prod.gold.gold_fact_phytechdb_irrigation_spans
              WHERE area_id={AREA} AND date BETWEEN date_sub('{d0s}',1) AND '{d1s}'""")
raw = q(f"""SELECT component_id v, timestamp_local t, ROUND(CAST(pressure AS DOUBLE),0) kpa
            FROM prod.gold.gold_fact_phytechdb_irrigation_measurements
            WHERE irrigation_system_id IN ({SYS_SQL}) AND component_id IN ({VALVE_IDS})
              AND date BETWEEN '{raw0s}' AND '{d1s}' AND sensor_type_id IN (123,190,191)
              AND CAST(pressure AS DOUBLE) > 20 AND MINUTE(timestamp_local) % 10 < 5""")
topo = q(f"""SELECT id, name, type FROM prod.silver.silver_phytechdb_irrigation_components
             WHERE irrigation_system_id IN ({SYS_SQL}) AND type <> 'FieldValve' AND deleted_at IS NULL""")
pc = q(f"""SELECT date, project_id, plot_id, mds, growth, growth_reference gref, plant_status ps, ET_sum et
           FROM prod.gold.gold_fact_phytechdb_project_calculations
           WHERE area_id={AREA} AND date BETWEEN '{d0s}' AND '{d1s}'""")
soil = q(f"""SELECT plot_id, sensor_id, sensor_type_id stp, ROUND(depth_cm,1) d, date_trunc('HOUR', timestamp_local) t,
                    AVG(moisture) m, AVG(CASE WHEN moisture IS NULL THEN raw_value END) r
             FROM prod.gold.gold_fact_phytechdb_soil_measurements
             WHERE area_id={AREA} AND date BETWEEN '{d0s}' AND '{d1s}' AND depth_cm BETWEEN 40 AND 55
             GROUP BY ALL""")
print(f"valves {len(vm)} · spans {len(spans)} · 10-min pressure {len(raw)} · projects {pc.project_id.nunique()} · soil series {soil.groupby(['sensor_id','d']).ngroups}")

# COMMAND ----------

ns = types.SimpleNamespace
build_frames(RUN_DIR, vm[["v", "name", "typ", "ha", "mmh", "lo"]], spans, raw)

# pump / mainline groups from the Phytech configuration when it maps (almost) every valve; otherwise infer from pressure
comp_name = dict(zip(topo.id.astype(int), topo.name))
def _group(r):
    if pd.notna(r.mp) and int(r.mp) in comp_name: return comp_name[int(r.mp)]
    ml = list(r.ml) if r.ml is not None else []
    return comp_name.get(int(ml[0])) if len(ml) == 1 and int(ml[0]) in comp_name else None
vm["group"] = vm.apply(_group, axis=1)
CONFIG = None
if vm.group.notna().mean() >= 0.8 and vm.group.nunique() >= 1:
    CONFIG = f"{RUN_DIR}/pumps.csv"
    vm.assign(pump=vm.group.fillna("Unassigned"))[["v", "pump"]].to_csv(CONFIG, index=False)
print("pump groups:", "from configuration" if CONFIG else "inferred from pressure")
pumps(ns(dir=RUN_DIR, config=CONFIG, rlink=0.6))
prep(ns(dir=RUN_DIR))
suggest(ns(dir=RUN_DIR, d0=d0s, d1=d1s, min=MIN_PSI, global_min=False))
MOVES = f"{RUN_DIR}/moves.json"
MOVES = MOVES if json.load(open(MOVES)) else None

# COMMAND ----------

if len(pc) and vm.plot_id.notna().any():
    save_inputs(RUN_DIR, vm[["name", "v", "plot_id"]].dropna(), pc, soil)
os.environ.setdefault("PT_FONT_DIR", "/tmp/phytech_fonts")
TITLE = f"{AREA_NAME} · Area {AREA} — pressure, water depth & tree response"
OUT = build_report(RUN_DIR, d0s, d1s, TITLE, AREA, moves=MOVES, min_psi=MIN_PSI)
diag = pd.read_csv(OUT["diagnosis"])
display(diag[["name", "P", "min", "median_psi", "share_low", "weeks_low", "diagnosis", "episode"]])

# COMMAND ----------

from PIL import Image
LIMIT = 8 * 1024 * 1024
img = Image.open(OUT["page1"]).convert("RGB")          # body = simplified page only; details go in the PDF
pdf_bytes = open(OUT["pdf"], "rb").read()
csv_bytes = open(OUT["diagnosis"], "rb").read()
for width, quality in [(2470, 82), (1900, 80), (1600, 75), (1300, 72)]:          # shrink until it fits 8 MB
    im = img if width >= img.width else img.resize((width, int(img.height * width / img.width)))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode()
    if len(b64) + len(pdf_bytes) + len(csv_bytes) + 20000 < 0.95 * LIMIT: break
period = f"{D0:%d %b} – {(D1 - pd.Timedelta(days=1)):%d %b %Y}"
SUBJECT = f"Irrigation pressure & shift review · {AREA_NAME} · {period}"
BODY_HTML = f"""
<div style="font-family:Arial,Helvetica,sans-serif;color:#0E1A14;max-width:1240px">
  <p style="font-size:15px;margin:0 0 6px">Irrigation pressure &amp; shift review for <b>{AREA_NAME}</b>, {period}.</p>
  <p style="font-size:13px;color:#555;margin:0 0 14px">Below are the <b>suggested shift changes</b> and other actions. The full report (detailed pressure, weekly schedule and plant &amp; soil) is in the attached PDF, with the per-valve table as a CSV.</p>
  <img src="data:image/jpeg;base64,{b64}" alt="Suggested irrigation shift changes for {AREA_NAME}" style="width:100%;max-width:1240px;height:auto;border:0"/>
</div>"""
slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{AREA_NAME}_area{AREA}").strip("_") or f"area{AREA}"
ATTACHMENTS = [(f"{slug}_pressure_report.pdf", pdf_bytes, "application/pdf"),
               (f"{slug}_valves.csv", csv_bytes, "text/csv")]
total = len(BODY_HTML.encode()) + sum(len(a[1]) for a in ATTACHMENTS)
print(f"body {len(BODY_HTML)/1e6:.1f} MB (image {im.width}px q{quality}) · attachments {sum(len(a[1]) for a in ATTACHMENTS)/1e6:.1f} MB · total {total/1e6:.1f} MB of 8 MB")
assert total < LIMIT, "report too large for the 8 MB limit"
displayHTML(BODY_HTML)

# COMMAND ----------

sys.path.append("/Workspace/Shared/report_publisher")
from publisher import publish_report

assert RECIPIENTS, "Tick at least one recipient in '7 · Recipients'"
if ENV == "prod" and not DRY_RUN:
    print("PROD publish → real recipients:", RECIPIENTS)
result = publish_report(
    title=SUBJECT,
    body_html=BODY_HTML,
    recipients=RECIPIENTS,           # all checked against Phytoweb users above
    attachments=ATTACHMENTS,         # required: at least one file
    env=ENV,
    dry_run=DRY_RUN,
)
print(result)
