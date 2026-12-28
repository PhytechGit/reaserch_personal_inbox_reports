# Almond bloom forecast — California, per client

Databricks notebook that builds **one almond-bloom forecast report per California client** (Customer accounts
only) and publishes each to that client's Phytoweb **Personal Area**. Same structure as
`almond_bloom_il_client_report`: areas as tabs, bloom timeline, chill chart, variety chips, bee-hive window.

## The model is a low-confidence draft
The California model is registered as `status: draft`, `confidence: low` in
[`almond_bloom_forecast`](https://github.com/PhytechGit/almond_bloom_forecast). It is fitted to satellite bloom, not to
field dates, and its fit on 2026 is about 8 days late on average. The report tells the grower it is an early version, and
adds a note to any past season the model missed by 5 days or more. §4 prints the median date per season, the model version
and any data flags. Check them before publishing to prod.

## Where the forecast comes from
The model doesn't run here. The daily run of `almond_bloom_forecast` writes the forecasts, and this notebook reads them:

| Shown in the report | Source |
|---|---|
| Bloom dates and ranges, past winters used, model version | `prod.default.area_almond_bloom_results_history` (widget `results_schema`) |
| Chill curves, and the chill part of the title | worked out here from Phytech's daily temperatures; the results table has only Utah chill, one value per run |
| Varieties the run didn't write | the area's date + the variety's fixed offset (§2, copied from the model repo) |

The run must cover California, with the Databricks copy switched on. Without `--areas` or `--projects` it forecasts Israel only:

```bash
python run.py --region CA --areas <area ids> --databricks-mirror
# once, for the past-season tabs (repeat per season):
python run.py --region CA --areas <area ids> --backfill-from 2026-04-30 --backfill-to 2026-04-30 --databricks-mirror
```

- This season's forecast must be at most 7 days old on the issue date (`MAX_CALC_AGE`); older areas are skipped and listed.
- A past season shows only if it was calculated on or after 1 April of that season. Without a backfill, the report has the
  current season only.
- When a new model version changes the offsets or its miss per season, update `CULTIVAR_BLOOM_OFFSETS` and `SEASON_CHECKS` in §2.

## What differs from the Israeli report
| | Israel | California |
|---|---|---|
| Varieties | fitted per variety; all shown | one date per area + a fixed offset per variety (UC trials); opens on the area's own varieties, all others can be added |
| Station weather | shifted to the grid scale | used as is (the model was fitted that way) |
| Chill chart | Dynamic, Tsur-Miron-Peres | Dynamic, chill hours, Utah |
| Client list | fixed ids in §1 | filled from the data in §1, so new clients appear by themselves |
| `send_to_grower` default | on | off |
| Past seasons | full-season weather | same, labelled as model estimates |

## Title
Each report has its own title, e.g. "50 days to bloom and 33 chill units to gain", counted from the issue date.
- Days: to 50% bloom of the first of the area's recorded varieties.
- Chill: the chill portions that variety usually has by bloom (mean of past winters, without winters with faulty
  temperatures), minus this season's so far. This is not
  a chill requirement; the California model has none.
- With several areas, the title and the opening tab follow the area that blooms first. Every area shows its own title.

## Varieties
- A report opens on every almond variety ever recorded in Phytech on the area's current plots.
- Phytech records the variety of the monitored trees, so pollinizers are often missing. **+ Add other varieties** in the
  report lists every other variety the model has an offset for, unticked. Ticking one updates the timeline, the shared
  bloom strip and the bee-hive window.
- If a variety is wrong or missing in the opening view, correct it on the project in Phytech.

## Which clients and areas
- Non-archived areas inside the model's California box, with almond data in the 365 days before the issue date, on a
  company with `salesforce_account_type = Customer` and `test_account = false`.
- `exclude_companies` drops demo, trial, university and vendor accounts by default (ids only: this repo is public).
- An area needs a forecast in the results table. §4 lists the areas that have none.

## Running it
1. Run §1. The **Clients to send the report to** dropdown appears at the top: untick `All` and tick one or more
   clients. Only they are built and published.
2. First run: `env = dev`, `dry_run = true`, your own address in `extra_emails`, one client.
3. `dry_run = false` to publish to the DEV Personal Area, and check it there.
4. Only after an explicit OK: `env = prod`, `send_to_grower = true`, `dry_run = false`.

Growers (role `client` on the client's areas) are recipients only in prod.
