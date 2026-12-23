import json, numpy as np, pandas as pd, glob, os
_P=json.load(open("_params.json"))

F_MEAS="meas.json"
F_OVL ="ovl.json"
F_FC  ="fc.json"
F_DLY ="dly.json"

def load(fp):
    d=json.load(open(fp)); cols=[c["name"] for c in d["manifest"]["schema"]["columns"]]
    cell=lambda v: v["str"] if "str" in v else None
    return pd.DataFrame([[cell(v) for v in r["values"]] for r in d["result"]["data_typed_array"]], columns=cols)

meas=load(F_MEAS); ovl=load(F_OVL); fc=load(F_FC); dly=load(F_DLY)
for df in (meas,ovl,fc,dly):
    df["area_id"]=df["area_id"].astype(int)
    if "calc_hour" in df: df["calc_hour"]=df["calc_hour"].astype(int)
for c in ["t_air_c","rh_pct","rain_mm"]: meas[c]=pd.to_numeric(meas[c],errors="coerce")
for c in ["davis_rh","ibm_rh"]: ovl[c]=pd.to_numeric(ovl[c],errors="coerce")
for c in ["rh","rain","cloud","wind"]: fc[c]=pd.to_numeric(fc[c],errors="coerce")
for c in ["tmax","tmin"]: dly[c]=pd.to_numeric(dly[c],errors="coerce")
print("rows:",dict(meas=len(meas),ovl=len(ovl),fc=len(fc),dly=len(dly)))
# per-block weather source: ATH (Phytech canopy T+RH) used where the full pair exists this season, else Davis station.
# Fractions are the season-long share of hours with an ATH T+RH pair (from the coverage query).
ATH_FRAC={int(k):float(v) for k,v in _P["ath_frac"].items()}
print("ATH-sourced blocks:",ATH_FRAC)

FARMS={5804:("Select Carina dam 2b",2666,"Australia/Melbourne"),5805:("Select Lake Powell",2667,"Australia/Melbourne"),
5906:("Amaretto Lake Powell",2771,"Australia/Melbourne"),6116:("Select Hansen",70747,"Australia/Adelaide"),
6133:("Select Belvedere",70702,"Australia/Sydney"),7095:("Select Egan Road",3530,"Australia/Sydney"),
7100:("Select Mooral",3533,"Australia/Sydney"),7148:("Select Jubilee",3570,"Australia/Adelaide"),
7678:("Select Kyndalyn Park",3824,"Australia/Melbourne"),7679:("Select Boundary Bend",3825,"Australia/Melbourne"),
7680:("Select Bunargool",3826,"Australia/Sydney"),7681:("Select Mountview",3827,"Australia/Sydney"),
7798:("Select Wemen 1",3895,"Australia/Melbourne"),7855:("Mullroo farm 7",3917,"Australia/Melbourne"),
8056:("Select Carina dam 1",3988,"Australia/Melbourne"),8057:("Select Carina dam 2a",3989,"Australia/Melbourne"),
9114:("Amaretto Noraleigh",4646,"Australia/Sydney"),11991:("Select Yilgah dam 2",70695,"Australia/Sydney"),
11992:("Select Belvedere -PD",70703,"Australia/Sydney"),12003:("Select Allinga",70688,"Australia/Adelaide"),
13491:("Select Yilgah dam 1",70698,"Australia/Sydney")}

A,B=17.62,243.12; RW=2.54; ON,HOLD=1.8,2.2; ON_DEW,HOLD_DEW=3.5,4.0; RISK=6; MARGIN=3.0
MEAS_START=pd.Timestamp(_P["measured_start"]+" 00:00:00"); MEAS_END=pd.Timestamp(_P["measured_end"]+" 23:00:00")
def dewpt(T,RH): RH=np.clip(RH,0.1,100.0); g=np.log(RH/100.0)+A*T/(B+T); return B*g/(A-g)
def runs_peak(wet):
    best=cur=0
    for w in wet: cur=cur+1 if w else 0; best=max(best,cur)
    return int(best)

# ---- global holdout skill for the index paragraph ----
o=ovl.dropna(subset=["davis_rh","ibm_rh"]).copy()
o["ts"]=pd.to_datetime(o["calc_date"])+pd.to_timedelta(o["calc_hour"],unit="h")
o=o.sort_values("ts")
def build_qm(df):
    t={}
    for h,g in df.groupby("calc_hour"):
        if len(g)>=5: t[h]=(np.sort(g.ibm_rh.values),np.sort(g.davis_rh.values))
    return t
def apply_qm(x,h,t):
    if h not in t or np.isnan(x): return x
    ib,dv=t[h]; q=np.interp(x,ib,np.linspace(0,1,len(ib)))
    return float(np.clip(np.interp(q,np.linspace(0,1,len(dv)),dv),0,100))
cut=int(len(o)*0.75); tr,te=o.iloc[:cut],o.iloc[cut:]
qmg=build_qm(tr); te=te.copy(); te["ibm_corr"]=[apply_qm(r.ibm_rh,r.calc_hour,qmg) for r in te.itertuples()]
rmse=lambda a,b:float(np.sqrt(np.mean((a-b)**2))); bias=lambda a,b:float(np.mean(a-b))
SKILL=dict(raw_rmse=round(rmse(te.ibm_rh,te.davis_rh),1),corr_rmse=round(rmse(te["ibm_corr"],te.davis_rh),1),
           raw_bias=round(bias(te.ibm_rh,te.davis_rh),1),corr_bias=round(bias(te["ibm_corr"],te.davis_rh),1),n=len(te))
print("GLOBAL skill:",SKILL)

out={}; overview=[]
for aid,(farm,stn,tz) in FARMS.items():
    # ---------- measured last week ----------
    m=meas[meas.area_id==aid].copy()
    rec={}
    if len(m):
        m["ts"]=pd.to_datetime(m.calc_date)+pd.to_timedelta(m.calc_hour,unit="h")
        m=m.sort_values("ts"); last=min(m.ts.max(),MEAS_END)
        grid=pd.date_range(MEAS_START,last,freq="h"); m=m.set_index("ts").reindex(grid)
        Tm=m.t_air_c.values; RHm=m.rh_pct.values; rn=m.rain_mm.values
        val=~np.isnan(Tm)&~np.isnan(RHm)&~np.isnan(rn); vold=~np.isnan(RHm)&~np.isnan(rn)
        td=np.full(len(grid),np.nan); td[val]=dewpt(Tm[val],RHm[val]); dpd=Tm-td
        wet=np.zeros(len(grid),bool); st=False
        for i in range(len(grid)):
            if not val[i]: st=False; continue
            if rn[i]>=RW: st=True
            elif st: st=dpd[i]<=HOLD
            else: st=dpd[i]<=ON
            wet[i]=st
        mdf=pd.DataFrame({"date":[d.date().isoformat() for d in grid],"hour":grid.hour,
            "wet":wet,"rain":rn,"valid":val,"rh":RHm,"dpd":dpd})
        md=[]
        for dt,g in mdf.groupby("date"):
            md.append(dict(date=dt,wet_total=int(g.wet.sum()),
                rain_mm=round(float(np.nansum(g.rain)),1),peak=runs_peak(g.sort_values("hour").wet.values),
                valid=int(g.valid.sum()),expected=int(len(g))))
        rec["measured_daily"]=md
        rec["m_wet"]=int(mdf.wet.sum()); rec["m_peak"]=runs_peak(mdf.wet.values)
        rec["m_rain"]=round(float(np.nansum(mdf.rain)),1)
        rec["m_valid"]=int(mdf.valid.sum()); rec["m_expected"]=int(len(mdf))
        # hourly for optional detail
        rec["measured_hourly"]=[dict(date=r.date,hour=int(r.hour),rh=(None if np.isnan(r.rh) else round(float(r.rh))),
            dpd=(None if np.isnan(r.dpd) else round(float(r.dpd),1)),wet=bool(r.wet)) for r in mdf.itertuples()]
    else:
        rec["measured_daily"]=[]; rec["m_wet"]=rec["m_peak"]=rec["m_valid"]=rec["m_expected"]=0; rec["m_rain"]=0.0; rec["measured_hourly"]=[]

    # ---------- per-farm QM ----------
    oa=o[o.area_id==aid]
    qm=build_qm(oa) if len(oa)>50 else qmg
    night_bias=None
    if len(oa):
        nb=oa[(oa.calc_hour>=19)|(oa.calc_hour<=6)]
        if len(nb): night_bias=round(float((nb.davis_rh-nb.ibm_rh).mean()),0)

    # ---------- forecast coming week ----------
    f=fc[fc.area_id==aid].copy()
    dd=dly[dly.area_id==aid]
    tmap={r.calc_date:(r.tmin,r.tmax) for r in dd.itertuples()}
    if len(f):
        f=f.sort_values(["calc_date","calc_hour"]).reset_index(drop=True)
        f["t"]=np.nan
        for dt,g in f.groupby("calc_date"):
            if dt in tmap and not any(np.isnan(tmap[dt])):
                tmin,tmax=tmap[dt]; tmean=(tmin+tmax)/2; amp=tmax-tmin
                f.loc[g.index,"t"]=[round(tmean-0.5*amp*np.cos(2*np.pi*(h-5)/24),1) for h in g.calc_hour]
        f["rh_corr"]=[round(apply_qm(r.rh,r.calc_hour,qm),0) if not np.isnan(r.rh) else np.nan for r in f.itertuples()]
        f["dpd_corr"]=np.round(f.t.values-dewpt(f.t.values,f.rh_corr.values),1)
        f["dpd_raw"]=np.round(f.t.values-dewpt(f.t.values,f.rh.values),1)
        f["dew_fav"]=[((h>=19 or h<=6) and (not np.isnan(c)) and c<=40 and (not np.isnan(w)) and w<=15)
                      for h,c,w in zip(f.calc_hour,f.cloud,f.wind)]
        wet=np.zeros(len(f),bool); st=False
        dpdc=f.dpd_corr.values; rnf=f.rain.values; fav=f.dew_fav.values
        for i in range(len(f)):
            if (not np.isnan(rnf[i])) and rnf[i]>=RW: st=True
            else:
                if np.isnan(dpdc[i]): st=False
                else:
                    on=ON_DEW if fav[i] else ON; ho=HOLD_DEW if fav[i] else HOLD
                    st=(dpdc[i]<=ho) if st else (dpdc[i]<=on)
            wet[i]=st
        f["wet"]=wet
        rl=np.zeros(len(f),int); i=0; wv=wet
        while i<len(wv):
            if wv[i]:
                j=i
                while j<len(wv) and wv[j]: j+=1
                rl[i:j]=j-i; i=j
            else: i+=1
        f["run_len"]=rl
        peakby=f.groupby("calc_date")["run_len"].max().to_dict()
        fd=[]
        for dt,g in f.groupby("calc_date"):
            fd.append(dict(date=dt,pred_wet=int(g.wet.sum()),cont_wet_h=int(peakby[dt]),
                min_dpd_corr=(round(float(np.nanmin(g.dpd_corr)),1) if g.dpd_corr.notna().any() else None),
                rh_raw_max=(int(np.nanmax(g.rh)) if g.rh.notna().any() else None),
                rh_corr_max=(int(np.nanmax(g.rh_corr)) if g.rh_corr.notna().any() else None),
                rain_mm=round(float(np.nansum(g.rain)),1),
                tmin=(tmap[dt][0] if dt in tmap else None),tmax=(tmap[dt][1] if dt in tmap else None)))
        rec["forecast_daily"]=fd
        rec["forecast_hourly"]=[dict(date=r.calc_date,hour=int(r.calc_hour),
            dpd_corr=(None if np.isnan(r.dpd_corr) else float(r.dpd_corr)),
            dpd_raw=(None if np.isnan(r.dpd_raw) else float(r.dpd_raw)),
            rh=(None if np.isnan(r.rh) else float(r.rh)),rh_corr=(None if np.isnan(r.rh_corr) else float(r.rh_corr)),
            wet=bool(r.wet),dew_fav=bool(r.dew_fav)) for r in f.itertuples()]
        rec["f_wet"]=int(f.wet.sum()); rec["f_contmax"]=int(max(peakby.values()))
        rec["f_mindpd"]=round(float(np.nanmin(f.dpd_corr)),1) if f.dpd_corr.notna().any() else None
        rec["f_rain"]=round(float(np.nansum(f.rain)),1)
        # risk per day & farm-level
        def daytier(r):
            if r["cont_wet_h"]>=RISK: return "risk"
            if r["cont_wet_h"]>0: return "short"
            if r["min_dpd_corr"] is not None and r["min_dpd_corr"]<=MARGIN: return "marginal"
            return "low"
        tiers=[daytier(r) for r in fd]
        rec["f_risk_days"]=sum(t=="risk" for t in tiers)
        rec["f_marginal_days"]=sum(t in("marginal","short") for t in tiers)
        rec["farm_tier"]=("risk" if "risk" in tiers else ("marginal" if any(t in("marginal","short") for t in tiers) else "low"))
    else:
        rec["forecast_daily"]=[]; rec["forecast_hourly"]=[]; rec["f_wet"]=rec["f_contmax"]=0
        rec["f_mindpd"]=None; rec["f_rain"]=0.0; rec["f_risk_days"]=rec["f_marginal_days"]=0; rec["farm_tier"]="nodata"
    _fr=ATH_FRAC.get(aid,0.0); rec["ath_frac"]=round(_fr,2); rec["wx_source"]=("ATH" if _fr>=0.5 else "Davis")
    rec.update(dict(area_id=aid,farm=farm,station=stn,timezone=tz,night_bias=night_bias))
    out[aid]=rec
    overview.append(dict(area_id=aid,farm=farm,tz=tz,m_wet=rec["m_wet"],m_peak=rec["m_peak"],m_rain=rec["m_rain"],
        m_valid=rec["m_valid"],m_expected=rec["m_expected"],f_wet=rec["f_wet"],f_contmax=rec["f_contmax"],
        f_mindpd=rec["f_mindpd"],f_rain=rec["f_rain"],risk_days=rec["f_risk_days"],marginal_days=rec["f_marginal_days"],
        tier=rec["farm_tier"],night_bias=rec["night_bias"],wx_source=rec["wx_source"],ath_frac=rec["ath_frac"]))

payload=dict(meta=dict(company=_P.get("company","Select Harvests"),measured_start=_P["measured_start"],measured_end=_P["measured_end"],
    forecast_start=_P["forecast_start"],forecast_end=_P["forecast_end"],generated=_P["generated"],skill=SKILL,
    n_farms=len(FARMS)),farms=out,overview=overview)
json.dump(payload,open("all_farms.json","w"))
ov=pd.DataFrame(overview).sort_values("area_id")
print(ov[["area_id","farm","m_wet","m_peak","m_rain","f_wet","f_contmax","f_mindpd","tier","night_bias"]].to_string(index=False))
print("\nwrote all_farms.json  size",os.path.getsize("all_farms.json"))
