# Databricks notebook source
# MAGIC %md
# MAGIC # Plot data report → Phytoweb Personal Area
# MAGIC Pulls dendrometer, soil, irrigation and weather data for one or more plots from `prod.gold`, checks sensor
# MAGIC health, links each dendrometer to its soil and irrigation sensors, builds **one Excel file with a tab per report
# MAGIC type**, and publishes it to the recipients' Personal Area (sender: reports@phytech.com).
# MAGIC
# MAGIC All settings are widgets, so a Job can override them as **job parameters**:
# MAGIC
# MAGIC | Parameter | Example | Meaning |
# MAGIC |---|---|---|
# MAGIC | `plot_ids` | `61364` or `61364,238728` | Comma-separated plot ids. May be blank when `sensor_sheet_url` is set (plots are taken from the listed sensors) |
# MAGIC | `sensor_sheet_url` | `https://docs.google.com/spreadsheets/d/…/edit` | Optional Google Sheet (shared *Anyone with the link – Viewer*) listing the sensors to include, one tab per sensor kind |
# MAGIC | `sensor_sheet_tabs` | `plant,soil,irrigation` | Tabs to read. Kind comes from the tab name (plant/dendro → dendrometer, soil → soil, irrigation/pressure/flow → irrigation). Each tab needs a `sensor id` column; other columns (site, project, sample, slot …) are carried into the report |
# MAGIC | `report_types` | `all` or `sensor_health,daily_plant` | Excel tabs to include (list below) |
# MAGIC | `recipients` | `ido.g@phytech.com,someone@phytech.com` | Comma-separated emails; all must be Phytoweb users |
# MAGIC | `season_start` | `2026-01-01` (blank = 1 Jan this year) | First date pulled |
# MAGIC | `report_name` | `Gilat lysimeter data` | Title in the Personal Area (date is appended) |
# MAGIC | `env` / `dry_run` | `dev` / `true` | Phytoweb environment; `true` = checks only, nothing is published |
# MAGIC | `analysis_days` | `7` | Window for health, alerts, linked irrigation/soil and MDS/growth vs normal |
# MAGIC | `z_threshold` | `3` | Robust z-score above which a dendrometer is listed as abnormal |
# MAGIC | `valves` | `V1-N1:869116:88254:90939:1187661,…` (default = the 13 Gilat Citrus NPK valves) | Valves for the `daily_irrigation_valves` tab, as `name:project_id:valve_id:flow_id:line_sensor_id`, comma-separated. Blank = tab skipped |
# MAGIC | `hourly_days` | `90` (0 = whole season) | Days of hourly dendrometer and fruit data in the Excel file |
# MAGIC | `hourly_soil_days` | `30` (0 = whole season) | Days of hourly soil data. If the file would pass the 8 MB limit it is shortened automatically (hourly soil and fruit first, then hourly dendrometers, then daily) and the report says so |
# MAGIC
# MAGIC Report types (Excel tabs): `sensor_health, alerts, sensor_map, hourly_dendrometer, hourly_soil, hourly_fruit,
# MAGIC daily_plant, daily_soil, daily_irrigation_sensors, daily_fruit, daily_irrigation, daily_weather`
# MAGIC
# MAGIC With a sheet, a kind whose tab is missing is not filtered (all sensors of that kind on the plots are used).
# MAGIC Every table carries `plot_id` and `plot_name`.

# COMMAND ----------

# MAGIC %pip install -q xlsxwriter
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import datetime as dt

ALL_TYPES = ["sensor_health", "alerts", "sensor_map", "hourly_dendrometer", "hourly_soil", "hourly_fruit",
             "daily_plant", "daily_soil", "daily_irrigation_sensors", "daily_irrigation_valves", "daily_fruit",
             "daily_irrigation", "daily_weather"]

# the 5 original plots, then 8 olive plots (added 29 Dec 2026)
dbutils.widgets.text("plot_ids", "61364,219064,132073,251268,251269,87161,87159,93926,4003,72233,219061,219062,71593")
dbutils.widgets.text("sensor_sheet_url", "")
dbutils.widgets.text("sensor_sheet_tabs", "plant,soil,irrigation")
dbutils.widgets.text("report_types", "all")
dbutils.widgets.text("recipients", "ido.g@phytech.com")
dbutils.widgets.text("season_start", "")
dbutils.widgets.text("report_name", "Gilat lysimeter data")
dbutils.widgets.dropdown("env", "dev", ["dev", "prod"])
dbutils.widgets.text("dry_run", "true")
dbutils.widgets.text("analysis_days", "7")
dbutils.widgets.text("z_threshold", "3")
dbutils.widgets.text("hourly_days", "90")
dbutils.widgets.text("hourly_soil_days", "30")
dbutils.widgets.text("valves", ",".join([
    "V1-N1:869116:88254:90939:1187661", "V2-N2:869118:88257:91956:1187562", "V3-NPK:872987:88258:91957:1187659",
    "V4-N4:869122:88259:91958:1809682", "V5-N5:869119:88260:91959:1809671", "V6-P1:869121:88261:91960:1187663",
    "V7-P2:869120:88262:91961:1809861", "V8-P4:869124:88263:91962:1809878", "V9-P5:869125:88264:91963:1809683",
    "V10-K1:869126:88265:91964:1187509", "V11-K2:869128:88266:91965:1187627", "V12-K4:869127:88267:91966:1187458",
    "V13-K5:869253:88268:91967:1809866"]))

def _list(name):
    return [x.strip() for x in dbutils.widgets.get(name).replace(";", ",").split(",") if x.strip()]

PLOT_IDS     = [int(x) for x in _list("plot_ids")]
_types       = [t.lower() for t in _list("report_types")]
REPORT_TYPES = ALL_TYPES if (not _types or "all" in _types) else _types
RECIPIENTS   = sorted({e.lower() for e in _list("recipients")})
SEASON_START = dbutils.widgets.get("season_start").strip() or f"{dt.date.today().year}-01-01"
REPORT_NAME  = dbutils.widgets.get("report_name").strip() or "Plot data report"
ENV          = dbutils.widgets.get("env")
DRY_RUN      = dbutils.widgets.get("dry_run").strip().lower() not in ("false", "0", "no")
WIN          = int(dbutils.widgets.get("analysis_days") or 7)
Z_FLAG       = float(dbutils.widgets.get("z_threshold") or 3)
HOURLY_DAYS  = int(dbutils.widgets.get("hourly_days") or 0)      # 0 = whole season
HOURLY_SOIL_DAYS = int(dbutils.widgets.get("hourly_soil_days") or 0)   # 0 = whole season
VALVES = []                                                       # (name, project_id, valve_id, flow_id, line_sensor_id)
for item in _list("valves"):
    parts_ = [x.strip() for x in item.split(":")]
    assert len(parts_) == 5, f"valves entry '{item}' must be name:project_id:valve_id:flow_id:line_sensor_id"
    VALVES.append((parts_[0], *map(int, parts_[1:])))
if not VALVES and "daily_irrigation_valves" in REPORT_TYPES:
    REPORT_TYPES = [t for t in REPORT_TYPES if t != "daily_irrigation_valves"]
SHEET_URL    = dbutils.widgets.get("sensor_sheet_url").strip()
SHEET_TABS   = _list("sensor_sheet_tabs")

bad = [t for t in REPORT_TYPES if t not in ALL_TYPES]
assert RECIPIENTS, "recipients is empty"
assert not bad, f"Unknown report_types {bad}. Allowed: {ALL_TYPES} or 'all'"
dt.date.fromisoformat(SEASON_START)  # raises if the date is malformed

HOURLY_START = max(dt.date.fromisoformat(SEASON_START),
                   dt.date.today() - dt.timedelta(days=HOURLY_DAYS)).isoformat() if HOURLY_DAYS > 0 else SEASON_START
HOURLY_SOIL_START = max(dt.date.fromisoformat(SEASON_START),
                        dt.date.today() - dt.timedelta(days=HOURLY_SOIL_DAYS)).isoformat() if HOURLY_SOIL_DAYS > 0 else SEASON_START
G = "prod.gold"
KINDS = ("dendrometer", "soil", "irrigation")

# COMMAND ----------

# MAGIC %md ### Optional sensor list from a Google Sheet (read-only, via the public CSV export)

# COMMAND ----------

import re, io, urllib.request, urllib.parse
import pandas as pd

def _kind_of(tab, types):
    t = (tab or "").lower()
    if "plant" in t or "dendro" in t: return "dendrometer"
    if "soil" in t: return "soil"
    if any(k in t for k in ("irrig", "pressure", "flow", "valve", "water")): return "irrigation"
    ty = " ".join(types).lower()
    if "dendro" in ty: return "dendrometer"
    if any(k in ty for k in ("soil", "dfm", "smp", "probe")): return "soil"
    if any(k in ty for k in ("pressure", "flow", "valve")): return "irrigation"
    return "dendrometer"

def read_sheet_tab(url, tab):
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", url)
    assert m, f"sensor_sheet_url is not a Google Sheets link: {url}"
    base = f"https://docs.google.com/spreadsheets/d/{m.group(1)}"
    gid = re.search(r"[#&?]gid=(\d+)", url)
    if tab:
        csv_url = f"{base}/gviz/tq?tqx=out:csv&headers=1&sheet={urllib.parse.quote(tab)}"
    elif gid:
        csv_url = f"{base}/export?format=csv&gid={gid.group(1)}"
    else:
        csv_url = f"{base}/export?format=csv"
    try:
        with urllib.request.urlopen(csv_url, timeout=30) as r:
            raw = r.read().decode("utf-8-sig")
    except Exception as e:
        raise RuntimeError(f"Could not read tab '{tab}' of the sensor sheet ({e}). Check that it is shared as "
                           "'Anyone with the link – Viewer' and that this compute can reach docs.google.com.")
    if raw.lstrip()[:1] == "<":
        raise RuntimeError("Google returned a login page: share the sheet as 'Anyone with the link – Viewer'.")
    df = pd.read_csv(io.StringIO(raw), dtype=str).dropna(how="all")
    df.columns = [re.sub(r"[^0-9a-z]+", "_", str(c).strip().lower()).strip("_") or f"col{i}"
                  for i, c in enumerate(df.columns)]
    df = df.loc[:, ~df.columns.str.startswith("unnamed")]
    id_col = next((c for c in df.columns if c in ("sensor_id", "sensorid", "sensor", "dendrometer_id")), None) \
          or next((c for c in df.columns if "sensor" in c and "id" in c), None)
    if id_col is None:
        digits = {c: df[c].astype(str).str.fullmatch(r"\s*\d{6,8}\s*").mean() for c in df.columns}
        id_col = max(digits, key=digits.get) if digits and max(digits.values()) > 0.8 else None
    assert id_col, f"No sensor-id column in tab '{tab}'. Columns: {list(df.columns)}"
    df["sensor_id"] = pd.to_numeric(df[id_col].astype(str).str.strip(), errors="coerce")
    df = df[df["sensor_id"].notna()].copy()
    df["sensor_id"] = df["sensor_id"].astype(int)
    extra = [c for c in df.columns if c not in ("sensor_id", id_col)]
    clash = {"plot_id", "plot_name", "kind", "project_id", "treatment", "valve", "first_date", "last_date",
             "sheet_label", "health", "issues", "group"}
    df = df.rename(columns={c: f"sheet_{c}" for c in extra if c in clash})
    extra = [f"sheet_{c}" if c in clash else c for c in extra]
    types = df["sensor_type"].dropna().unique().tolist() if "sensor_type" in df.columns else []
    df["kind"] = _kind_of(tab, types)
    return df[["sensor_id", "kind"] + extra]

SHEET, SHEET_EXTRA = None, []
LISTED = {k: None for k in KINDS}        # kind -> list of sensor ids, or None = no filter for that kind
if SHEET_URL:
    parts = [read_sheet_tab(SHEET_URL, t) for t in (SHEET_TABS or [""])]
    SHEET = pd.concat(parts, ignore_index=True).drop_duplicates("sensor_id")
    SHEET_EXTRA = [c for c in dict.fromkeys(c for p in parts for c in p.columns) if c not in ("sensor_id", "kind")]
    # short label for column names: sample + slot when present (e.g. "lys12-2"), else the other descriptive columns
    lab_cols = [c for c in ("sample", "slot") if c in SHEET_EXTRA] or \
               [c for c in SHEET_EXTRA if c not in ("site", "project", "sensor_type")]
    SHEET["sheet_label"] = (SHEET[lab_cols].fillna("").astype(str)
                            .apply(lambda r: "-".join(v.replace(" ", "") for v in r if v), axis=1)) if lab_cols else ""
    for k in KINDS:
        ids = SHEET.loc[SHEET["kind"] == k, "sensor_id"].tolist()
        LISTED[k] = ids or None
    print("sensor sheet:", {k: (len(v) if v else "all") for k, v in LISTED.items()}, "| columns", SHEET_EXTRA)

def sf(kind, alias=""):
    """SQL filter on the sheet's sensor list for one kind (empty when that kind isn't listed)."""
    ids = LISTED.get(kind)
    return f" AND {alias}sensor_id IN ({','.join(map(str, ids))})" if ids else ""

if not PLOT_IDS:
    assert SHEET is not None, "Give plot_ids, or a sensor_sheet_url to take the plots from"
    PLOT_IDS = sorted({r.plot_id for r in spark.sql(f"""
        SELECT DISTINCT plot_id FROM {G}.gold_fact_phytechdb_plant_measurements WHERE date>='{SEASON_START}'{sf('dendrometer')}
        {"UNION SELECT DISTINCT plot_id FROM " + G + ".gold_fact_phytechdb_soil_measurements WHERE date>='" + SEASON_START + "'" + sf('soil') if LISTED['soil'] else ""}
        {"UNION SELECT DISTINCT plot_id FROM " + G + ".gold_fact_phytechdb_irrigation_measurements WHERE date>='" + SEASON_START + "'" + sf('irrigation') if LISTED['irrigation'] else ""}
        """).collect() if r.plot_id is not None})
    assert PLOT_IDS, "None of the sheet's sensors has data since season_start"

PLOTS = ",".join(map(str, PLOT_IDS))
MULTI = len(PLOT_IDS) > 1
print(f"plots={PLOT_IDS} | types={REPORT_TYPES} | recipients={RECIPIENTS} | from {SEASON_START} | env={ENV} | dry_run={DRY_RUN}")

# COMMAND ----------

# Fail early (with a clear list) if a recipient isn't a Phytoweb user
known = {r.e for r in spark.sql(f"""
    SELECT DISTINCT lower(user_email) e FROM {G}.gold_dim_phytechdb_users
    WHERE lower(user_email) IN ({','.join(repr(e) for e in RECIPIENTS)})""").collect()}
missing = [e for e in RECIPIENTS if e not in known]
assert not missing, f"Not Phytoweb users (create them via support@phytech.com or remove): {missing}"

plot_names = {r.plot_id: r.plot_name for r in spark.sql(
    f"SELECT plot_id, plot_name FROM {G}.gold_dim_phytechdb_plots WHERE plot_id IN ({PLOTS})").collect()}
missing_plots = [p for p in PLOT_IDS if p not in plot_names]
assert not missing_plots, f"Unknown plot_ids: {missing_plots}"

def with_plot_name(d):
    """Insert plot_name right after plot_id."""
    if "plot_id" not in d.columns or "plot_name" in d.columns:
        return d
    d = d.copy()
    d["plot_id"] = pd.to_numeric(d["plot_id"], errors="coerce").astype("Int64")
    d.insert(d.columns.get_loc("plot_id") + 1, "plot_name", d["plot_id"].map(lambda p: plot_names.get(int(p)) if pd.notna(p) else None))
    return d

# COMMAND ----------

# MAGIC %md ## 1. Queries

# COMMAND ----------

from pyspark.sql import functions as F

FLOW_IDS = ",".join(map(str, LISTED["irrigation"])) if LISTED["irrigation"] else ""

def sensor_map_pd():
    flow = f"""
      UNION ALL
      SELECT CAST(NULL AS INT) plot_id, sensor_id, CAST(NULL AS INT) project_id, component_id, 'irrigation',
             min(date), max(date)
      FROM {G}.gold_fact_phytechdb_flow_measurements WHERE date>='{SEASON_START}' AND sensor_id IN ({FLOW_IDS})
      GROUP BY sensor_id, component_id""" if FLOW_IDS else ""
    sm = spark.sql(f"""
    WITH s AS (
      SELECT plot_id, sensor_id, project_id, CAST(NULL AS BIGINT) component_id, 'dendrometer' AS kind,
             min(date) first_date, max(date) last_date
      FROM {G}.gold_fact_phytechdb_plant_measurements
      WHERE plot_id IN ({PLOTS}) AND date>='{SEASON_START}'{sf('dendrometer')} GROUP BY plot_id, sensor_id, project_id
      UNION ALL
      SELECT plot_id, sensor_id, project_id, CAST(NULL AS BIGINT), 'soil', min(date), max(date)
      FROM {G}.gold_fact_phytechdb_soil_measurements
      WHERE plot_id IN ({PLOTS}) AND date>='{SEASON_START}'{sf('soil')} GROUP BY plot_id, sensor_id, project_id
      UNION ALL
      SELECT plot_id, sensor_id, project_id, CAST(NULL AS BIGINT), 'fruit', min(date), max(date)
      FROM {G}.gold_fact_phytechdb_fruit_measurements
      WHERE plot_id IN ({PLOTS}) AND date>='{SEASON_START}' GROUP BY plot_id, sensor_id, project_id
      UNION ALL
      SELECT plot_id, sensor_id, CAST(NULL AS INT), component_id, 'irrigation', min(date), max(date)
      FROM {G}.gold_fact_phytechdb_irrigation_measurements
      WHERE plot_id IN ({PLOTS}) AND date>='{SEASON_START}'{sf('irrigation')} GROUP BY plot_id, sensor_id, component_id
      {flow}
    )
    SELECT s.plot_id, s.kind, s.sensor_id, s.project_id, s.component_id,
           coalesce(p.project_name, c.component_name) AS treatment, c.component_name AS valve,
           s.first_date, s.last_date
    FROM s
    LEFT JOIN {G}.gold_dim_phytechdb_projects p ON p.project_id = s.project_id
    LEFT JOIN {G}.gold_dim_phytechdb_components c ON c.component_id = s.component_id
    QUALIFY row_number() OVER (PARTITION BY s.kind, s.sensor_id ORDER BY s.last_date DESC) = 1
    ORDER BY plot_id, kind, treatment, sensor_id""").toPandas()
    if SHEET is not None:
        sm = sm.merge(SHEET.drop(columns=["kind"]), on="sensor_id", how="left")
    return sm

SMAP = sensor_map_pd()

def hourly_wide(table, value_col, kind, decimals):
    # column label: [<plot>_]<treatment>[_<sheet label>]_<sensor_id>
    lab = SMAP[SMAP["kind"] == kind].copy()
    if lab.empty:
        return pd.DataFrame({"timestamp_local": []})
    pieces = ([lab["plot_id"].astype("Int64").astype(str)] if MULTI else []) + [lab["treatment"].fillna("NA").astype(str)]
    if SHEET is not None:
        pieces.append(lab["sheet_label"].fillna("").astype(str))
    pieces.append(lab["sensor_id"].astype(str))
    lab["label"] = pd.concat(pieces, axis=1).apply(lambda r: "_".join(v for v in r if v), axis=1)
    labels = spark.createDataFrame(lab[["sensor_id", "label"]].astype({"sensor_id": "int64"}))
    long = spark.sql(f"""
      SELECT date_trunc('HOUR', timestamp_local) AS timestamp_local, sensor_id, round(avg({value_col}), {decimals}) AS v
      FROM {G}.{table} WHERE plot_id IN ({PLOTS}) AND date>='{HOURLY_START}'{sf(kind)} GROUP BY ALL
    """).join(labels, "sensor_id")
    cols = sorted(lab["label"].unique().tolist())
    return long.groupBy("timestamp_local").pivot("label", cols).agg(F.first("v")).orderBy("timestamp_local").toPandas()

# treatment-level tables only for the treatments of the listed dendrometers
proj = f"""
FROM {G}.gold_fact_phytechdb_project_calculations c
LEFT JOIN {G}.gold_dim_phytechdb_projects p USING (project_id)
WHERE c.plot_id IN ({PLOTS}) AND c.date>='{SEASON_START}'
""" + (f"""  AND c.project_id IN (SELECT DISTINCT project_id FROM {G}.gold_fact_phytechdb_plant_measurements
                       WHERE plot_id IN ({PLOTS}) AND date>='{SEASON_START}'{sf('dendrometer')})
""" if LISTED["dendrometer"] else "")

# --- daily soil per sensor and depth (season) ---
_soil = None
def soil_daily():
    global _soil
    if _soil is None:
        _soil = spark.sql(f"""
            SELECT m.plot_id, m.sensor_id, p.project_name AS treatment, m.date, m.depth_cm,
                   round(avg(m.moisture),2) AS moisture, round(avg(m.temperature),2) AS soil_temp_c,
                   round(avg(m.EC),3) AS ec, count(*) AS readings
            FROM {G}.gold_fact_phytechdb_soil_measurements m
            LEFT JOIN {G}.gold_dim_phytechdb_projects p USING (project_id)
            WHERE m.plot_id IN ({PLOTS}) AND m.date>='{SEASON_START}'{sf('soil', 'm.')}
            GROUP BY ALL
            HAVING count(m.moisture) + count(m.temperature) + count(m.EC) > 0
            ORDER BY m.plot_id, m.sensor_id, m.date, m.depth_cm""").toPandas()
    return _soil

# --- daily irrigation per irrigation sensor (pressure sensors + flow meters, season) ---
# "irrigation hours" = hours with flow > 0, or with pressure above 30 % of that sensor's 99th percentile.
_irr = None
def irr_daily():
    global _irr
    if _irr is None:
        flow = f"""
          UNION ALL
          SELECT 'flow' AS irr_type, sensor_id, CAST(NULL AS INT) AS plot_id, component_id, date, count(*) AS readings,
                 count(DISTINCT IF(flow_rate > 0, date_trunc('HOUR', timestamp_local), NULL)) AS irrigation_hours,
                 round(sum(volume), 1) AS volume, round(max(flow_rate), 1) AS max_flow_rate,
                 CAST(NULL AS DOUBLE) AS mean_pressure_on
          FROM {G}.gold_fact_phytechdb_flow_measurements
          WHERE date>='{SEASON_START}' AND sensor_id IN ({FLOW_IDS})
          GROUP BY sensor_id, component_id, date""" if FLOW_IDS else ""
        _irr = spark.sql(f"""
          WITH pr AS (
            SELECT sensor_id, plot_id, component_id, timestamp_local, date, CAST(pressure AS DOUBLE) AS p
            FROM {G}.gold_fact_phytechdb_irrigation_measurements
            WHERE plot_id IN ({PLOTS}) AND date>='{SEASON_START}'{sf('irrigation')}),
          thr AS (SELECT sensor_id, 0.3 * percentile(p, 0.99) AS t FROM pr GROUP BY sensor_id),
          x AS (
            SELECT 'pressure' AS irr_type, pr.sensor_id, pr.plot_id, pr.component_id, pr.date, count(*) AS readings,
                   count(DISTINCT IF(pr.p > thr.t AND thr.t > 0, date_trunc('HOUR', pr.timestamp_local), NULL)) AS irrigation_hours,
                   CAST(NULL AS DOUBLE) AS volume, CAST(NULL AS DOUBLE) AS max_flow_rate,
                   round(avg(IF(pr.p > thr.t AND thr.t > 0, pr.p, NULL)), 1) AS mean_pressure_on
            FROM pr JOIN thr USING (sensor_id)
            GROUP BY pr.sensor_id, pr.plot_id, pr.component_id, pr.date
            {flow})
          SELECT x.plot_id, x.irr_type, x.sensor_id, c.component_name AS valve, x.date, x.readings, x.irrigation_hours,
                 x.volume, x.max_flow_rate, x.mean_pressure_on
          FROM x LEFT JOIN {G}.gold_dim_phytechdb_components c ON c.component_id = x.component_id
          ORDER BY x.sensor_id, x.date""").toPandas()
    return _irr

BUILDERS = {
    "sensor_map": lambda: SMAP,
    "hourly_dendrometer": lambda: hourly_wide("gold_fact_phytechdb_plant_measurements", "plant_size", "dendrometer", 1),
    "hourly_fruit":       lambda: hourly_wide("gold_fact_phytechdb_fruit_measurements", "fruit_size", "fruit", 2),
    "hourly_soil": lambda: spark.sql(f"""
        SELECT m.plot_id, date_trunc('HOUR', m.timestamp_local) AS timestamp_local, p.project_name AS treatment,
               m.sensor_id, m.depth_cm, round(avg(m.moisture),3) AS moisture,
               round(avg(m.temperature),2) AS soil_temp_c, round(avg(m.EC),3) AS ec
        FROM {G}.gold_fact_phytechdb_soil_measurements m
        LEFT JOIN {G}.gold_dim_phytechdb_projects p USING (project_id)
        WHERE m.plot_id IN ({PLOTS}) AND m.date>='{HOURLY_SOIL_START}'{sf('soil', 'm.')}
        GROUP BY ALL HAVING count(m.moisture) + count(m.temperature) + count(m.EC) > 0
        ORDER BY plot_id, timestamp_local, treatment, sensor_id, depth_cm""").toPandas(),
    "daily_plant": lambda: spark.sql(f"""
        SELECT c.plot_id, c.date, p.project_name AS treatment, c.sensor_id, c.mds AS mds_um, c.growth AS growth_um,
               round(c.average,1) AS size_avg_um, c.minimum AS size_min_um, c.maximum AS size_max_um,
               array_join(c.statuses, ',') AS statuses
        FROM {G}.gold_fact_phytechdb_sensor_calculations c
        LEFT JOIN {G}.gold_dim_phytechdb_projects p USING (project_id)
        WHERE c.plot_id IN ({PLOTS}) AND c.date>='{SEASON_START}' AND c.sensor_category='Plant'{sf('dendrometer', 'c.')}
        ORDER BY c.plot_id, c.date, treatment, c.sensor_id""").toPandas(),
    "daily_soil": soil_daily,
    "daily_irrigation_sensors": irr_daily,
    "daily_fruit": lambda: spark.sql(f"""
        SELECT c.plot_id, c.date, p.project_name AS treatment, c.project_id, c.fruit_size AS fruit_size_mm,
               c.fruit_growth AS fruit_growth_mm, c.fruit_growth_7d AS fruit_growth_7d_mm, c.fruit_target AS fruit_target_mm
        {proj} AND (c.fruit_size IS NOT NULL OR c.fruit_growth IS NOT NULL)
        ORDER BY c.plot_id, c.date, treatment""").toPandas(),
    "daily_irrigation": lambda: spark.sql(f"""
        SELECT c.plot_id, c.date, p.project_name AS treatment, c.project_id,
               round(c.irrigation_amount,2) AS irrigation_mm, round(c.irrigation_duration,2) AS irrigation_h,
               c.spans_on_date AS irrigation_events, round(c.recommendation,2) AS recommendation_mm,
               round(c.ET_sum,2) AS et0_mm, c.plant_status, c.mds AS mds_um, c.growth AS growth_um,
               round(c.root_zone_avg_sm_percent,1) AS root_zone_sm_pct
        {proj} ORDER BY c.plot_id, c.date, treatment""").toPandas(),
    "daily_weather": lambda: spark.sql(f"""
        SELECT plot_id, date, round(temp_min,1) temp_min_c, round(temp_avg,1) temp_avg_c, round(temp_max,1) temp_max_c,
               round(humidity_min,1) rh_min, round(humidity_avg,1) rh_avg, round(humidity_max,1) rh_max,
               round(0.6108*exp(17.27*temp_avg/(temp_avg+237.3))*(1-humidity_avg/100), 3) AS vpd_avg_kpa,
               round(WIND_SPEED_avg,2) wind_avg_ms, round(ET_sum,2) et0_mm, round(rain_daily_sum,1) rain_mm,
               temp_avg_source, ET_sum_source
        FROM {G}.gold_fact_phytechdb_climate_daily_plots
        WHERE plot_id IN ({PLOTS}) AND date>='{SEASON_START}' AND NOT coalesce(is_forecast, false)
        ORDER BY plot_id, date""").toPandas(),
}


# --- daily_irrigation_valves: one row per valve per local day, every day from the valve's first data to today ---
# events/start/end/duration from Phytech irrigation spans (an event counts on the day it starts); volume and flow from the
# line flow meter (by flow component, so replaced meters are included); pressure from the valve's pressure sensor during
# the events (first/last 5 min of events >= 20 min excluded). `complete` = day over, flow meter reported all day (first
# reading before 03:00, last after 21:00, no gap > 6 h), every event >= 15 min has >= 70 % of the expected 5-min flow
# readings, and - once the valve has a pressure sensor - the same for pressure (10-min readings).
VALVE_COLS = ["date", "valve_name", "valve_id", "flow_id", "line_sensor_id", "project_id", "events", "start", "end",
              "duration_min", "volume_L", "flow_mean_L_h", "flow_max_L_h", "pressure_mean_kPa", "pressure_min_kPa",
              "pressure_max_kPa", "complete"]

def valves_daily():
    if not VALVES:
        return pd.DataFrame(columns=VALVE_COLS)
    vals = ",\n    ".join(f"('{n.replace(chr(39), '')}', {p}, {v}, {f}, {l})" for n, p, v, f, l in VALVES)
    d = spark.sql(f"""
WITH v AS (
  SELECT * FROM VALUES
    {vals}
  AS v(valve_name, project_id, valve_id, flow_id, line_sensor_id)),
spans AS (
  SELECT s.valve_id, s.date, s.start_timestamp_local AS t_start, s.end_timestamp_local AS t_end, s.span_duration
  FROM {G}.gold_fact_phytechdb_irrigation_spans s JOIN v USING (valve_id)),
flow AS (
  SELECT f.component_id AS flow_id, f.sensor_id, f.date, f.timestamp_local AS t, f.volume, f.flow_rate,
         (unix_timestamp(f.timestamp_local) - unix_timestamp(lag(f.timestamp_local)
            OVER (PARTITION BY f.component_id ORDER BY f.timestamp_local))) / 60 AS gap_min
  FROM {G}.gold_fact_phytechdb_flow_measurements f JOIN v ON f.component_id = v.flow_id
  WHERE f.sensor_type_id = 133),
pres AS (
  SELECT m.component_id AS valve_id, m.date, m.timestamp_local AS t, CAST(m.pressure AS DOUBLE) AS kpa,
         (unix_timestamp(m.timestamp_local) - unix_timestamp(lag(m.timestamp_local)
            OVER (PARTITION BY m.component_id ORDER BY m.timestamp_local))) / 60 AS gap_min
  FROM {G}.gold_fact_phytechdb_irrigation_measurements m JOIN v ON m.component_id = v.valve_id
  WHERE m.pressure IS NOT NULL),
first_day AS (
  SELECT valve_id, least(min(sd), min(fd)) AS d0, min(pd) AS p0 FROM (
    SELECT valve_id, date sd, CAST(NULL AS DATE) fd, CAST(NULL AS DATE) pd FROM spans
    UNION ALL SELECT v.valve_id, CAST(NULL AS DATE), f.date, CAST(NULL AS DATE) FROM flow f JOIN v USING (flow_id)
    UNION ALL SELECT valve_id, CAST(NULL AS DATE), CAST(NULL AS DATE), date FROM pres) GROUP BY valve_id),
grid AS (
  SELECT v.*, d.date, fd.p0
  FROM v JOIN first_day fd USING (valve_id)
  LATERAL VIEW explode(sequence(fd.d0, current_date())) d AS date),
sp AS (
  SELECT valve_id, date, count(*) AS events, min(t_start) AS t_start, max(t_end) AS t_end,
         round(sum(span_duration) * 60) AS duration_min
  FROM spans GROUP BY valve_id, date),
fl AS (
  SELECT flow_id, date, max_by(sensor_id, t) AS flow_sensor, round(sum(volume), 1) AS volume_L,
         round(avg(IF(flow_rate > 0, flow_rate, NULL)), 1) AS flow_mean_L_h, round(max(flow_rate), 1) AS flow_max_L_h,
         (hour(min(t)) * 60 + minute(min(t))) <= 180 AND (hour(max(t)) * 60 + minute(max(t))) >= 1260
           AND max(coalesce(gap_min, 0)) <= 360 AS flow_ok
  FROM flow GROUP BY flow_id, date),
pr_on AS (
  SELECT s.valve_id, s.date, round(avg(p.kpa), 1) AS pressure_mean_kPa, round(min(p.kpa), 1) AS pressure_min_kPa,
         round(max(p.kpa), 1) AS pressure_max_kPa
  FROM spans s JOIN pres p ON p.valve_id = s.valve_id
   AND p.t BETWEEN CASE WHEN s.span_duration * 60 >= 20 THEN s.t_start + INTERVAL 5 MINUTES ELSE s.t_start END
               AND CASE WHEN s.span_duration * 60 >= 20 THEN s.t_end - INTERVAL 5 MINUTES ELSE s.t_end END
  GROUP BY s.valve_id, s.date),
span_cov AS (
  SELECT s.valve_id, s.date, s.t_start, s.span_duration * 12 AS expected, count(DISTINCT f.t) AS n_flow
  FROM spans s JOIN v ON v.valve_id = s.valve_id
  LEFT JOIN flow f ON f.flow_id = v.flow_id AND f.t BETWEEN s.t_start AND s.t_end + INTERVAL 5 MINUTES
  WHERE s.span_duration * 60 >= 15
  GROUP BY s.valve_id, s.date, s.t_start, s.span_duration),
span_pcov AS (
  SELECT s.valve_id, s.date, s.t_start, count(DISTINCT p.t) AS n_pres
  FROM spans s LEFT JOIN pres p ON p.valve_id = s.valve_id AND p.t BETWEEN s.t_start AND s.t_end + INTERVAL 10 MINUTES
  WHERE s.span_duration * 60 >= 15
  GROUP BY s.valve_id, s.date, s.t_start),
cov AS (
  SELECT c.valve_id, c.date, min(c.n_flow / c.expected) AS flow_cov, min(pc.n_pres / (c.expected / 2)) AS pres_cov
  FROM span_cov c JOIN span_pcov pc USING (valve_id, date, t_start)
  GROUP BY c.valve_id, c.date),
pr_ok AS (
  SELECT valve_id, date,
         (hour(min(t)) * 60 + minute(min(t))) <= 180 AND (hour(max(t)) * 60 + minute(max(t))) >= 1260
           AND max(coalesce(gap_min, 0)) <= 360 AS pressure_ok
  FROM pres GROUP BY valve_id, date)
SELECT g.date, g.valve_name, g.valve_id, g.flow_id, coalesce(fl.flow_sensor, g.line_sensor_id) AS line_sensor_id,
       g.project_id, coalesce(sp.events, 0) AS events,
       date_format(sp.t_start, 'HH:mm') AS start, date_format(sp.t_end, 'HH:mm') AS `end`,
       CAST(coalesce(sp.duration_min, 0) AS INT) AS duration_min, fl.volume_L, fl.flow_mean_L_h, fl.flow_max_L_h,
       pr.pressure_mean_kPa, pr.pressure_min_kPa, pr.pressure_max_kPa,
       (g.date < current_date() AND coalesce(fl.flow_ok, false) AND coalesce(cv.flow_cov, 1) >= 0.7
        AND (g.p0 IS NULL OR g.date < g.p0 OR (coalesce(po.pressure_ok, false) AND coalesce(cv.pres_cov, 1) >= 0.7))) AS complete
FROM grid g
LEFT JOIN sp       ON sp.valve_id = g.valve_id AND sp.date = g.date
LEFT JOIN fl       ON fl.flow_id = g.flow_id AND fl.date = g.date
LEFT JOIN pr_on pr ON pr.valve_id = g.valve_id AND pr.date = g.date
LEFT JOIN pr_ok po ON po.valve_id = g.valve_id AND po.date = g.date
LEFT JOIN cov cv   ON cv.valve_id = g.valve_id AND cv.date = g.date
ORDER BY g.date, g.valve_id""").toPandas()
    return d[VALVE_COLS]

BUILDERS["daily_irrigation_valves"] = valves_daily

# --- inputs for the analysis (small) ---
calc = spark.sql(f"""
    SELECT c.plot_id, c.sensor_id, p.project_name AS treatment, c.date, c.mds, c.growth,
           array_join(c.statuses, ',') AS statuses
    FROM {G}.gold_fact_phytechdb_sensor_calculations c
    LEFT JOIN {G}.gold_dim_phytechdb_projects p USING (project_id)
    WHERE c.plot_id IN ({PLOTS}) AND c.sensor_category='Plant'{sf('dendrometer', 'c.')}
      AND c.date >= date_sub(current_date(), {WIN + 21 + 3})""").toPandas()

proj_irr = spark.sql(f"""
    SELECT c.project_id, round(sum(c.irrigation_amount), 1) AS treatment_irrigation_mm
    FROM {G}.gold_fact_phytechdb_project_calculations c
    WHERE c.plot_id IN ({PLOTS}) AND c.date > date_sub(current_date(), {WIN + 1}) AND c.date < current_date()
    GROUP BY c.project_id""").toPandas()

alerts_df = spark.sql(f"""
    SELECT 'valve' AS source, a.plot_id, coalesce(v.component_name, CAST(a.valve_id AS STRING)) AS name,
           a.alert_type, a.date, a.local_timestamp, a.is_active,
           round(CAST(get_json_object(a.extra_data, '$.value') AS DOUBLE), 1) AS value,
           round(CAST(get_json_object(a.extra_data, '$.threshold') AS DOUBLE), 1) AS threshold
    FROM {G}.gold_fact_phytechdb_alerts_valves a
    LEFT JOIN {G}.gold_dim_phytechdb_components v ON v.component_id = a.valve_id
    WHERE a.plot_id IN ({PLOTS}) AND a.date >= '{SEASON_START}' AND a.alert_type <> 'IRRIGATION_START_STOP'
    UNION ALL
    SELECT 'project', a.plot_id, coalesce(p.project_name, CAST(a.project_id AS STRING)), a.alert_type, a.date,
           a.local_timestamp, a.is_active,
           round(CAST(get_json_object(a.extra_data, '$.value') AS DOUBLE), 1),
           round(CAST(get_json_object(a.extra_data, '$.threshold') AS DOUBLE), 1)
    FROM {G}.gold_fact_phytechdb_alerts_projects a
    LEFT JOIN {G}.gold_dim_phytechdb_projects p USING (project_id)
    WHERE a.plot_id IN ({PLOTS}) AND a.date >= '{SEASON_START}'
    ORDER BY date DESC, source, name""").toPandas()

SOIL_D, IRR_D = soil_daily(), irr_daily()

# COMMAND ----------

# MAGIC %md ## 2. Sensor health, linking, alerts and MDS / growth vs normal
# MAGIC * **Faulty**: no data ≥2 days (or none this season), and per kind – dendrometer: a `FAIL_*` status (except
# MAGIC   calibration day), `LOW_BATTERY`, `SELF_SHUTDOWN`, `EXCLUDED_FROM_CALC`, or no valid MDS in the window;
# MAGIC   soil: no moisture readings in the window. **Warning**: close to max-out, near low battery, calibration day,
# MAGIC   recently installed, <4 valid days; irrigation sensor with readings but no irrigation detected.
# MAGIC * **Links**: within the same group (sheet `site`+`project` when present, else the plot), a dendrometer is linked to
# MAGIC   soil sensors of the same Phytech project (else all soil sensors of the group) and to irrigation sensors whose
# MAGIC   valve/meter name matches its treatment (e.g. `Flow (V12 - K4)` ↔ `V12-K4`; else all irrigation sensors of the group).
# MAGIC * **Normal** = median of healthy dendrometers; abnormal = robust z ≥ `z_threshold` vs treatment peers
# MAGIC   (plot when <5 healthy peers).

# COMMAND ----------

import numpy as np

BASE_DAYS, MIN_PEERS = 21, 5
today = pd.Timestamp(dt.date.today())
win_start = today - pd.Timedelta(days=WIN)

# ---------- one row per sensor (dendrometer / soil / irrigation) ----------
sens = SMAP[SMAP["kind"].isin(KINDS)].copy()
sens["last_date"] = pd.to_datetime(sens["last_date"])
if SHEET is not None:
    absent = SHEET[~SHEET["sensor_id"].isin(sens["sensor_id"])]
    if len(absent):
        print(f"{len(absent)} listed sensors have no data since {SEASON_START}: {absent['sensor_id'].tolist()}")
    sens = pd.concat([sens, absent], ignore_index=True)
    # sensors without a filter for their kind: keep only the recently active ones
    unlisted = sens["kind"].map(lambda k: LISTED.get(k) is None)
    sens = sens[~unlisted | (sens["last_date"] >= today - pd.Timedelta(days=30))]
else:
    sens = sens[sens["last_date"] >= today - pd.Timedelta(days=30)]
sens = sens.rename(columns={"last_date": "last_data_date"})

# group used for linking: sheet site+project when available, else the plot
GROUP_COLS = [c for c in ("site", "project") if c in SHEET_EXTRA]
if GROUP_COLS:
    sens["group"] = sens[GROUP_COLS].fillna("").astype(str).agg(" / ".join, axis=1).replace({" / ": np.nan, "": np.nan})
else:
    sens["group"] = np.nan
plot_group = sens.dropna(subset=["group", "plot_id"]).groupby("plot_id")["group"].agg(lambda s: s.mode().iat[0])
sens["group"] = sens["group"].fillna(sens["plot_id"].map(plot_group))
sens["group"] = sens["group"].fillna("plot " + sens["plot_id"].astype("Int64").astype(str))
group_plot = sens.dropna(subset=["plot_id"]).groupby("group")["plot_id"].agg(lambda s: s.mode().iat[0])
sens["plot_id"] = sens["plot_id"].fillna(sens["group"].map(group_plot))   # flow meters have no plot of their own

# ---------- dendrometer metrics ----------
calc["date"] = pd.to_datetime(calc["date"])
calc["ld"] = calc.groupby("plot_id")["date"].transform("max")
calc["recent"] = calc["date"] > calc["ld"] - pd.Timedelta(days=WIN)
calc["base"] = (~calc["recent"]) & (calc["date"] > calc["ld"] - pd.Timedelta(days=WIN + BASE_DAYS))
latest = calc.sort_values("date").groupby("sensor_id").tail(1).set_index("sensor_id")
r, b = calc[calc["recent"]], calc[calc["base"]]
dm = pd.DataFrame({
    "last_statuses": latest["statuses"],
    "valid_days": r[r["mds"].notna()].groupby("sensor_id").size(),
    "mds_win": r.groupby("sensor_id")["mds"].mean(), "growth_win": r.groupby("sensor_id")["growth"].mean(),
    "mds_base": b.groupby("sensor_id")["mds"].mean(), "growth_base": b.groupby("sensor_id")["growth"].mean(),
})

# ---------- soil metrics: root-zone mean moisture (mean over depths), last day vs WIN days before ----------
sd = SOIL_D.copy()
sd["date"] = pd.to_datetime(sd["date"])
rz = sd.dropna(subset=["moisture"]).groupby(["sensor_id", "date"])["moisture"].mean().reset_index()
def _soil_stats(g):
    g = g.sort_values("date")
    last = g.iloc[-1]
    prev = g[g["date"] <= last["date"] - pd.Timedelta(days=WIN)]
    return pd.Series({"soil_valid_days": int((g["date"] > win_start).sum()),
                      "soil_moisture": round(last["moisture"], 1),
                      "soil_moisture_change": round(last["moisture"] - prev.iloc[-1]["moisture"], 1) if len(prev) else np.nan})
sm_stats = rz.groupby("sensor_id").apply(_soil_stats) if len(rz) else \
    pd.DataFrame(columns=["soil_valid_days", "soil_moisture", "soil_moisture_change"])

# ---------- irrigation-sensor metrics over the window ----------
idd = IRR_D.copy()
idd["date"] = pd.to_datetime(idd["date"])
iw = idd[idd["date"] > win_start]
ir_stats = iw.groupby("sensor_id").agg(irr_type=("irr_type", "first"), irr_readings=("readings", "sum"),
                                       irrigation_hours=("irrigation_hours", "sum"), irrigation_volume=("volume", "sum"),
                                       mean_pressure_on=("mean_pressure_on", "mean"))
ir_stats.loc[ir_stats["irr_type"] != "flow", "irrigation_volume"] = np.nan

health = sens.merge(dm, left_on="sensor_id", right_index=True, how="left") \
             .merge(sm_stats, left_on="sensor_id", right_index=True, how="left") \
             .merge(ir_stats, left_on="sensor_id", right_index=True, how="left")
for c in ("valid_days", "soil_valid_days", "irr_readings"):
    health[c] = health[c].fillna(0).astype(int)

FAULT = {"LOW_BATTERY", "SELF_SHUTDOWN", "EXCLUDED_FROM_CALC"}
WARN  = {"CLOSE_TO_MAX_OUT", "NEAR_TO_LOW_BATTERY", "FAIL_TECHICAL_CALIBRATION_DAY", "RECENTLY_INSTALLED"}

def classify(row):
    if pd.isna(row["last_data_date"]):
        return pd.Series({"health": "faulty", "issues": f"no data since {SEASON_START} – check the sensor id / installation"})
    faults, warns = [], []
    silent = (today - row["last_data_date"]).days
    if silent >= 2:
        faults.append(f"no data for {silent} days")
    if row["kind"] == "dendrometer":
        st = {s for s in str(row["last_statuses"] or "").split(",") if s and s != "nan"}
        faults += sorted(s for s in st if s in FAULT or (s.startswith("FAIL") and s not in WARN))
        warns += sorted(s for s in st if s in WARN)
        if row["valid_days"] == 0:
            faults.append(f"no valid MDS in {WIN} days")
        elif row["valid_days"] < 4:
            warns.append(f"only {row['valid_days']} valid days")
    elif row["kind"] == "soil":
        if row["soil_valid_days"] == 0:
            faults.append(f"no moisture readings in {WIN} days")
        elif row["soil_valid_days"] < 4:
            warns.append(f"only {row['soil_valid_days']} days with moisture")
    elif row["kind"] == "irrigation":
        if row["irr_readings"] > 0 and not (row["irrigation_hours"] > 0):
            warns.append(f"no irrigation detected in {WIN} days")
    return pd.Series({"health": "faulty" if faults else "warning" if warns else "ok", "issues": "; ".join(faults + warns)})

health[["health", "issues"]] = health.apply(classify, axis=1)

# ---------- link dendrometers to soil and irrigation sensors ----------
_norm = lambda s: re.sub(r"flow|valve|line|[^0-9a-z]", "", str(s).lower()) if pd.notna(s) else ""
good = health[health["health"] != "faulty"]
soil_s, irr_s = good[good["kind"] == "soil"], good[good["kind"] == "irrigation"]
irr_names = {sid: _norm(v if pd.notna(v) else t) for sid, v, t in
             zip(health["sensor_id"], health.get("valve", pd.Series(dtype=str)), health["treatment"])}

def link(row):
    out = {}
    s = soil_s[soil_s["group"] == row["group"]]
    if pd.notna(row.get("project_id")) and (s["project_id"] == row["project_id"]).any():
        s = s[s["project_id"] == row["project_id"]]
    i = irr_s[irr_s["group"] == row["group"]]
    t = _norm(row["treatment"])
    if t:
        m = i[i["sensor_id"].map(lambda x: irr_names.get(x, "") == t)]
        if len(m):
            i = m
    out["linked_soil"] = ",".join(map(str, s["sensor_id"])) or None
    out["linked_soil_moisture"] = round(s["soil_moisture"].mean(), 1) if len(s) else np.nan
    out["linked_soil_change"] = round(s["soil_moisture_change"].mean(), 1) if len(s) else np.nan
    out["linked_irrigation"] = ",".join(map(str, i["sensor_id"])) or None
    out["linked_irrigation_hours"] = round(i["irrigation_hours"].mean(), 1) if len(i) else np.nan
    out["linked_irrigation_volume"] = round(i["irrigation_volume"].mean(), 1) if len(i) and i["irrigation_volume"].notna().any() else np.nan
    out["linked_pressure_on"] = round(i["mean_pressure_on"].mean(), 1) if len(i) and i["mean_pressure_on"].notna().any() else np.nan
    return pd.Series(out)

LINK_COLS = ["linked_soil", "linked_soil_moisture", "linked_soil_change", "linked_irrigation",
             "linked_irrigation_hours", "linked_irrigation_volume", "linked_pressure_on"]
is_d = health["kind"] == "dendrometer"
for c in LINK_COLS:
    health[c] = np.nan
health[LINK_COLS] = health[LINK_COLS].astype(object)
if is_d.any():
    health.loc[is_d, LINK_COLS] = health[is_d].apply(link, axis=1)[LINK_COLS].values
health = health.merge(proj_irr, on="project_id", how="left")
health.loc[~is_d, "treatment_irrigation_mm"] = np.nan

# ---------- robust z vs peers (dendrometers only) ----------
ok = health[is_d & (health["health"] != "faulty") & health["mds_win"].notna()]
def robust(vals):
    med = vals.median(); mad = (vals - med).abs().median() * 1.4826
    return med, (mad if mad and not np.isnan(mad) else np.nan)
peer_stats = {}
for (plot, trt_), g in ok.groupby(["plot_id", "treatment"], dropna=False):
    peer_stats[(plot, trt_)] = g if len(g) >= MIN_PEERS else ok[ok["plot_id"] == plot]
for col in ("mds", "growth"):
    meds, zs = [], []
    for _, row in health.iterrows():
        if row["kind"] != "dendrometer":
            meds.append(np.nan); zs.append(np.nan); continue
        peers = peer_stats.get((row["plot_id"], row["treatment"]), ok[ok["plot_id"] == row["plot_id"]])
        med, mad = robust(peers[f"{col}_win"].dropna())
        meds.append(med)
        zs.append((row[f"{col}_win"] - med) / mad if pd.notna(row[f"{col}_win"]) and pd.notna(mad) else np.nan)
    health[f"{col}_peer_median"], health[f"{col}_z"] = meds, zs
health["abnormal"] = is_d & (health["health"] != "faulty") & \
    ((health["mds_z"].abs() >= Z_FLAG) | (health["growth_z"].abs() >= Z_FLAG))

for c in ("mds_win", "growth_win", "mds_base", "growth_base", "mds_peer_median", "growth_peer_median",
          "irrigation_hours", "irrigation_volume", "mean_pressure_on"):
    health[c] = pd.to_numeric(health[c], errors="coerce").round(1)
for c in ("mds_z", "growth_z"):
    health[c] = health[c].round(2)
front = ["plot_id", "group", "kind", "treatment"] + [c for c in SHEET_EXTRA if c in health.columns] + \
        ["sensor_id", "health", "issues", "last_data_date"]
health = with_plot_name(health[front + [c for c in health.columns if c not in front]]
                        .sort_values(["plot_id", "kind", "treatment", "sensor_id"]).reset_index(drop=True))

# ---------- sensor count per plot / kind / treatment ----------
counts_by_trt = (health.assign(reporting=health["last_data_date"] >= today - pd.Timedelta(days=1))
    .groupby(["plot_name", "kind", "treatment"], dropna=False)
    .agg(sensors=("sensor_id", "nunique"), reporting=("reporting", "sum"),
         ok=("health", lambda s: (s == "ok").sum()), warning=("health", lambda s: (s == "warning").sum()),
         faulty=("health", lambda s: (s == "faulty").sum()))
    .reset_index())

# ---------- treatment MDS / growth vs normal ----------
plot_norm = ok.groupby("plot_id").agg(mds_plot=("mds_win", "median"), growth_plot=("growth_win", "median"))
trt = (ok.groupby(["plot_id", "treatment"], dropna=False)
         .agg(n=("sensor_id", "size"), mds=("mds_win", "median"), growth=("growth_win", "median"),
              mds_base=("mds_base", "median"), growth_base=("growth_base", "median"))
         .reset_index().merge(plot_norm, on="plot_id"))
pct = lambda a, b: np.where(b > 0, (a / b - 1) * 100, np.nan)
trt["mds_vs_plot_%"]      = pct(trt["mds"], trt["mds_plot"])
trt["growth_vs_plot_%"]   = pct(trt["growth"], trt["growth_plot"])
trt["mds_vs_prev3w_%"]    = pct(trt["mds"], trt["mds_base"])
trt["growth_vs_prev3w_%"] = pct(trt["growth"], trt["growth_base"])
def trt_flag(x):
    f = []
    if x["mds_vs_plot_%"] >= 25:     f.append("MDS above normal")
    if x["mds_vs_plot_%"] <= -25:    f.append("MDS below normal")
    if x["growth_vs_plot_%"] <= -25: f.append("growth below normal")
    if x["mds_vs_prev3w_%"] >= 30:   f.append("MDS rising")
    return ", ".join(f) or "normal"
trt["assessment"] = trt.apply(trt_flag, axis=1) if len(trt) else []
trt = with_plot_name(trt.drop(columns=["mds_base", "growth_base", "mds_plot", "growth_plot"]).round(1))

# ---------- irrigation & soil linked to dendrometers, per treatment ----------
dl = health[(health["kind"] == "dendrometer") & (health["health"] != "faulty")].copy()
for c in LINK_COLS[1:3] + LINK_COLS[4:]:
    dl[c] = pd.to_numeric(dl[c], errors="coerce")
linked_trt = (dl.groupby(["plot_id", "treatment"], dropna=False)
    .agg(dendrometers=("sensor_id", "nunique"), mds=("mds_win", "median"),
         treatment_irrigation_mm=("treatment_irrigation_mm", "first"),
         irrigation_hours=("linked_irrigation_hours", "median"), irrigation_volume=("linked_irrigation_volume", "median"),
         pressure_on=("linked_pressure_on", "median"), soil_moisture=("linked_soil_moisture", "median"),
         soil_change=("linked_soil_change", "median"),
         irrigation_sensors=("linked_irrigation", lambda s: len({x for v in s.dropna() for x in str(v).split(",") if x})),
         soil_sensors=("linked_soil", lambda s: len({x for v in s.dropna() for x in str(v).split(",") if x})))
    .reset_index().round(1)) if len(dl) else pd.DataFrame()
linked_trt = with_plot_name(linked_trt) if len(linked_trt) else linked_trt

# ---------- alerts ----------
alerts_df["date"] = pd.to_datetime(alerts_df["date"])
recent_alerts = (alerts_df[alerts_df["date"] > win_start]
    .sort_values("local_timestamp")
    .groupby(["plot_id", "source", "name", "alert_type"])
    .agg(count=("alert_type", "size"), last=("date", "max"), last_value=("value", "last"), threshold=("threshold", "last"))
    .reset_index().sort_values(["count"], ascending=False))
if len(recent_alerts):
    recent_alerts["last"] = recent_alerts["last"].dt.date
recent_alerts = with_plot_name(recent_alerts)

print(f"health: {health.groupby(['kind', 'health']).size().to_dict()} | abnormal: {int(health['abnormal'].sum())} "
      f"| alerts in last {WIN} d: {int(recent_alerts['count'].sum()) if len(recent_alerts) else 0}")

# COMMAND ----------

pdfs = {}
for name in REPORT_TYPES:
    if name == "sensor_health":
        d = health
    elif name == "alerts":
        d = alerts_df.assign(date=alerts_df["date"].dt.date)
    else:
        d = BUILDERS[name]()
    if name == "daily_irrigation_valves":          # fixed portal format, exactly as specified
        pdfs[name] = d
        print(f"{name:26s} {len(d):>8,} rows x {len(d.columns)} cols")
        continue
    if "sensor_id" in d.columns and "plot_id" in d.columns and name != "sensor_health":
        d = d.copy()   # flow meters have no plot of their own: take it from the sensor's linking group
        d["plot_id"] = d["plot_id"].fillna(d["sensor_id"].map(health.drop_duplicates("sensor_id").set_index("sensor_id")["plot_id"]))
    if SHEET is not None and "sensor_id" in d.columns and name not in ("sensor_health", "sensor_map"):
        d = d.merge(SHEET[["sensor_id"] + SHEET_EXTRA], on="sensor_id", how="left")
    pdfs[name] = with_plot_name(d)
    print(f"{name:26s} {len(pdfs[name]):>8,} rows x {len(pdfs[name].columns)} cols")

# COMMAND ----------

# MAGIC %md ## 3. Excel attachment + Personal Area body + AI data guide

# COMMAND ----------

import io, html

today = dt.date.today()
plot_tag = "_".join(map(str, PLOT_IDS)) if len(PLOT_IDS) <= 3 else f"{len(PLOT_IDS)}plots"
XLSX_NAME = f"{REPORT_NAME.replace(' ', '_')}_{plot_tag}_{today:%Y-%m-%d}.xlsx"

def build_xlsx(tabs):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter", datetime_format="yyyy-mm-dd hh:mm", date_format="yyyy-mm-dd") as xw:
        for name, d in tabs.items():
            if d.empty:
                d = pd.DataFrame({"note": ["no data for these plots / sensors / dates"]})
            d.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            ws.freeze_panes(1, 1 if name in ("hourly_dendrometer", "hourly_fruit") else 0)
            ws.set_column(0, 2, 16)
    return buf.getvalue()

def trimmed(tabs, days, names, col):
    """Keep only the last `days` days of the given tabs (by `col`)."""
    cut = pd.Timestamp(today) - pd.Timedelta(days=days)
    out = dict(tabs)
    for n in names:
        if n in out and col in out[n].columns and len(out[n]):
            out[n] = out[n][pd.to_datetime(out[n][col]) >= cut]
    return out

# Fit the 8 MB Personal Area limit. Order: hourly soil/fruit first, then hourly dendrometers in 15-day steps, then daily tabs.
LIMIT = 7.3e6
HOURLY = [n for n in pdfs if n.startswith("hourly_")]
HSOIL  = [n for n in HOURLY if n != "hourly_dendrometer"]
HDEND  = [n for n in HOURLY if n == "hourly_dendrometer"]
DAILY = [n for n in pdfs if n.startswith("daily_") and n != "daily_irrigation_valves"]   # valves tab: always full history
SIZE_NOTES = []
tabs = dict(pdfs)
XLSX_BYTES = build_xlsx(tabs)
hdays0 = hdays = (today - dt.date.fromisoformat(HOURLY_START)).days
sdays0 = sdays = (today - dt.date.fromisoformat(HOURLY_SOIL_START)).days
while len(XLSX_BYTES) > LIMIT and HSOIL and sdays > 7:
    sdays = max(7, sdays // 2)
    tabs = trimmed(tabs, sdays, HSOIL, "timestamp_local")
    XLSX_BYTES = build_xlsx(tabs)
while len(XLSX_BYTES) > LIMIT and HDEND and hdays > 15:
    hdays = max(15, hdays - 15)
    tabs = trimmed(tabs, hdays, HDEND, "timestamp_local")
    XLSX_BYTES = build_xlsx(tabs)
if sdays < sdays0:
    SIZE_NOTES.append(f"hourly soil shortened to the last {sdays} days to fit the 8 MB limit")
if hdays < hdays0:
    SIZE_NOTES.append(f"hourly dendrometers shortened to the last {hdays} days to fit the 8 MB limit")
if len(XLSX_BYTES) > LIMIT and HOURLY:
    tabs = {n: d for n, d in tabs.items() if n not in HOURLY}
    XLSX_BYTES = build_xlsx(tabs)
    SIZE_NOTES = ["hourly tabs left out to fit the 8 MB limit (run with fewer plots, or hourly report types only)"]
for ddays in (180, 90, 30):
    if len(XLSX_BYTES) <= LIMIT:
        break
    tabs = trimmed(tabs, ddays, DAILY, "date")
    XLSX_BYTES = build_xlsx(tabs)
    SIZE_NOTES.append(f"daily tabs shortened to the last {ddays} days")
pdfs = tabs
print(f"{XLSX_NAME}: {len(XLSX_BYTES)/1e6:.2f} MB", "| " + "; ".join(SIZE_NOTES) if SIZE_NOTES else "")
assert len(XLSX_BYTES) <= LIMIT, ("Still over the 8 MB limit after trimming: use fewer plots or fewer report_types")

README_NAME = f"README_{REPORT_NAME.replace(' ', '_')}.md"
SUMMARY_NAME = f"{REPORT_NAME.replace(' ', '_')}_summary_{today:%Y-%m-%d}.html"

# ---------- styled HTML description (inline styles only) ----------
NAVY, GREEN, TEAL = "#1F2958", "#39B64A", "#007276"
RED, AMBER, GREY, LIGHT = "#C0392B", "#D68910", "#6B7280", "#F4F6F9"
FONT = "font-family:Poppins,'Segoe UI',Arial,sans-serif"

LABELS = {
    "plot_name": "Plot", "treatment": "Treatment", "kind": "Kind", "sensor_id": "Sensor", "sensors": "Sensors",
    "reporting": "Reporting", "ok": "OK", "warning": "Warning", "faulty": "Faulty", "last_data_date": "Last data",
    "issues": "Issue", "source": "Source", "name": "Valve / project", "alert_type": "Alert", "count": "Count",
    "last": "Last", "last_value": "Last value", "threshold": "Threshold", "n": "Healthy dendrometers", "mds": "MDS (µm)",
    "growth": "Growth (µm/d)", "mds_vs_plot_%": "MDS vs plot", "growth_vs_plot_%": "Growth vs plot",
    "mds_vs_prev3w_%": "MDS vs prev 3 wk", "growth_vs_prev3w_%": "Growth vs prev 3 wk", "assessment": "Assessment",
    "mds_win": "MDS (µm)", "mds_peer_median": "Peer MDS", "mds_z": "MDS z", "growth_win": "Growth (µm/d)",
    "growth_peer_median": "Peer growth", "growth_z": "Growth z", "et0_mm": "ET₀ (mm)", "rain_mm": "Rain (mm)",
    "vpd_avg_kpa": "Mean VPD (kPa)", "tab": "Tab", "rows": "Rows", "dendrometers": "Dendrometers",
    "treatment_irrigation_mm": "Irrigation (mm)", "irrigation_hours": "Irrigation hours",
    "irrigation_volume": "Meter volume", "pressure_on": "Pressure when on", "soil_moisture": "Soil moisture",
    "soil_change": f"Soil Δ {WIN} d", "irrigation_sensors": "Irrigation sensors", "soil_sensors": "Soil sensors",
}

def pill(text, color):
    return (f"<span style='display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;"
            f"font-weight:600;color:#fff;background:{color}'>{html.escape(str(text))}</span>")

def fmt(col, v):
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return "<span style='color:#bbb'>–</span>"
    if col == "assessment":
        return pill(v, GREEN if v == "normal" else AMBER)
    if col == "kind":
        return pill(v, {"dendrometer": NAVY, "soil": "#8D6E63", "irrigation": TEAL}.get(v, GREY))
    if col in ("mds_z", "growth_z"):
        s = f"{v:+.1f}"
        return f"<b style='color:{RED}'>{s}</b>" if abs(v) >= Z_FLAG else s
    if col.endswith("_%"):
        return f"<span style='color:{RED if abs(v) >= 25 else GREY}'>{v:+.0f}%</span>"
    if col == "soil_change":
        return f"{v:+.1f}"
    if col == "faulty" and v:
        return f"<b style='color:{RED}'>{v}</b>"
    if col == "warning" and v:
        return f"<b style='color:{AMBER}'>{v}</b>"
    if isinstance(v, float):
        return f"{v:,.1f}"
    return html.escape(str(v))

def table(df):
    df = df.drop(columns=["plot_id"], errors="ignore")
    th = "".join(f"<th style='text-align:left;padding:6px 10px;background:{NAVY};color:#fff;font-weight:600;"
                 f"font-size:12px;white-space:nowrap'>{html.escape(LABELS.get(c, c.replace('_', ' ').title()))}</th>"
                 for c in df.columns)
    trs = []
    for i, r in enumerate(df.itertuples(index=False)):
        bg = LIGHT if i % 2 else "#fff"
        tds = "".join(f"<td style='padding:5px 10px;border-bottom:1px solid #E5E7EB'>{fmt(c, v)}</td>"
                      for c, v in zip(df.columns, r))
        trs.append(f"<tr style='background:{bg}'>{tds}</tr>")
    return (f"<table style='border-collapse:collapse;width:100%;font-size:13px;{FONT};margin:6px 0 4px'>"
            f"<thead><tr>{th}</tr></thead><tbody>{''.join(trs)}</tbody></table>")

def kpi(value, label, color=NAVY):
    return (f"<td style='padding:10px 14px;background:{LIGHT};border-radius:8px;border-left:4px solid {color};"
            f"vertical-align:top'><div style='font-size:22px;font-weight:700;color:{color}'>{value}</div>"
            f"<div style='font-size:11px;color:{GREY};text-transform:uppercase;letter-spacing:.5px'>{label}</div></td>")

def section(title, inner, sub=""):
    s = f"<div style='font-size:12px;color:{GREY};margin:-2px 0 6px'>{sub}</div>" if sub else ""
    return (f"<div style='margin:22px 0 0'><h3 style='margin:0 0 4px;font-size:16px;color:{NAVY};"
            f"border-bottom:2px solid {GREEN};padding-bottom:4px'>{html.escape(title)}</h3>{s}{inner}</div>")

note = lambda s: f"<div style='font-size:11px;color:{GREY};margin-top:2px'>{s}</div>" if s else ""
none_box = lambda s: f"<div style='padding:8px 12px;background:#EAF7EC;color:{GREEN};border-radius:6px'>✓ {s}</div>"
plots_txt = ", ".join(f"<bdi>{html.escape(str(plot_names[p]))}</bdi> ({p})" for p in PLOT_IDS)
sheet_cols = [c for c in SHEET_EXTRA if c not in ("sensor_type",)]

faulty = health[health["health"] == "faulty"][["plot_name", "kind", "treatment"] + sheet_cols +
                                              ["sensor_id", "last_data_date", "issues"]].copy()
faulty["last_data_date"] = pd.to_datetime(faulty["last_data_date"]).dt.date
n_warn = int((health["health"] == "warning").sum())
abn = health[health["abnormal"]][["plot_name", "treatment"] + sheet_cols + ["sensor_id", "mds_win", "mds_peer_median",
                                  "mds_z", "growth_win", "growth_peer_median", "growth_z"]]
n_alerts = int(recent_alerts["count"].sum()) if len(recent_alerts) else 0
n_flag_trt = int((trt["assessment"] != "normal").sum()) if len(trt) else 0
dend = health[health["kind"] == "dendrometer"]
n_total = int(dend["sensor_id"].nunique())
n_rep = int((dend["last_data_date"] >= pd.Timestamp(today) - pd.Timedelta(days=1)).sum())
n_other = int(health[health["kind"] != "dendrometer"]["sensor_id"].nunique())

sections = [
    section("Sensors per plot and treatment", table(counts_by_trt), "Reporting = data received yesterday or today"),
    section(f"Faulty sensors ({len(faulty)})",
            (table(faulty) if len(faulty) else none_box("No faulty sensors")) +
            note(f"{n_warn} more sensors have warnings – see the <b>sensor_health</b> tab." if n_warn else "")),
    section(f"Alerts – last {WIN} days ({n_alerts})",
            table(recent_alerts) if len(recent_alerts) else none_box("No alerts"),
            "Routine irrigation start/stop events excluded · pressure in PSI"),
    section(f"Irrigation and soil linked to dendrometers – last {WIN} days",
            table(linked_trt) if len(linked_trt) else none_box("No linked data"),
            "Per treatment (healthy dendrometers): treatment irrigation from Phytech (mm), and medians of the linked "
            "irrigation sensors (hours irrigating, meter volume, pressure when on) and soil sensors (root-zone moisture "
            f"on the last day and its change over {WIN} days). Per-dendrometer links are in the sensor_health tab."),
    section(f"MDS and growth vs normal – last {WIN} days", table(trt) if len(trt) else none_box("No dendrometer data"),
            "Median of healthy dendrometers per treatment vs the plot median (normal) and vs its previous 3 weeks"),
    section(f"Abnormal dendrometers ({len(abn)})", table(abn) if len(abn) else none_box("No abnormal dendrometers"),
            f"Robust z-score ≥ {Z_FLAG:g} vs treatment peers (plot when &lt;{MIN_PEERS} healthy peers) – "
            "a real tree response or a sensor to check"),
]

if "daily_weather" in pdfs and len(pdfs["daily_weather"]):
    wx = pdfs["daily_weather"].copy(); wx["date"] = pd.to_datetime(wx["date"])
    wx7 = wx[wx["date"] > wx["date"].max() - pd.Timedelta(days=WIN)]
    w = with_plot_name(wx7.groupby("plot_id").agg(et0_mm=("et0_mm", "sum"), rain_mm=("rain_mm", "sum"),
                                                  vpd_avg_kpa=("vpd_avg_kpa", "mean")).round(2).reset_index())
    sections.append(section(f"Weather – last {WIN} days", table(w)))

counts = pd.DataFrame([(n, len(d)) for n, d in pdfs.items()], columns=["tab", "rows"])
hourly_txt = f"Hourly tabs from {HOURLY_START}, hourly soil from {HOURLY_SOIL_START}" + (f" ({'; '.join(SIZE_NOTES)})" if SIZE_NOTES else "") + " · "
sections.append(section("Attached files", table(counts) + note(html.escape(hourly_txt.rstrip(' · '))),
                        f"<b>{XLSX_NAME}</b> (one tab per dataset) · <b>{SUMMARY_NAME}</b> (this summary) · "
                        f"<b>{README_NAME}</b> (data guide for AI tools)"))

kpis = "".join([
    kpi(n_total, "Dendrometers"),
    kpi(n_rep, "Reporting", TEAL),
    kpi(n_other, "Soil + irrigation sensors", TEAL),
    kpi(len(faulty), "Faulty", RED if len(faulty) else GREEN),
    kpi(n_alerts, f"Alerts ({WIN} d)", AMBER if n_alerts else GREEN),
    kpi(len(abn), "Abnormal", AMBER if len(abn) else GREEN),
    kpi(n_flag_trt, "Treatments flagged", AMBER if n_flag_trt else GREEN),
])

sheet_hdr = (" · sensors from the sensor list (" +
             ", ".join(f"{len(v)} {k}" for k, v in LISTED.items() if v) + ")") if SHEET is not None else ""
SUBJECT = f"{REPORT_NAME} – {today:%d %b %Y}"
BODY_HTML = f"""
<div style="{FONT};color:#1F2937;max-width:1000px">
  <div style="background:{NAVY};color:#fff;padding:16px 20px;border-radius:10px 10px 0 0">
    <div style="font-size:20px;font-weight:700">{html.escape(REPORT_NAME)}</div>
    <div style="font-size:13px;opacity:.85">{plots_txt} · {SEASON_START} → {today:%Y-%m-%d}{html.escape(sheet_hdr)}</div>
  </div>
  <div style="height:4px;background:{GREEN}"></div>
  <table style="border-collapse:separate;border-spacing:8px;width:100%;margin:8px 0 0"><tr>{kpis}</tr></table>
  {''.join(sections)}
  <div style="margin-top:24px;font-size:11px;color:{GREY}">Generated automatically by Phytech Agronomy Research from prod.gold.</div>
</div>
"""

# ---------- README for the reader's AI tools ----------
col_lines = "\n".join(
    f"| `{name}` | {len(d):,} | " + ", ".join(f"`{c}`" for c in list(d.columns)[:14]) +
    (" …" if len(d.columns) > 14 else "") + " |"
    for name, d in pdfs.items())
SHEET_NOTE = (f"- Sensors were limited to a Google Sheet list ({', '.join(f'{len(v)} {k}' for k, v in LISTED.items() if v)}). "
              f"Its columns ({', '.join(SHEET_EXTRA) or 'none'}) are added to every per-sensor table. The sheet's "
              f"`project` column is the trial name, not the Phytech project (that is `treatment`).\n") if SHEET is not None else ""
README_MD = f"""# {REPORT_NAME} – data guide for AI assistants

Report date: {today:%Y-%m-%d} · Plots: {", ".join(f"{plot_names[p]} ({p})" for p in PLOT_IDS)} · Data from {SEASON_START}
Source: Phytech Databricks warehouse `prod.gold`. Companion file: `{XLSX_NAME}` (one sheet per dataset).
Hourly sheets start {HOURLY_START}, hourly soil {HOURLY_SOIL_START}{(" – " + "; ".join(SIZE_NOTES)) if SIZE_NOTES else ""}; daily sheets start {SEASON_START}.

## Context
{SHEET_NOTE}- Every table has `plot_id` and `plot_name`. Timestamps are local time; dates are calendar days.
- **Dendrometers** measure trunk diameter (µm). A plot has several Phytech **projects**; in a trial each project is a
  **treatment** (column `treatment`).
- **Soil sensors** (e.g. DFM probes) measure moisture at several depths (`depth_cm`); `moisture` is in sensor units/% as stored.
- **Irrigation sensors** are pressure sensors (`irr_type = pressure`) or flow meters (`irr_type = flow`), linked to a
  valve/meter (`valve`).

## Sheets
| Sheet | Rows | Columns |
|---|---|---|
{col_lines}

## sensor_health (one row per sensor)
- `kind`: dendrometer / soil / irrigation. `group`: linking group (sheet site + project, else the plot).
- `health`: ok / warning / faulty, `issues`: reasons.
  - All kinds: faulty when no data for ≥2 days or no data this season.
  - Dendrometer: faulty on `FAIL_*` (except calibration day), `LOW_BATTERY`, `SELF_SHUTDOWN`, `EXCLUDED_FROM_CALC`,
    or no valid MDS in the last {WIN} days; warning on `CLOSE_TO_MAX_OUT`, `NEAR_TO_LOW_BATTERY`, calibration day,
    `RECENTLY_INSTALLED`, or <4 valid days.
  - Soil: faulty with no moisture readings in {WIN} days; warning with <4 days.
  - Irrigation: warning when the sensor reports but no irrigation was detected in {WIN} days.
- Dendrometer metrics: `mds_win` / `growth_win` (mean of the last {WIN} days), `mds_base` / `growth_base`
  (the {BASE_DAYS} days before), `*_peer_median` and `*_z` (robust z = (value − median) / (1.4826 × MAD) vs healthy
  dendrometers of the same treatment, or the plot when <{MIN_PEERS}), `abnormal` = |z| ≥ {Z_FLAG:g}.
- Soil metrics: `soil_moisture` = root-zone mean moisture (mean over depths) on the last day, `soil_moisture_change` =
  change vs {WIN} days earlier, `soil_valid_days`.
- Irrigation metrics ({WIN} days): `irrigation_hours` = hours with flow > 0, or with pressure above 30 % of that sensor's
  99th-percentile pressure; `irrigation_volume` = flow-meter volume (meter units); `mean_pressure_on` = mean pressure
  while irrigating (units as stored).
- **Links (dendrometers only)**: within the same `group`, `linked_soil` = soil sensors of the same Phytech project (else all
  soil sensors of the group); `linked_irrigation` = irrigation sensors whose valve/meter name matches the treatment
  (e.g. `Flow (V12 - K4)` ↔ `V12-K4`), else all irrigation sensors of the group. `linked_*` values are means over the
  linked healthy sensors. `treatment_irrigation_mm` = Phytech irrigation of the dendrometer's project over the last {WIN} days.

## Other sheets
- **daily_irrigation_valves** – one row per valve per local day, every day from the valve's first data to today (fixed
  portal format). `events` / `start` / `end` / `duration_min` from Phytech irrigation events that start on the day (`end`
  can be the next morning for an event running past midnight); `volume_L` = line flow-meter volume of the day (L);
  `flow_mean_L_h` = mean of flow readings > 0, `flow_max_L_h` = max (L/h); `pressure_*_kPa` = valve pressure during the
  events (first/last 5 min of events ≥ 20 min excluded; empty before the valve had a pressure sensor);
  `line_sensor_id` = flow meter that reported that day (meters were replaced on some lines). `complete` = TRUE when the
  day is over, the flow meter reported all day (no gap > 6 h) and every event ≥ 15 min has ≥ 70 % of its expected
  flow readings (and pressure readings, once a pressure sensor exists).
- **alerts** – valve and project alerts since {SEASON_START} (no `IRRIGATION_START_STOP`); `value` / `threshold` from the alert.
- **sensor_map** – every sensor with `kind`, `treatment`, `valve`, first/last date with data.
- **hourly_dendrometer** / **hourly_fruit** – wide: one row per hour, one column per sensor named
  `[<plot_id>_]<treatment>[_<sample-slot>]_<sensor_id>`; trunk size µm / fruit diameter mm. Each sensor has its own zero:
  compare changes, not levels.
- **hourly_soil** / **daily_soil** – long: time × sensor × `depth_cm`; `moisture`, `soil_temp_c`, `ec`.
- **daily_irrigation_sensors** – per irrigation sensor per day: `readings`, `irrigation_hours`, `volume`, `max_flow_rate`,
  `mean_pressure_on`.
- **daily_plant** – per dendrometer per day: `mds_um` (maximum daily shrinkage), `growth_um`, min/avg/max size, `statuses`.
- **daily_irrigation** – per treatment per day (Phytech): `irrigation_mm`, `irrigation_h`, `irrigation_events`,
  `recommendation_mm`, `et0_mm`, `plant_status`, `mds_um`, `growth_um`, `root_zone_sm_pct`.
- **daily_fruit** – per treatment per day: fruit size and growth (mm).
- **daily_weather** – per plot per day (measured): temperature, RH, wind, `et0_mm`, `rain_mm`, `vpd_avg_kpa`
  = 0.6108·exp(17.27·T/(T+237.3))·(1 − RH/100) from daily means (daytime VPD is higher).

## Metric definitions
- **MDS** – daily max − min trunk diameter (µm); higher = higher demand or stress; strongly driven by VPD/ET.
- **Growth** – day-to-day trunk diameter change (µm); low growth with high MDS indicates water stress.
- **Plant status** – 10 red (high stress), 30 orange, 50 yellow (early), 70 green (no stress), 90 dark green.
- **Normal** – median of healthy dendrometers in the plot over the last {WIN} days. Treatment flags: MDS ±25 % vs plot,
  growth −25 % vs plot, MDS +30 % vs its previous 3 weeks.

## Caveats
- Exclude faulty sensors and rows whose `statuses` contain `FAIL_*`, `LOW_BATTERY` or `EXCLUDED_FROM_CALC`.
- Treatments with few dendrometers (<{MIN_PEERS}) give noisy medians.
- Group-level links (no name / project match) mean the irrigation or soil values are shared by the whole group.
- Pressure and volume units are as stored by the sensor; compare within a sensor or between sensors of the same type.
"""
SUMMARY_HTML = (f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(SUBJECT)}</title></head>"
                f"<body style='margin:24px'>{BODY_HTML}</body></html>")

total_mb = (len(XLSX_BYTES) + len(README_MD.encode()) + len(SUMMARY_HTML.encode())) / 1e6
print(f"attachments total: {total_mb:.2f} MB")
assert total_mb < 7.8, "Attachments are close to the 8 MB limit"

# COMMAND ----------

# MAGIC %md ## 4. Publish to the Personal Area

# COMMAND ----------

import sys
sys.path.append("/Workspace/Shared/report_publisher")
from publisher import publish_report

result = publish_report(
    title=SUBJECT,
    body_html=BODY_HTML,
    recipients=RECIPIENTS,
    attachments=[
        (XLSX_NAME, XLSX_BYTES, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        (SUMMARY_NAME, SUMMARY_HTML, "text/html"),
        (README_NAME, README_MD, "text/markdown"),
    ],
    env=ENV,
    dry_run=DRY_RUN,
)
print(result)
