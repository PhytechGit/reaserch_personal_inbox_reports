import json, numpy as np, pandas as pd, os
_P=json.load(open("_params.json"))
F="meas.json"
d=json.load(open(F)); cols=[c["name"] for c in d["manifest"]["schema"]["columns"]]
cell=lambda v: v["str"] if "str" in v else None
df=pd.DataFrame([[cell(v) for v in r["values"]] for r in d["result"]["data_typed_array"]],columns=cols)
df["area_id"]=df["area_id"].astype(int); df["calc_hour"]=df["calc_hour"].astype(int)
for c in ["t_air_c","rh_pct","rain_mm"]: df[c]=pd.to_numeric(df[c],errors="coerce")
print("rows",len(df),"areas",df.area_id.nunique(),"dates",df.calc_date.min(),"->",df.calc_date.max())

FARMS={5804:"Select Carina dam 2b",5805:"Select Lake Powell",5906:"Amaretto Lake Powell",6116:"Select Hansen",
6133:"Select Belvedere",7095:"Select Egan Road",7100:"Select Mooral",7148:"Select Jubilee",7678:"Select Kyndalyn Park",
7679:"Select Boundary Bend",7680:"Select Bunargool",7681:"Select Mountview",7798:"Select Wemen 1",7855:"Mullroo farm 7",
8056:"Select Carina dam 1",8057:"Select Carina dam 2a",9114:"Amaretto Noraleigh",11991:"Select Yilgah dam 2",
11992:"Select Belvedere -PD",12003:"Select Allinga",13491:"Select Yilgah dam 1"}
A,B=17.62,243.12; RW=2.54; ON,HOLD=1.8,2.2
SEASON_START=pd.Timestamp(_P["season_start"]+" 00:00:00")
def dewpt(T,RH): RH=np.clip(RH,0.1,100.0); g=np.log(RH/100.0)+A*T/(B+T); return B*g/(A-g)
def peak(wet):
    best=cur=0
    for w in wet: cur=cur+1 if w else 0; best=max(best,cur)
    return int(best)

farms_out={}
for aid,name in FARMS.items():
    g=df[df.area_id==aid].copy()
    if not len(g): farms_out[aid]={"name":name,"daily":[]}; continue
    g["ts"]=pd.to_datetime(g.calc_date)+pd.to_timedelta(g.calc_hour,unit="h")
    g=g.sort_values("ts"); last=g.ts.max()
    grid=pd.date_range(SEASON_START,last,freq="h"); g=g.set_index("ts").reindex(grid)
    T=g.t_air_c.values; RH=g.rh_pct.values; rn=g.rain_mm.values
    val=~np.isnan(T)&~np.isnan(RH)&~np.isnan(rn)
    td=np.full(len(grid),np.nan); td[val]=dewpt(T[val],RH[val]); dpd=T-td
    wet=np.zeros(len(grid),bool); st=False
    for i in range(len(grid)):
        if not val[i]: st=False; continue
        if rn[i]>=RW: st=True
        elif st: st=dpd[i]<=HOLD
        else: st=dpd[i]<=ON
        wet[i]=st
    mdf=pd.DataFrame({"date":[x.date().isoformat() for x in grid],"hour":grid.hour,"wet":wet,"rain":rn,"valid":val})
    daily=[]
    for dt,gg in mdf.groupby("date"):
        daily.append([dt[5:], int(gg.wet.sum()), peak(gg.sort_values("hour").wet.values),
                      round(float(np.nansum(gg.rain)),1), int(gg.valid.sum()), int(len(gg))])
    runs=[]; i=0; n=len(wet)
    while i<n:
        if wet[i]:
            j=i
            while j<n and wet[j]: j+=1
            runs.append([int(i),int(j-i)]); i=j
        else: i+=1
    farms_out[aid]={"name":name,"daily":daily,"wet_runs":runs}  # daily=[MM-DD,wet_h,peak,rain,valid,exp]; wet_runs=[startHourIdx,len]

payload=dict(season_start=_P["season_start"],hourly_start=_P["season_start"]+" 00:00",as_of=df.calc_date.max(),year=_P["year"],
    cols=["date","wet_h","peak","rain","valid","expected"],
    farms={str(a):v for a,v in farms_out.items()},
    farm_order=[[str(a),FARMS[a]] for a in FARMS])
json.dump(payload,open("season.json","w"),separators=(",",":"))
print("season.json size",os.path.getsize("season.json"))
# quick season totals per farm
tot={a:sum(r[1] for r in v["daily"]) for a,v in farms_out.items()}
wetdays={a:sum(1 for r in v["daily"] if r[1]>0) for a,v in farms_out.items()}
for a in FARMS:
    print(f"  {FARMS[a]:<24} season wet_h={tot[a]:4d}  wet_days={wetdays[a]:3d}  days={len(farms_out[a]['daily'])}")
