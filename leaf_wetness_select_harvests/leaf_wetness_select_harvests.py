# Databricks notebook source
# MAGIC %md
# MAGIC # Leaf Wetness — Select Harvests (publish to Personal Area)
# MAGIC
# MAGIC Builds the **Leaf Wetness Duration (LWD)** report for Select Harvests' Australian almond blocks and
# MAGIC publishes it to the grower's **Phytoweb Personal Area** (Route A, `reports@phytech.com`).
# MAGIC
# MAGIC - **Measured** last week + **forecast** coming week, per block, from the Databricks weather warehouse.
# MAGIC - Source per block: the Phytech **ATH** canopy probe where a full T+RH pair exists, else the **Davis** station (rain always from the Davis gauge).
# MAGIC - Published **body** = the all-farms interactive summary HTML; **attachment** = a zip of the summary + every per-farm report.
# MAGIC
# MAGIC ### How to run (do not skip the order)
# MAGIC 1. **`dry_run = true` (default).** Run all. Nothing is published — you get the pre-flight checks only.
# MAGIC 2. **DEV publish:** set `dry_run = false`, `env = dev`, `recipient = ido.g@phytech.com` (yourself). Check it in **dev.phytech.com → Personal Area**.
# MAGIC 3. **PROD:** only after an explicit OK — set `env = prod` and the real Select Harvests recipients. This sends to real growers.
# MAGIC
# MAGIC Read-only against the warehouse. The publish step is the only side effect, and it is gated by `dry_run`.

# COMMAND ----------

# MAGIC %md ### 1 · Parameters, run windows, working directory

# COMMAND ----------

import os, json, shutil, subprocess, sys, datetime, urllib.request

# ---- widgets ----
def _w(name, default):
    try: dbutils.widgets.text(name, default)
    except Exception: pass
    try: return dbutils.widgets.get(name)
    except Exception: return default

TABLE      = _w("table", "phytech_dev_2569935547157564.silver.silver_phytechdb_weather_area_calcs")
AREAS      = _w("area_ids", "5804,5805,5906,6116,6133,7095,7100,7148,7678,7679,7680,7681,7798,7855,8056,8057,9114,11991,11992,12003,13491")
SEASON_START = _w("season_start", "2026-09-01")      # start of the season chart
RUN_DATE   = _w("run_date", "")                       # blank = today (cluster date)
MEAS_START_W = _w("measured_start", "")               # blank = auto (run_date - 7)
MEAS_END_W   = _w("measured_end", "")                 # blank = auto (run_date - 1)
FC_START_W   = _w("forecast_start", "")               # blank = auto (run_date + 1)
FC_END_W     = _w("forecast_end", "")                 # blank = auto (run_date + 7)
OVL_DAYS   = int(_w("overlap_days", "60"))            # Davis↔IBM window for the forecast bias-correction

ENV        = _w("env", "dev")                          # "dev" | "prod"  — prod only after explicit OK
DRY_RUN    = _w("dry_run", "true").strip().lower() not in ("false", "0", "no")
RECIPIENTS = [e.strip() for e in _w("recipients", "ido.g@phytech.com").split(",") if e.strip()]
SRC_DIR_W  = _w("src_dir", "")                         # blank = auto-detect this notebook's folder

AREA_IDS = [int(a) for a in AREAS.split(",") if a.strip()]

# ---- run windows ----
today = datetime.date.fromisoformat(RUN_DATE) if RUN_DATE else datetime.date.today()
def _d(w, days): return w if w else (today + datetime.timedelta(days=days)).isoformat()
MEAS_START = _d(MEAS_START_W, -7); MEAS_END = _d(MEAS_END_W, -1)
FC_START   = _d(FC_START_W,   +1); FC_END   = _d(FC_END_W,   +7)
GENERATED  = today.isoformat()
OVL_START  = (datetime.date.fromisoformat(MEAS_END) - datetime.timedelta(days=OVL_DAYS)).isoformat()

# ---- locate this notebook's folder (holds the pipeline .py files) ----
if SRC_DIR_W:
    SRC_DIR = SRC_DIR_W
else:
    nb = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
    SRC_DIR = "/Workspace" + os.path.dirname(nb)

WORKDIR = "/tmp/lwd_run"
shutil.rmtree(WORKDIR, ignore_errors=True); os.makedirs(WORKDIR + "/vendor/package/dist", exist_ok=True)
for fn in ["season_compute.py","pipeline_all.py","build_overview_interactive.py","season_js.py",
           "build_pdfs2.py","farm_template.py","build_pdfs.py"]:
    shutil.copy(os.path.join(SRC_DIR, fn), os.path.join(WORKDIR, fn))

PARAMS = dict(company="Select Harvests", season_start=SEASON_START, year=today.year,
              measured_start=MEAS_START, measured_end=MEAS_END,
              forecast_start=FC_START, forecast_end=FC_END, generated=GENERATED,
              ath_frac={})   # filled from the data in the next cell
print("run date", GENERATED, "| measured", MEAS_START, "→", MEAS_END, "| forecast", FC_START, "→", FC_END)
print("overlap", OVL_START, "→", MEAS_END, "| env", ENV, "| dry_run", DRY_RUN, "| recipients", RECIPIENTS)
print("src", SRC_DIR, "| workdir", WORKDIR)

# COMMAND ----------

# MAGIC %md ### 2 · Pull from the warehouse (read-only) → the pipeline's input files
# MAGIC Measured uses the ATH canopy probe where a full T+RH pair exists, else Davis (rain from the Davis gauge).
# MAGIC The forecast bias-correction target stays on the Davis station.

# COMMAND ----------

ids = ",".join(str(a) for a in AREA_IDS)

Q_MEAS = f"""
WITH base AS (
  SELECT area_id, calc_date, calc_hour,
    MAX(CASE WHEN data_type='TEMPERATURE' AND calc_type='AVG' THEN calc_phytech_result END) AS ath_t,
    MAX(CASE WHEN data_type='HUMIDITY'    AND calc_type='AVG' THEN calc_phytech_result END) AS ath_rh,
    MAX(CASE WHEN data_type='TEMPERATURE' AND calc_type='AVG' THEN calc_davis_result   END) AS dav_t,
    MAX(CASE WHEN data_type='HUMIDITY'    AND calc_type='AVG' THEN calc_davis_result   END) AS dav_rh,
    MAX(CASE WHEN data_type='RAIN'        AND calc_type='SUM' THEN calc_davis_result   END) AS dav_rain,
    MAX(CASE WHEN data_type='RAIN'        AND calc_type='SUM' THEN calc_phytech_result END) AS ath_rain
  FROM {TABLE}
  WHERE is_forecast=false AND calc_span='hourly' AND data_type IN ('TEMPERATURE','HUMIDITY','RAIN')
    AND area_id IN ({ids}) AND calc_date BETWEEN DATE('{SEASON_START}') AND DATE('{MEAS_END}')
  GROUP BY area_id, calc_date, calc_hour)
SELECT area_id, CAST(calc_date AS STRING) AS calc_date, calc_hour,
  ROUND(CASE WHEN ath_t IS NOT NULL AND ath_rh IS NOT NULL THEN ath_t  ELSE dav_t  END,2) AS t_air_c,
  ROUND(CASE WHEN ath_t IS NOT NULL AND ath_rh IS NOT NULL THEN ath_rh ELSE dav_rh END,2) AS rh_pct,
  ROUND(COALESCE(dav_rain, ath_rain),2) AS rain_mm
FROM base"""

Q_OVL = f"""
SELECT area_id, CAST(calc_date AS STRING) AS calc_date, calc_hour,
  ROUND(MAX(CASE WHEN calc_type='AVG' THEN calc_davis_result END),1) AS davis_rh,
  ROUND(MAX(CASE WHEN calc_type='AVG' THEN calc_ibm_result   END),1) AS ibm_rh
FROM {TABLE}
WHERE is_forecast=false AND calc_span='hourly' AND data_type='HUMIDITY' AND calc_type='AVG'
  AND area_id IN ({ids}) AND calc_date BETWEEN DATE('{OVL_START}') AND DATE('{MEAS_END}')
GROUP BY area_id, calc_date, calc_hour
HAVING davis_rh IS NOT NULL AND ibm_rh IS NOT NULL"""

Q_FC = f"""
SELECT area_id, CAST(calc_date AS STRING) AS calc_date, calc_hour,
  ROUND(MAX(CASE WHEN data_type='HUMIDITY'    AND calc_type='AVG' THEN calc_ibm_result END),1) AS rh,
  ROUND(MAX(CASE WHEN data_type='RAIN'        AND calc_type='SUM' THEN calc_ibm_result END),1) AS rain,
  ROUND(MAX(CASE WHEN data_type='CLOUD_COVER' AND calc_type='AVG' THEN calc_ibm_result END),1) AS cloud,
  ROUND(MAX(CASE WHEN data_type='WIND_SPEED'  AND calc_type='AVG' THEN calc_ibm_result END),1) AS wind
FROM {TABLE}
WHERE is_forecast=true AND calc_span='hourly' AND data_type IN ('HUMIDITY','RAIN','CLOUD_COVER','WIND_SPEED')
  AND area_id IN ({ids}) AND calc_date BETWEEN DATE('{FC_START}') AND DATE('{FC_END}')
GROUP BY area_id, calc_date, calc_hour"""

Q_DLY = f"""
SELECT area_id, CAST(calc_date AS STRING) AS calc_date,
  ROUND(MAX(CASE WHEN calc_type='MAX' THEN calc_ibm_result END),1) AS tmax,
  ROUND(MAX(CASE WHEN calc_type='MIN' THEN calc_ibm_result END),1) AS tmin
FROM {TABLE}
WHERE is_forecast=true AND calc_span='daily' AND data_type='TEMPERATURE'
  AND area_id IN ({ids}) AND calc_date BETWEEN DATE('{FC_START}') AND DATE('{FC_END}')
GROUP BY area_id, calc_date"""

Q_ATH = f"""
SELECT area_id,
  ROUND(SUM(CASE WHEN ath_t IS NOT NULL AND ath_rh IS NOT NULL THEN 1 ELSE 0 END)/COUNT(*),3) AS ath_frac
FROM (
  SELECT area_id, calc_date, calc_hour,
    MAX(CASE WHEN data_type='TEMPERATURE' AND calc_type='AVG' THEN calc_phytech_result END) AS ath_t,
    MAX(CASE WHEN data_type='HUMIDITY'    AND calc_type='AVG' THEN calc_phytech_result END) AS ath_rh
  FROM {TABLE}
  WHERE is_forecast=false AND calc_span='hourly' AND data_type IN ('TEMPERATURE','HUMIDITY')
    AND area_id IN ({ids}) AND calc_date BETWEEN DATE('{SEASON_START}') AND DATE('{MEAS_END}')
  GROUP BY area_id, calc_date, calc_hour)
GROUP BY area_id"""

def write_mcp(pdf, path):
    """Serialize a pandas frame into the {manifest,result} shape the pipeline's loader reads."""
    cols = list(pdf.columns); arr = []
    for row in pdf.itertuples(index=False):
        vals = []
        for v in row:
            if v is None or (isinstance(v, float) and pd.isna(v)): vals.append({})
            else: vals.append({"str": str(v)})
        arr.append({"values": vals})
    json.dump({"manifest": {"schema": {"columns": [{"name": c} for c in cols]}},
               "result": {"data_typed_array": arr}}, open(path, "w"))

import pandas as pd
meas_pdf = spark.sql(Q_MEAS).toPandas(); write_mcp(meas_pdf, WORKDIR + "/meas.json")
ovl_pdf  = spark.sql(Q_OVL ).toPandas(); write_mcp(ovl_pdf,  WORKDIR + "/ovl.json")
fc_pdf   = spark.sql(Q_FC  ).toPandas(); write_mcp(fc_pdf,   WORKDIR + "/fc.json")
dly_pdf  = spark.sql(Q_DLY ).toPandas(); write_mcp(dly_pdf,  WORKDIR + "/dly.json")
ath_pdf  = spark.sql(Q_ATH ).toPandas()
PARAMS["ath_frac"] = {str(int(r.area_id)): float(r.ath_frac) for r in ath_pdf.itertuples() if r.ath_frac and r.ath_frac > 0}
json.dump(PARAMS, open(WORKDIR + "/_params.json", "w"))
print("rows:", dict(meas=len(meas_pdf), ovl=len(ovl_pdf), fc=len(fc_pdf), dly=len(dly_pdf)))
print("ATH blocks (>=0.5 use ATH):", {k: v for k, v in PARAMS["ath_frac"].items() if v >= 0.5})

# COMMAND ----------

# MAGIC %md ### 3 · Chart.js (inlined into the HTML so the report opens offline)

# COMMAND ----------

CHART_URL = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.js"
dst = WORKDIR + "/vendor/package/dist/chart.umd.js"
try:
    urllib.request.urlretrieve(CHART_URL, dst)
    print("chart.umd.js fetched,", os.path.getsize(dst), "bytes")
except Exception as e:
    # fallback: a copy committed next to the notebook, if the cluster has no egress
    src = os.path.join(SRC_DIR, "vendor/package/dist/chart.umd.js")
    if os.path.exists(src): shutil.copy(src, dst); print("chart.umd.js copied from repo")
    else: raise RuntimeError("chart.umd.js unavailable: no egress and no committed copy — "
                             "commit vendor/package/dist/chart.umd.js next to the notebook") from e

# COMMAND ----------

# MAGIC %md ### 4 · Run the LWD pipeline (compute → build HTML)

# COMMAND ----------

def run(mod):
    r = subprocess.run([sys.executable, "-I", mod], cwd=WORKDIR, capture_output=True, text=True)
    print("———", mod, "———"); print((r.stdout or "").strip()[-1500:])
    if r.returncode != 0:
        print(r.stderr[-3000:]); raise RuntimeError(mod + " failed")

for mod in ["season_compute.py", "pipeline_all.py", "build_overview_interactive.py", "build_pdfs2.py"]:
    run(mod)

SUMMARY_HTML = WORKDIR + "/Leaf Wetness - All farms summary (interactive).html"
assert os.path.exists(SUMMARY_HTML), "summary HTML not produced"
print("\nper-farm reports:", len(os.listdir(WORKDIR + "/farm_html")), "| summary bytes:", os.path.getsize(SUMMARY_HTML))

# COMMAND ----------

# MAGIC %md ### 5 · Bundle the download zip (summary + per-farm reports)

# COMMAND ----------

import io, zipfile
BODY_HTML = open(SUMMARY_HTML, encoding="utf-8").read()
REPORT_NAME = f"Select Harvests - Leaf Wetness - {GENERATED}"
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr(f"{REPORT_NAME}/Leaf Wetness - All farms summary (interactive).html", BODY_HTML)
    z.writestr(f"{REPORT_NAME}/_ALL FARMS overview.html", open(WORKDIR + "/all_farms_overview.html", encoding="utf-8").read())
    for fn in sorted(os.listdir(WORKDIR + "/farm_html")):
        z.writestr(f"{REPORT_NAME}/per-farm/{fn}", open(WORKDIR + "/farm_html/" + fn, encoding="utf-8").read())
ZIP_BYTES = buf.getvalue()
ZIP_NAME = REPORT_NAME + ".zip"
print(ZIP_NAME, "→", round(len(ZIP_BYTES) / 1e6, 2), "MB  (8 MB publish limit)")

# COMMAND ----------

# MAGIC %md ### 6 · Publish to the Personal Area (Route A)
# MAGIC `dry_run=true` runs the checks and publishes **nothing**. Flip the `dry_run` widget to `false` for the DEV publish,
# MAGIC and only set `env=prod` with real recipients after an explicit OK.

# COMMAND ----------

sys.path.append("/Workspace/Shared/report_publisher")
from publisher import publish_report   # publish_report(title, body_html, recipients, attachments, env, dry_run)

SUBJECT = f"Leaf Wetness — Select Harvests ({MEAS_START} to {FC_END})"
res = publish_report(
    title       = SUBJECT,
    body_html   = BODY_HTML,                                   # the all-farms interactive summary
    recipients  = RECIPIENTS,                                  # existing Phytoweb users only
    attachments = [(ZIP_NAME, ZIP_BYTES, "application/zip")],  # the download bundle (>=1 file required)
    env         = ENV,                                         # "prod" only after an explicit OK
    dry_run     = DRY_RUN,
)
print(res)

# COMMAND ----------

# MAGIC %md
# MAGIC ### Notes
# MAGIC - **Bunargool (7680):** its ATH probe reads ~25 pts wetter than the Davis station and is ≥95% RH over half the season — likely a wet microsite or a probe needing calibration, so its measured wet-hours run high. Verify the sensor before acting on that block (or drop 7680 from `area_ids`, or lower its weight, to fall back to Davis).
# MAGIC - The index is **not** validated against a leaf-wetness sensor — treat it as a risk index.
# MAGIC - At least one attachment is mandatory (the dry run does **not** catch an empty attachment list). Recipients must be existing Phytoweb users or the whole publish fails.
# MAGIC - Never also email the report; publishing already emails the grower a deep link.
