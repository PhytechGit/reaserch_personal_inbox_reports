import json, re, datetime
exec(open("season_js.py").read())          # SEASON_JS (chart logic, uses global S)
P=json.load(open("all_farms.json")); META=P["meta"]
S=json.load(open("season.json")); CHART=open("vendor/package/dist/chart.umd.js").read().replace("</script","<\\/script")

# ---- merge the coming-week forecast into the season structure so the chart can show it ----
SEASON_START=datetime.date.fromisoformat(S["season_start"])
S["fc_start"]=META["forecast_start"]; S["fc_end"]=META["forecast_end"]
for aid_i, rec in P["farms"].items():
    aid=str(aid_i); sf=S["farms"].get(aid)
    if not sf: continue
    fd=rec.get("forecast_daily",[]) or []
    sf["fdaily"]=[[d["date"][5:], int(d["pred_wet"]), int(d["cont_wet_h"]), round(float(d["rain_mm"]),1)] for d in fd]
    # forecast hourly -> run-length encode wet spells in the global (since-Sep-1) hour-index space the chart uses
    fh=rec.get("forecast_hourly",[]) or []
    runs=[]; i=0
    while i < len(fh):
        if fh[i]["wet"]:
            j=i
            while j < len(fh) and fh[j]["wet"]: j+=1
            d0=datetime.date.fromisoformat(fh[i]["date"]); off=(d0-SEASON_START).days
            start_idx=off*24 + int(fh[i]["hour"])
            runs.append([start_idx, j-i]); i=j
        else: i+=1
    sf["fruns"]=runs
MONTHS=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
def dfmt(iso): return datetime.date.fromisoformat(iso).strftime("%-d %b")
gen=datetime.date.fromisoformat(META["generated"]).strftime("%-d %b %Y")
def season_tot(aid):
    sd=S["farms"].get(str(aid),{}).get("daily",[]); return sum(r[1] for r in sd), sum(1 for r in sd if r[1]>0)
ROWS=[]
for r in P["overview"]:
    sw,swd=season_tot(r['area_id'])
    ROWS.append({"aid":str(r['area_id']),"farm":r['farm'],"mwet":r['m_wet'],"mpeak":r['m_peak'],"mrain":r['m_rain'],
        "mvalid":r['m_valid'],"mexp":r['m_expected'],"tier":r['tier'],"mindpd":r['f_mindpd'],"swet":sw,"swetdays":swd,
        "src":r.get('wx_source','Davis')})
INDEX=("<b>About this index.</b> Leaf wetness duration (LWD) is the hours a day the leaf surface stays wet — from dew, fog or rain — "
"the single biggest weather driver of fungal and bacterial disease. There is no leaf-wetness sensor in these orchards, so LWD is "
"estimated from the block's weather sensor — the Phytech <b>ATH</b> canopy probe where one exists (tagged in the table; it sits in the canopy, closer to the leaf), otherwise the Davis station: an hour is <i>wet</i> at near-saturation (dew-point depression &le; 1.8 °C) or rain &ge; 2.54 mm; "
"it stays wet until the dew-point gap exceeds 2.2 °C. Last week is measured; the coming-week flag runs the same rule on the "
"bias-corrected forecast. Sort the table, click a farm to chart its season — the chart now extends through the coming-week forecast (past the dashed divider), so a “Wet-leaf risk” flag shows up as its predicted wet spell — or switch to the joint view with a date range and day/week/month rollup.")

CSS="""
*{box-sizing:border-box} body{margin:0;background:#f3f6f3;color:#1a2b22;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-size:13px;line-height:1.45}
.wrap{max-width:1120px;margin:0 auto;padding:22px 20px 70px}
header{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid #2e7d32;padding-bottom:12px;flex-wrap:wrap;gap:8px}
h1{font-size:21px;margin:0 0 2px} h1 .g{color:#2e7d32}
.sub{color:#5f7067;font-size:12px}.sub b{color:#1a2b22}
.gen{font-size:11px;color:#5f7067;text-align:right}.gen .pill{display:inline-block;background:#eaf3ea;color:#1b5e20;border-radius:999px;padding:3px 10px;font-weight:600;margin-top:4px}
.idx{background:#f6f9f6;border:1px solid #e3eae4;border-left:3px solid #2e7d32;border-radius:10px;padding:11px 14px;font-size:11.5px;color:#39473f;margin:16px 0}
.kpis{display:flex;gap:12px;flex-wrap:wrap;margin:14px 0}
.kpi{background:#fff;border:1px solid #e3eae4;border-radius:12px;padding:11px 15px;min-width:150px}
.kpi .v{font-size:22px;font-weight:700}.kpi .v small{font-size:12px;color:#5f7067;font-weight:600}
.kpi .l{font-size:10.5px;color:#5f7067;text-transform:uppercase;letter-spacing:.3px;margin-top:1px}
.card{background:#fff;border:1px solid #e3eae4;border-radius:14px;padding:14px 16px;box-shadow:0 1px 3px rgba(0,0,0,.04);margin-bottom:16px}
h2{font-size:14px;text-transform:uppercase;letter-spacing:.5px;color:#1b5e20;margin:22px 0 10px}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{padding:7px 9px;border-bottom:1px solid #eef2ee;text-align:center;white-space:nowrap}
th{font-size:10px;text-transform:uppercase;letter-spacing:.3px;color:#5f7067;background:#f6f9f6;cursor:pointer;user-select:none;position:sticky;top:0}
th:hover{color:#1b5e20}
th.fn,td.fn{text-align:left}
td.fn{font-weight:600}
tbody tr{cursor:pointer}
tbody tr:hover{background:#f1f7f2}
tbody tr.sel{background:#e7f2ea}
th .ar{opacity:.4;font-size:9px}
.badge{display:inline-block;border-radius:999px;padding:2px 9px;font-size:10.5px;font-weight:700}
.b-low{background:#e7f4ea;color:#4a9e5c}.b-mod{background:#fdf0df;color:#c6792b}.b-high{background:#fbe3df;color:#c0392b}.b-nodata{background:#eee;color:#777}
.atht{display:inline-block;background:#e8eef6;color:#3a5a8c;border-radius:4px;padding:1px 5px;font-size:9px;font-weight:700;vertical-align:middle;letter-spacing:.3px}
.toolbar{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-end;margin-bottom:10px}
.fld{display:flex;flex-direction:column;gap:3px}.fld label{font-size:10px;color:#5f7067;text-transform:uppercase;letter-spacing:.3px}
select,input[type=date]{font:inherit;font-size:13px;padding:6px 9px;border:1px solid #dfe7e0;border-radius:8px;background:#fff;color:#1a2b22}
.seg{display:inline-flex;background:#eef3ee;border-radius:9px;padding:3px;gap:2px}
.seg button{border:0;background:transparent;color:#5f7067;font:inherit;font-size:12.5px;font-weight:600;padding:6px 12px;border-radius:7px;cursor:pointer}
.seg button.on{background:#fff;color:#1b5e20;box-shadow:0 1px 2px rgba(0,0,0,.08)}
.tiles{display:flex;gap:10px;flex-wrap:wrap;margin:6px 0 10px}
.tile{flex:1;min-width:150px;border:1px solid #e3eae4;border-radius:10px;padding:9px 12px;background:#fbfdfb}
.tile .v{font-size:19px;font-weight:700}.tile .v small{font-size:12px;color:#5f7067;font-weight:600}
.tile .l{font-size:10px;color:#5f7067;text-transform:uppercase;letter-spacing:.3px}
.chartbox{position:relative;height:330px}
.cap{font-size:11px;color:#5f7067;margin-top:8px}
.foot{margin-top:22px;font-size:11px;color:#8aa093;line-height:1.6}
"""

TABLE_JS = r"""
const ROWS=__ROWS__, META2=__META__;
const TIER={low:['b-low','Low'],marginal:['b-mod','Marginal'],risk:['b-high','Wet-leaf risk'],nodata:['b-nodata','No data']};
const COLS=[['farm','Farm / block','fn'],['mwet','Wet h<br>last wk'],['mpeak','Longest<br>spell'],['mrain','Rain<br>mm'],
  ['valid','Valid<br>hours'],['tier','Coming<br>week'],['mindpd','Min DPD<br>(corr.)'],['swet','Season<br>wet h'],['swetdays','Season<br>wet days']];
let sortKey='mwet', sortDir=-1;
function valid(r){return r.mvalid/r.mexp;}
function cmp(a,b){let x,y;
  if(sortKey==='farm'){x=a.farm.toLowerCase();y=b.farm.toLowerCase();}
  else if(sortKey==='tier'){const o={low:0,marginal:1,risk:2,nodata:-1};x=o[a.tier];y=o[b.tier];}
  else if(sortKey==='valid'){x=valid(a);y=valid(b);}
  else {x=a[sortKey]??-1;y=b[sortKey]??-1;}
  return x<y?-1*sortDir:x>y?1*sortDir:0;}
function drawTable(){
  const th=COLS.map(c=>`<th data-k="${c[0]}" class="${c[2]||''}">${c[1]} <span class="ar">${sortKey===c[0]?(sortDir<0?'▼':'▲'):''}</span></th>`).join('');
  const body=[...ROWS].sort(cmp).map(r=>{const t=TIER[r.tier]||TIER.low;
    const srctag = r.src==='ATH' ? ' <span class="atht" title="Uses the Phytech ATH canopy sensor instead of the Davis station">ATH</span>' : '';
    return `<tr data-aid="${r.aid}"><td class="fn">${r.farm}${srctag}</td><td>${r.mwet}</td><td>${r.mpeak}</td><td>${r.mrain}</td>
      <td>${r.mvalid}/${r.mexp}</td><td><span class="badge ${t[0]}">${t[1]}</span></td>
      <td>${r.mindpd==null?'—':r.mindpd}</td><td><b>${r.swet}</b></td><td>${r.swetdays}</td></tr>`;}).join('');
  document.querySelector('#tbl').innerHTML=`<thead><tr>${th}</tr></thead><tbody>${body}</tbody>`;
  document.querySelectorAll('#tbl th').forEach(h=>h.addEventListener('click',()=>{
    const k=h.dataset.k; if(sortKey===k)sortDir*=-1; else {sortKey=k;sortDir=(k==='farm')?1:-1;} drawTable(); markSel();}));
  document.querySelectorAll('#tbl tbody tr').forEach(tr=>tr.addEventListener('click',()=>{
    const aid=tr.dataset.aid; const sel=document.querySelector('#farm'); sel.value=aid; sel.dispatchEvent(new Event('change'));
    markSel(); document.querySelector('#seasoncard').scrollIntoView({behavior:'smooth',block:'start'});}));
}
function markSel(){const cur=document.querySelector('#farm').value;
  document.querySelectorAll('#tbl tbody tr').forEach(tr=>tr.classList.toggle('sel',tr.dataset.aid===cur));}
// book KPIs
(function(){const nrisk=ROWS.filter(r=>r.tier==='risk').length,nmarg=ROWS.filter(r=>r.tier==='marginal').length;
  const nwet=ROWS.filter(r=>r.mwet>0).length; const swtot=ROWS.reduce((s,r)=>s+r.swet,0);
  document.querySelector('#kpis').innerHTML=[
    [ROWS.length,'','farms in book'],
    [nwet,'','had wetness last week'],
    [nrisk+' / '+nmarg,'','coming week: risk / marginal'],
    [Math.round(swtot/ROWS.length),' h','avg season wet-hours/farm'],
  ].map(k=>`<div class="kpi"><div class="v">${k[0]}<small>${k[1]}</small></div><div class="l">${k[2]}</div></div>`).join('');})();
drawTable();
document.querySelector('#farm').addEventListener('change',markSel);
"""

html=f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Leaf Wetness — Select Harvests, all farms</title>
<script>{CHART}</script><style>{CSS}</style></head><body><div class="wrap">
<header><div><h1><span class="g">Leaf&nbsp;Wetness</span> — Select Harvests, all farms</h1>
<div class="sub">{META['n_farms']} blocks · last week measured ({dfmt(META['measured_start'])}–{dfmt(META['measured_end'])}) · coming week forecast ({dfmt(META['forecast_start'])}–{dfmt(META['forecast_end'])}) · season since 1 Sep</div></div>
<div class="gen">interactive summary<br><span class="pill">generated {gen}</span></div></header>
<div class="idx">{INDEX}</div>
<div class="kpis" id="kpis"></div>
<h2>Farm summary — click a column to sort, a row to chart that farm</h2>
<div class="card" style="padding:4px 8px"><table id="tbl"></table></div>
<h2>Season to date — when leaf wetness happened</h2>
<div class="card" id="seasoncard">
  <div class="toolbar">
    <div class="fld"><label for="farm">Farm</label><select id="farm"></select></div>
    <div class="fld"><label for="from">From</label><input type="date" id="from"></div>
    <div class="fld"><label for="to">To</label><input type="date" id="to"></div>
    <div class="fld"><label>View</label><div class="seg" id="viewseg"><button data-v="day" class="on">Day</button><button data-v="week">Week</button><button data-v="month">Month</button></div></div>
  </div>
  <div class="tiles" id="tiles"></div>
  <div style="font-size:11px;color:#5f7067;margin:2px 0 6px" id="ctitle"></div>
  <div class="chartbox"><canvas id="chart"></canvas></div>
  <div class="cap">Daily/weekly/monthly leaf-wet hours since 1 September, with the <b>coming-week forecast</b> appended past the dashed “forecast →” divider (lighter / outlined bars). In the single-farm Day view, solid bars are measured hours and outlined bars are forecast hours, red where a continuous spell &ge; 6 h. Joint view: bars = mean wet hours per farm, line = number of blocks with any wetness that period.</div>
</div>
<div class="foot">Coming-week flag: <b>Wet-leaf risk</b> = forecast continuous wet spell &ge; 6 h; <b>Marginal</b> = corrected dew-point gap within ~1 °C of the 1.8 °C onset; otherwise <b>Low</b>. Forecast humidity bias-corrected to each station (held-out RMSE {META['skill']['raw_rmse']}→{META['skill']['corr_rmse']}). Several blocks share a weather station so their series are identical. <b>ATH-tagged blocks</b> (Mullroo farm 7, Allinga, Amaretto Lake Powell, Bunargool) use the in-canopy Phytech ATH probe for measured T/RH; the forecast is still bias-corrected to the Davis station. <b>Caution — Bunargool:</b> its ATH probe reads ~25 pts wetter than the Davis station and is ≥95% RH over half the time (likely a wet microsite or a probe needing calibration), so its measured wet-hours run high — verify the sensor before acting on that block. Not validated against a leaf-wetness sensor — treat as a risk index. Source: Phytech ATH/Davis actuals + IBM forecast (Databricks). Draft — read-only.</div>
</div>
<script>
const S={json.dumps(S,separators=(",",":"))};
{SEASON_JS}
{TABLE_JS.replace("__ROWS__", json.dumps(ROWS,separators=(",",":"))).replace("__META__", json.dumps(META,separators=(",",":")))}
</script></body></html>"""
open("Leaf Wetness - All farms summary (interactive).html","w").write(html)
# JS syntax check
import os
app=re.findall(r'<script>(.*?)</script>',html,re.S)[-1]; open("/tmp/ov_i.js","w").write(app)
print("written, bytes",os.path.getsize("Leaf Wetness - All farms summary (interactive).html"))
