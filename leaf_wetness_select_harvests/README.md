# Leaf Wetness — Select Harvests (Personal Area report)

Builds the **Leaf Wetness Duration (LWD)** report for Select Harvests' Australian almond blocks from the
Databricks weather warehouse and publishes it to the grower's **Phytoweb Personal Area**
(Route A, `reports@phytech.com`).

- **Body** published to the Personal Area = the all-farms **interactive summary** HTML.
- **Attachment** = a zip of the summary + every per-farm report (the download bundle).

## Files

| File | Role |
|---|---|
| `leaf_wetness_select_harvests.py` | The Databricks notebook — params, warehouse pulls, run pipeline, zip, publish. |
| `season_compute.py` | Per-block daily LWD across the season (feeds the season chart). |
| `pipeline_all.py` | Per-block measured (last week) + bias-corrected forecast (coming week). |
| `build_overview_interactive.py` + `season_js.py` | The all-farms interactive summary HTML. |
| `build_pdfs2.py` + `farm_template.py` + `build_pdfs.py` | The per-farm report HTML (one per block). |
| `vendor/package/dist/chart.umd.js` | Chart.js 4.4.1, inlined so reports open offline (fallback if the cluster has no egress). |

The notebook writes the four warehouse pulls into the shape these modules read, drops a `_params.json`
with the run windows, then runs them in `/tmp/lwd_run`. Nothing is written back to the warehouse.

## Running it (follow the order)

1. **`dry_run = true` (default)** — Run all. Nothing is published; you get the pre-flight checks
   (title, env, recipients, attachment, size). Confirm the attachment line is not `(none)`.
2. **DEV publish** — set `dry_run = false`, `env = dev`, `recipients = ido.g@phytech.com`. Run the last
   cell. Open **dev.phytech.com → user menu → Personal Area** and check the report is listed, the body
   renders and the zip opens.
3. **PROD** — only after an explicit OK: set `env = prod` and the real Select Harvests recipients
   (existing Phytoweb users only), then run one publish. **This sends to real growers.**

### Widgets
`run_date` (blank = today) drives the windows: measured = `run_date − 7 … −1`, forecast = `run_date + 1 … +7`;
override any of `measured_start/end`, `forecast_start/end`, `season_start`, `overlap_days`, `area_ids`,
`table`, `env`, `dry_run`, `recipients`. `src_dir` only needs setting if auto-detection of the notebook's
folder fails.

## Method (summary)

- An hour is **wet** at near-saturation — dew-point depression (DPD) ≤ 1.8 °C — or rain ≥ 2.54 mm; it stays
  wet until DPD > 2.2 °C (Magnus/Sonntag dew point). A day is a **wet-leaf risk** at a continuous wet
  spell ≥ 6 h.
- **Measured** uses the Phytech **ATH** canopy probe where a full T+RH pair exists for the block
  (auto-detected each run; ≥ 50 % season coverage), otherwise the **Davis** station. Rain always comes from
  the Davis gauge.
- **Forecast** humidity is bias-corrected to the **Davis** station by per-hour quantile mapping; forecast
  temperature is reconstructed from the daily min/max, so forecast wet-hours are a soft lower bound.

> **Bunargool (7680):** its ATH probe reads ~25 pts wetter than the Davis station and is ≥ 95 % RH over half
> the season — likely a wet microsite or a probe needing calibration, so its measured wet-hours run high.
> Verify the sensor before acting on that block; drop `7680` from `area_ids` to leave it on Davis only.

The index is **not** validated against a leaf-wetness sensor — treat it as a risk index.

## Requirements

- The Route-A publisher at `/Workspace/Shared/report_publisher/publisher.py` and the `phytoweb` secret scope
  (`reports_token_dev` / `reports_token_prod`).
- Cluster egress to `cdn.jsdelivr.net` for Chart.js, **or** the committed `vendor/package/dist/chart.umd.js`
  fallback (included).
- `area_ids` must be existing Phytoweb users' blocks; recipients must be existing Phytoweb users or the whole
  publish fails.

## Repo

Lives under `PhytechGit/reaserch_personal_inbox_reports` (one folder per report), default branch `develop`.
