import json, os, re
P=json.load(open("all_farms.json")); META=P["meta"]; CHART=open("vendor/package/dist/chart.umd.js").read().replace("</script","<\\/script")
os.makedirs("farm_html",exist_ok=True); os.makedirs("pdfs",exist_ok=True)

INDEX_PARA=("<b>About this index.</b> Leaf wetness duration (LWD) is the number of hours a day the leaf surface stays wet — "
"from dew, fog or rain — and it is the single biggest weather driver of fungal and bacterial disease, because most pathogens "
"need a sustained film of surface water to infect. There is no leaf-wetness sensor in these orchards, so LWD is estimated from "
"the Davis weather station: an hour counts as <i>wet</i> when the air is at or near saturation (dew-point depression &le; 1.8 °C — "
"the gap between air temperature and dew point) or when rain &ge; 2.54 mm falls; once wet, the surface stays wet until the "
"dew-point gap exceeds 2.2 °C, and rain always forces the hour wet. Last week's hours are <b>measured</b>; the coming week runs "
"the same rule on the <b>forecast</b>, after the forecast humidity is bias-corrected to the station and clear, calm nights get a "
"slightly relaxed dew threshold. A day is a <b>wet-leaf risk</b> when a continuous wet spell reaches 6 h or more — long enough for "
"infection — and <b>Marginal</b> when the dew-point gap comes within ~1 °C of the onset.")

def dfmt(iso): # 'Sat 6 Dec'
    import datetime; d=datetime.date.fromisoformat(iso); return d.strftime("%a %-d %b")

CSS="""
*{box-sizing:border-box} html,body{margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1a2b22;font-size:12px;line-height:1.45}
.page{width:760px;margin:0 auto;padding:26px 30px}
.head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid #2e7d32;padding-bottom:10px}
h1{font-size:19px;margin:0 0 2px} h1 .g{color:#2e7d32}
.sub{color:#5f7067;font-size:11px}
.sub b{color:#1a2b22}
.gen{font-size:10px;color:#5f7067;text-align:right}
.gen .pill{display:inline-block;background:#eaf3ea;color:#1b5e20;border-radius:999px;padding:2px 8px;font-weight:600;margin-top:3px}
.idx{background:#f6f9f6;border:1px solid #e3eae4;border-left:3px solid #2e7d32;border-radius:9px;padding:10px 13px;font-size:10.5px;color:#39473f;margin:14px 0}
h2{font-size:12px;text-transform:uppercase;letter-spacing:.5px;color:#1b5e20;margin:18px 0 8px;border-bottom:1px solid #e3eae4;padding-bottom:4px}
.tiles{display:flex;gap:10px;margin-bottom:8px}
.tile{flex:1;border:1px solid #e3eae4;border-radius:9px;padding:8px 10px;background:#fff}
.tile .v{font-size:19px;font-weight:700} .tile .v small{font-size:11px;color:#5f7067;font-weight:600}
.tile .l{font-size:9.5px;color:#5f7067;text-transform:uppercase;letter-spacing:.3px;margin-top:1px}
.chartbox{height:150px;position:relative;margin:4px 0 2px}
.cap{font-size:9.5px;color:#5f7067;margin:2px 0 0}
.strip{display:flex;gap:6px;margin:4px 0 8px}
.day{flex:1;border:1px solid #e3eae4;border-radius:8px;padding:6px 4px;text-align:center;background:#fbfdfb}
.day .d{font-size:8.5px;color:#5f7067;text-transform:uppercase} .day .dd{font-weight:700;font-size:12px;margin:0 0 4px}
.badge{display:inline-block;border-radius:999px;padding:2px 6px;font-size:8.5px;font-weight:700}
.b-low{background:#e7f4ea;color:#4a9e5c}.b-mod{background:#fdf0df;color:#c6792b}.b-high{background:#fbe3df;color:#c0392b}
.day .mini{font-size:8.5px;color:#5f7067;margin-top:4px;line-height:1.45}.day .mini b{color:#1a2b22}
.foot{margin-top:16px;border-top:1px solid #e3eae4;padding-top:8px;font-size:9px;color:#8aa093;line-height:1.5}
.legend{font-size:9px;color:#5f7067;display:flex;gap:12px;flex-wrap:wrap;margin-top:3px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:4px;vertical-align:middle}
@page{size:A4 portrait;margin:0}
"""

def farm_html(rec):
    d=json.dumps(rec,separators=(",",":")); m=json.dumps(META,separators=(",",":"))
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{rec['farm']} — Leaf Wetness</title>
<script>{CHART}</script><style>{CSS}</style></head><body><div class="page">
<div class="head"><div><h1><span class="g">Leaf&nbsp;Wetness</span> — {rec['farm']}</h1>
<div class="sub">area <b>{rec['area_id']}</b> · Davis station {rec['station']} · {rec['timezone']} · Select Harvests</div></div>
<div class="gen">last week measured · coming week forecast<br><span class="pill">generated 7 Dec 2026</span></div></div>
<div class="idx">{INDEX_PARA}</div>
<h2>Last week — measured ({dfmt(META['measured_start'])} → {dfmt(META['measured_end'])})</h2>
<div class="tiles">
 <div class="tile"><div class="v">{rec['m_wet']}<small> h</small></div><div class="l">leaf-wet hours</div></div>
 <div class="tile"><div class="v">{rec['m_peak']}<small> h</small></div><div class="l">longest spell</div></div>
 <div class="tile"><div class="v">{rec['m_rain']}<small> mm</small></div><div class="l">rain</div></div>
 <div class="tile"><div class="v">{rec['m_valid']}<small>/{rec['m_expected']}</small></div><div class="l">valid hours</div></div>
</div>
<div class="chartbox"><canvas id="mc"></canvas></div>
<div class="cap">Leaf-wet hours per day (dew-point depression + rain).</div>
<h2>Coming week — forecast ({dfmt(META['forecast_start'])} → {dfmt(META['forecast_end'])})</h2>
<div class="tiles">
 <div class="tile"><div class="v">{rec['f_wet']}<small> h</small></div><div class="l">predicted wet</div></div>
 <div class="tile"><div class="v">{rec['f_mindpd'] if rec['f_mindpd'] is not None else '—'}<small> °C</small></div><div class="l">min DPD (corr.)</div></div>
 <div class="tile"><div class="v">{rec['f_rain']}<small> mm</small></div><div class="l">rain forecast</div></div>
 <div class="tile"><div class="v">{('+'+str(int(rec['night_bias']))) if rec['night_bias'] is not None else '—'}<small> %</small></div><div class="l">overnight RH fix</div></div>
</div>
<div class="strip" id="strip"></div>
<div class="chartbox"><canvas id="fc"></canvas></div>
<div class="legend"><span><i style="background:#8e7cc3"></i>corrected DPD</span><span><i style="background:#c7bfe0"></i>raw IBM DPD</span><span><i style="background:#1e88a8"></i>onset 1.8 °C</span><span><i style="background:rgba(224,149,58,.5)"></i>clear &amp; calm night</span></div>
<div class="foot">Dew-point depression computed from air temperature and relative humidity (Magnus/Sonntag). The 2.54 mm rain-wetting threshold is an implementation choice; the 1.8/2.2 °C thresholds are from literature, not an almond calibration, and the index is <b>not validated against a leaf-wetness sensor</b> — treat as a risk index. Forecast humidity is bias-corrected to the station by per-hour quantile mapping (held-out RMSE {META['skill']['raw_rmse']}→{META['skill']['corr_rmse']}); forecast temperature is reconstructed from the daily min/max, so forecast wet hours are a soft lower bound. Source: Phytech/Davis actuals + IBM forecast (Databricks). Draft — read-only.</div>
<script>
const D={d}, META={m};
const md=D.measured_daily, fd=D.forecast_daily;
const fmtd=s=>{{const x=new Date(s+'T00:00:00');return x.toLocaleDateString('en-AU',{{weekday:'short',day:'numeric'}});}};
new Chart(document.getElementById('mc'),{{type:'bar',data:{{labels:md.map(r=>fmtd(r.date)),
 datasets:[{{data:md.map(r=>r.wet_total),backgroundColor:'#1e88a8',borderRadius:3}}]}},
 options:{{animation:false,responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},
  tooltip:{{enabled:false}}}},scales:{{x:{{grid:{{display:false}},ticks:{{font:{{size:9}}}}}},
  y:{{beginAtZero:true,suggestedMax:8,title:{{display:true,text:'wet h/day',font:{{size:9}}}},ticks:{{font:{{size:9}}}},grid:{{color:'#eef2ee'}}}}}}}});
function tier(r){{if(r.cont_wet_h>=6)return['b-high','Wet-leaf risk'];if(r.cont_wet_h>0)return['b-mod','Short wetness'];
 if(r.min_dpd_corr!=null&&r.min_dpd_corr<=3.0)return['b-mod','Marginal'];return['b-low','Low'];}}
document.getElementById('strip').innerHTML=fd.map(r=>{{const[c,l]=tier(r);const x=new Date(r.date+'T00:00:00');
 return `<div class="day"><div class="d">${{x.toLocaleDateString('en-AU',{{weekday:'short'}})}}</div>
 <div class="dd">${{x.getDate()}}</div><span class="badge ${{c}}">${{l}}</span>
 <div class="mini">cont <b>${{r.cont_wet_h}}h</b><br>DPD <b>${{r.min_dpd_corr??'—'}}</b><br>RH ${{r.rh_raw_max??'—'}}&rarr;<b>${{r.rh_corr_max??'—'}}</b></div></div>`;}}).join('');
const fh=D.forecast_hourly, flab=fh.map(r=>r.hour===0?fmtd(r.date):'');
new Chart(document.getElementById('fc'),{{type:'line',data:{{labels:flab,datasets:[
 {{type:'line',yAxisID:'y',label:'corr',data:fh.map(r=>r.dpd_corr),borderColor:'#8e7cc3',fill:false,pointRadius:0,borderWidth:2,tension:.3}},
 {{type:'line',yAxisID:'y',label:'raw',data:fh.map(r=>r.dpd_raw),borderColor:'#c7bfe0',borderWidth:1.2,borderDash:[4,3],pointRadius:0,tension:.3}},
 {{type:'line',yAxisID:'y',label:'on',data:fh.map(()=>1.8),borderColor:'#1e88a8',borderWidth:1.2,borderDash:[6,4],pointRadius:0}},
 {{type:'line',yAxisID:'y',label:'ho',data:fh.map(()=>2.2),borderColor:'#9bb0a3',borderWidth:1,borderDash:[3,3],pointRadius:0}},
 {{type:'bar',yAxisID:'yw',label:'w',data:fh.map(r=>r.wet?1:0),backgroundColor:'rgba(30,136,168,.18)',barPercentage:1,categoryPercentage:1,borderWidth:0}},
 {{type:'bar',yAxisID:'yw',label:'cc',data:fh.map(r=>r.dew_fav?1:0),backgroundColor:'rgba(224,149,58,.13)',barPercentage:1,categoryPercentage:1,borderWidth:0}},
]}},options:{{animation:false,responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},tooltip:{{enabled:false}}}},
 scales:{{x:{{grid:{{display:false}},ticks:{{autoSkip:false,maxRotation:0,font:{{size:9}}}}}},yw:{{display:false,min:0,max:1}},
 y:{{min:0,max:12,title:{{display:true,text:'DPD °C (lower=wetter)',font:{{size:9}}}},ticks:{{font:{{size:9}}}},grid:{{color:'#eef2ee'}}}}}}}});
</script></div></body></html>"""

for aid,rec in P["farms"].items():
    slug=re.sub(r'[^A-Za-z0-9]+','_',rec['farm']).strip('_')
    open(f"farm_html/{aid}_{slug}.html","w").write(farm_html(rec))
print("per-farm HTML written:",len(P["farms"]))

# ---------- overview ----------
ov=sorted(P["overview"],key=lambda r:(-r["m_wet"],r["farm"]))
def tierbadge(t):
    return {"risk":("b-high","Wet-leaf risk"),"marginal":("b-mod","Marginal"),"low":("b-low","Low"),"nodata":("b-mod","No data")}.get(t,("b-low","Low"))
rows="".join(f"<tr><td class='fn'>{r['farm']}</td><td>{r['area_id']}</td><td>{r['m_wet']}</td><td>{r['m_peak']}</td><td>{r['m_rain']}</td>"
    f"<td>{r['m_valid']}/{r['m_expected']}</td><td><span class='badge {tierbadge(r['tier'])[0]}'>{tierbadge(r['tier'])[1]}</span></td>"
    f"<td>{r['f_mindpd'] if r['f_mindpd'] is not None else '—'}</td><td>{('+'+str(int(r['night_bias']))) if r['night_bias'] is not None else '—'}</td></tr>"
    for r in ov)
OVCSS=CSS+"""
table{width:100%;border-collapse:collapse;font-size:10.5px;margin-top:6px}
th,td{text-align:center;padding:5px 6px;border-bottom:1px solid #eef2ee}
th{font-size:9px;text-transform:uppercase;letter-spacing:.3px;color:#5f7067;background:#f6f9f6}
td.fn,th.fn{text-align:left} td.fn{font-weight:600}
.page{width:860px}
"""
overview_html=f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Select Harvests — Leaf Wetness (all farms)</title><style>{OVCSS}</style></head>
<body><div class="page">
<div class="head"><div><h1><span class="g">Leaf&nbsp;Wetness</span> — Select Harvests, all farms</h1>
<div class="sub">{META['n_farms']} blocks · last week measured ({dfmt(META['measured_start'])}–{dfmt(META['measured_end'])}) · coming week forecast ({dfmt(META['forecast_start'])}–{dfmt(META['forecast_end'])})</div></div>
<div class="gen"><span class="pill">generated 7 Dec 2026</span></div></div>
<div class="idx">{INDEX_PARA}</div>
<table><thead><tr><th class="fn">Farm / block</th><th>Area</th><th>Wet h<br>last wk</th><th>Longest<br>spell</th><th>Rain<br>mm</th><th>Valid<br>hours</th><th>Coming week</th><th>Min DPD<br>(corr.)</th><th>Overnight<br>RH fix</th></tr></thead>
<tbody>{rows}</tbody></table>
<div class="cap" style="margin-top:8px">Coming-week flag: <b>Wet-leaf risk</b> = a forecast continuous wet spell &ge; 6 h; <b>Marginal</b> = corrected dew-point gap within ~1 °C of the 1.8 °C onset; otherwise <b>Low</b>. "Overnight RH fix" is the mean humidity under-read by the raw forecast vs the station at night, which the bias correction restores.</div>
<div class="foot">Forecast humidity bias-corrected to each station by per-hour quantile mapping (held-out RMSE {META['skill']['raw_rmse']}→{META['skill']['corr_rmse']}, bias {META['skill']['raw_bias']}→{META['skill']['corr_bias']} points). Several blocks share a weather station so their series are identical (e.g. the two Lake Powell, Belvedere/Egan Road, the two Yilgah). Hansen and Allinga have large data gaps last week — read their wet-hour counts against their valid hours. Not validated against a leaf-wetness sensor; treat as a risk index. Source: Phytech/Davis + IBM forecast via Databricks. Draft — read-only.</div>
</div></body></html>"""
open("all_farms_overview.html","w").write(overview_html)
print("overview written; farms ranked by last-week wet hours")
