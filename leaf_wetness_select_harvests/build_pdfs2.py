import json, os, re, datetime, collections
exec(open("farm_template.py").read())  # JS_TEMPLATE (with SEASON)
P=json.load(open("all_farms.json")); META=P["meta"]
S=json.load(open("season.json")); SYEAR=S["year"]
CHART=open("vendor/package/dist/chart.umd.js").read().replace("</script","<\\/script")
css=re.search(r'CSS="""(.*?)"""',open("build_pdfs.py").read(),re.S).group(1)
os.makedirs("farm_html",exist_ok=True)
MONTHS=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
def dfmt(iso): return datetime.date.fromisoformat(iso).strftime("%a %-d %b")
def mdfmt(md): m,d=md.split('-'); return f"{int(d)} {MONTHS[int(m)-1]}"
INDEX_PARA=("<b>About this index.</b> Leaf wetness duration (LWD) is the number of hours a day the leaf surface stays wet — "
"from dew, fog or rain — and it is the single biggest weather driver of fungal and bacterial disease, because most pathogens "
"need a sustained film of surface water to infect. There is no leaf-wetness sensor in these orchards, so LWD is estimated from "
"the block's weather sensor — the Phytech ATH canopy probe where one exists (it sits in the canopy, closer to the leaf), otherwise "
"the Davis weather station: an hour counts as <i>wet</i> when the air is at or near saturation (dew-point depression &le; 1.8 °C — "
"the gap between air temperature and dew point) or when rain &ge; 2.54 mm falls; once wet, the surface stays wet until the "
"dew-point gap exceeds 2.2 °C, and rain always forces the hour wet. Last week's hours are <b>measured</b>; the coming week runs "
"the same rule on the <b>forecast</b>, after the forecast humidity is bias-corrected to the station and clear, calm nights get a "
"slightly relaxed dew threshold. A day is a <b>wet-leaf risk</b> when a continuous wet spell reaches 6 h or more — long enough for "
"infection — and <b>Marginal</b> when the dew-point gap comes within ~1 °C of the onset.")
gen_str=datetime.date.fromisoformat(META["generated"]).strftime("%-d %b %Y")
fstart_full=datetime.date.fromisoformat(META["forecast_start"]).strftime("%A %-d %b %Y")
fend_full=datetime.date.fromisoformat(META["forecast_end"]).strftime("%A %-d %b %Y")
def nb(x): return ('+'+str(int(x))) if x is not None else '—'

def farm_html(rec):
    aid=str(rec['area_id']); sd=S["farms"].get(aid,{}).get("daily",[])
    s_wet=sum(r[1] for r in sd); s_wetdays=sum(1 for r in sd if r[1]>0); s_days=len(sd)
    wettest=max(sd,key=lambda r:r[1]) if sd else None
    s_wv=wettest[1] if wettest else 0; s_wd=mdfmt(wettest[0]) if wettest else '—'
    seasonobj={"year":SYEAR,"daily":sd}
    d=json.dumps(rec,separators=(",",":")); m=json.dumps(META,separators=(",",":")); sj=json.dumps(seasonobj,separators=(",",":"))
    script="<script>"+JS_TEMPLATE.replace("__D__",d).replace("__M__",m).replace("__S__",sj)+"</script>"
    mind = rec['f_mindpd'] if rec['f_mindpd'] is not None else '—'
    if rec['m_wet']==0:
        lw_block='<div class="emptybox">\u2713 <span>&nbsp;<b>No leaf wetness recorded last week</b> \u2014 0 wet hours across all '+str(rec['m_expected']//24 or 7)+' days. A dry week means low disease pressure.</span></div>'
    else:
        lw_block='<div class="chartbox"><canvas id="mc"></canvas></div><div class="cap">Leaf-wet hours per day (dew-point depression + rain). <b style="color:#c0392b">Red</b> = a day with a \u22656 h continuous wet spell (risk).</div>'
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{rec['farm']} — Leaf Wetness</title>
<script>{CHART}</script><style>{css}</style><style>@media print{{h2{{break-after:avoid}}.tiles,.chartbox,.strip,.legend,.idx,.emptybox{{break-inside:avoid}}.seasonhead{{break-before:page}}}}.emptybox{{height:104px;display:flex;align-items:center;justify-content:center;text-align:center;background:#f1f7f2;border:1px dashed #cfe6d2;border-radius:10px;color:#3f7a50;font-size:12px;padding:0 26px;margin:4px 0}}.emptybox b{{color:#2e7d32}}</style></head><body><div class="page">
<div class="head"><div><h1><span class="g">Leaf&nbsp;Wetness</span> — {rec['farm']}</h1>
<div class="sub">area <b>{rec['area_id']}</b> · {'Phytech ATH canopy sensor' if rec.get('wx_source')=='ATH' else 'Davis station '+str(rec['station'])} · {rec['timezone']} · Select Harvests</div></div>
<div class="gen">last week measured · coming week forecast · season to date<br><span class="pill">generated {gen_str}</span></div></div>
<div class="idx">{INDEX_PARA}</div>
<h2>Last week — measured ({dfmt(META['measured_start'])} → {dfmt(META['measured_end'])})</h2>
<div class="tiles">
 <div class="tile"><div class="v">{rec['m_wet']}<small> h</small></div><div class="l">leaf-wet hours</div></div>
 <div class="tile"><div class="v">{rec['m_peak']}<small> h</small></div><div class="l">longest spell</div></div>
 <div class="tile"><div class="v">{rec['m_rain']}<small> mm</small></div><div class="l">rain</div></div>
 <div class="tile"><div class="v">{rec['m_valid']}<small>/{rec['m_expected']}</small></div><div class="l">valid hours</div></div>
</div>
{lw_block}
<h2>Coming week — forecast ({dfmt(META['forecast_start'])} → {dfmt(META['forecast_end'])})</h2>
<div class="tiles">
 <div class="tile"><div class="v">{rec['f_wet']}<small> h</small></div><div class="l">predicted wet</div></div>
 <div class="tile"><div class="v">{mind}<small> °C</small></div><div class="l">min DPD (corr.)</div></div>
 <div class="tile"><div class="v">{rec['f_rain']}<small> mm</small></div><div class="l">rain forecast</div></div>
 <div class="tile"><div class="v">{nb(rec['night_bias'])}<small> %</small></div><div class="l">overnight RH fix</div></div>
</div>
<div class="strip" id="strip"></div>
<div class="chartbox"><canvas id="fc"></canvas></div>
<div class="legend"><span><i style="background:#8e7cc3"></i>corrected DPD</span><span><i style="background:#c7bfe0"></i>raw IBM DPD</span><span><i style="background:#1e88a8"></i>onset 1.8 °C</span><span><i style="background:rgba(224,149,58,.5)"></i>clear &amp; calm night</span><span><i style="background:rgba(192,57,43,.55)"></i>predicted &ge;6 h run</span></div>
<div class="cap">Forecast window <b>{fstart_full}</b> → {fend_full} · the x-axis is hourly (0–23 h each day). Shaded bands mark any predicted <b>continuous</b> wet hours — a run of ≥ 6 h is the main disease-risk signal.</div>
<h2 class="seasonhead">Season to date — leaf-wet days (since 1 Sep)</h2>
<div class="tiles">
 <div class="tile"><div class="v">{s_wet}<small> h</small></div><div class="l">leaf-wet hours</div></div>
 <div class="tile"><div class="v">{s_wetdays}</div><div class="l">wet days</div></div>
 <div class="tile"><div class="v">{s_wv}<small> h</small></div><div class="l">wettest day ({s_wd})</div></div>
 <div class="tile"><div class="v">{s_days}</div><div class="l">days in season</div></div>
</div>
<div class="chartbox"><canvas id="sc"></canvas></div>
<div class="cap">Leaf-wet hours per day since 1 September — <b style="color:#c0392b">red</b> days had a &ge;6 h continuous wet spell. For week/month rollups and a date range, use the interactive Season explorer.</div>
<div class="foot">Dew-point depression from air temperature and relative humidity (Magnus/Sonntag). The 2.54 mm rain-wetting threshold is an implementation choice; the 1.8/2.2 °C thresholds are from literature, not an almond calibration, and the index is <b>not validated against a leaf-wetness sensor</b> — treat as a risk index. Forecast humidity bias-corrected to the station by per-hour quantile mapping (held-out RMSE {META['skill']['raw_rmse']}→{META['skill']['corr_rmse']}); forecast temperature reconstructed from the daily min/max, so forecast wet hours are a soft lower bound. Source: Phytech/Davis actuals + IBM forecast (Databricks). Draft — read-only.</div>
{script}</div></body></html>"""

for aid,rec in P["farms"].items():
    slug=re.sub(r'[^A-Za-z0-9]+','_',rec['farm']).strip('_')
    open(f"farm_html/{aid}_{slug}.html","w").write(farm_html(rec))
print("per-farm HTML (with season) written:",len(P["farms"]))

# ---------- overview with all-farms season chart ----------
# weekly aggregation across farms: mean wet h/farm + # farms with wetness
def mondayOf(iso):
    dt=datetime.date.fromisoformat(iso); return (dt-datetime.timedelta(days=dt.weekday())).isoformat()
weeks=collections.OrderedDict()
allf=list(S["farms"].keys())
# build per-farm per-week wet sums
wk_sum=collections.defaultdict(lambda: collections.defaultdict(float))  # week -> farm -> wet
for aid,fv in S["farms"].items():
    for r in fv["daily"]:
        wkey=mondayOf(f"{SYEAR}-{r[0]}"); wk_sum[wkey][aid]+=r[1]
wkeys=sorted(wk_sum.keys())
wk_labels=[mdfmt(k[5:]) for k in wkeys]
wk_mean=[round(sum(wk_sum[k].values())/len(allf),1) for k in wkeys]
wk_nfarm=[sum(1 for a in allf if wk_sum[k].get(a,0)>0) for k in wkeys]

ov=sorted(P["overview"],key=lambda r:(-r["m_wet"],r["farm"]))
def tierbadge(t): return {"risk":("b-high","Wet-leaf risk"),"marginal":("b-mod","Marginal"),"low":("b-low","Low"),"nodata":("b-mod","No data")}.get(t,("b-low","Low"))
def season_wet(aid): 
    sd=S["farms"].get(str(aid),{}).get("daily",[]); return sum(r[1] for r in sd), sum(1 for r in sd if r[1]>0)
rows=""
for r in ov:
    sw,swd=season_wet(r['area_id'])
    rows+=(f"<tr><td class='fn'>{r['farm']}</td><td>{r['area_id']}</td><td>{r['m_wet']}</td><td>{r['m_peak']}</td><td>{r['m_rain']}</td>"
      f"<td>{r['m_valid']}/{r['m_expected']}</td><td><span class='badge {tierbadge(r['tier'])[0]}'>{tierbadge(r['tier'])[1]}</span></td>"
      f"<td>{r['f_mindpd'] if r['f_mindpd'] is not None else '—'}</td><td><b>{sw}</b></td><td>{swd}</td></tr>")
OVCSS=css+"""
table{width:100%;border-collapse:collapse;font-size:10px;margin-top:6px}
th,td{text-align:center;padding:4px 5px;border-bottom:1px solid #eef2ee}
th{font-size:8.5px;text-transform:uppercase;letter-spacing:.3px;color:#5f7067;background:#f6f9f6}
td.fn,th.fn{text-align:left} td.fn{font-weight:600}
.page{width:1000px}
.schart{height:150px;position:relative;margin:6px 0 2px}
"""
ovjs=json.dumps({"labels":wk_labels,"mean":wk_mean,"nfarm":wk_nfarm,"n":len(allf)},separators=(",",":"))
OVERVIEW_JS=r"""
const O=__O__;
new Chart(document.getElementById('sc'),{type:'bar',data:{labels:O.labels,datasets:[
  {type:'bar',yAxisID:'y',label:'mean wet h / farm',data:O.mean,backgroundColor:'#1e88a8',borderRadius:2,order:2},
  {type:'line',yAxisID:'y2',label:'farms with wetness',data:O.nfarm,borderColor:'#e0953a',borderWidth:1.6,pointRadius:0,tension:.25,order:1}]},
  options:{animation:false,responsive:true,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},
    plugins:{legend:{display:true,position:'bottom',labels:{boxWidth:11,font:{size:9}}},tooltip:{enabled:false}},
    scales:{x:{grid:{display:false},ticks:{autoSkip:true,maxTicksLimit:16,maxRotation:0,font:{size:8}}},
      y:{beginAtZero:true,title:{display:true,text:'mean wet h/farm',font:{size:9}},grid:{color:'#eef2ee'},ticks:{font:{size:9}}},
      y2:{beginAtZero:true,position:'right',max:O.n,grid:{display:false},title:{display:true,text:'# farms',font:{size:9}},ticks:{font:{size:9}}}}}});
"""
overview_html=f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Select Harvests — Leaf Wetness (all farms)</title>
<script>{CHART}</script><style>{OVCSS}</style></head>
<body><div class="page">
<div class="head"><div><h1><span class="g">Leaf&nbsp;Wetness</span> — Select Harvests, all farms</h1>
<div class="sub">{META['n_farms']} blocks · last week measured ({dfmt(META['measured_start'])}–{dfmt(META['measured_end'])}) · coming week forecast ({dfmt(META['forecast_start'])}–{dfmt(META['forecast_end'])}) · season since 1 Sep</div></div>
<div class="gen"><span class="pill">generated {gen_str}</span></div></div>
<div class="idx">{INDEX_PARA}</div>
<table><thead><tr><th class="fn">Farm / block</th><th>Area</th><th>Wet h<br>last wk</th><th>Longest<br>spell</th><th>Rain<br>mm</th><th>Valid<br>hours</th><th>Coming week</th><th>Min DPD<br>(corr.)</th><th>Season<br>wet h</th><th>Season<br>wet days</th></tr></thead>
<tbody>{rows}</tbody></table>
<h2 style="font-size:12px;text-transform:uppercase;letter-spacing:.5px;color:#1b5e20;margin:16px 0 4px">Season to date — when leaf wetness happened (all farms, weekly)</h2>
<div class="schart"><canvas id="sc"></canvas></div>
<div class="cap" style="margin-top:4px">Bars: mean leaf-wet hours per farm each week since 1 September. Line: how many of the {META['n_farms']} blocks recorded any leaf wetness that week. Use the interactive Season explorer for day/month views, a date range, and per-farm detail.</div>
<div class="foot">Coming-week flag: <b>Wet-leaf risk</b> = a forecast continuous wet spell &ge; 6 h; <b>Marginal</b> = corrected dew-point gap within ~1 °C of the 1.8 °C onset; otherwise <b>Low</b>. Forecast humidity bias-corrected to each station (held-out RMSE {META['skill']['raw_rmse']}→{META['skill']['corr_rmse']}). Several blocks share a weather station so their series are identical; Hansen &amp; Allinga had data gaps last week. Not validated against a leaf-wetness sensor. Source: Phytech/Davis + IBM forecast (Databricks). Draft — read-only.</div>
<script>{OVERVIEW_JS.replace("__O__",ovjs)}</script>
</div></body></html>"""
open("all_farms_overview.html","w").write(overview_html)
print("overview with season chart written. weeks:",len(wkeys))
