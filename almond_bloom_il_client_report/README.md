# Almond bloom forecast — IL, per client

Databricks notebook that builds **one almond-bloom forecast report per Israeli client**
(Customer accounts only) and publishes each to that client's Phytoweb **Personal Area**
(publish-customer-report skill, Route A).

## What it does
- **Forecasts come from tables.** The daily calculation run of
  [`PhytechGit/almond_bloom_forecast`](https://github.com/PhytechGit/almond_bloom_forecast) (private) writes them with
  `--databricks-mirror`; §4 reads `area_almond_bloom_results_history` and `area_almond_bloom_overlap_history` from
  `results_schema` (default `prod.default`). The notebook doesn't run the model.
  - This season: the latest calculation on or before the issue date, at most 7 days old (`MAX_CALC_AGE`). Areas without one
    are skipped and listed.
  - Past seasons: only those calculated on or after 1 April, so backfill the run once per past season, e.g.
    `python run.py --calc-date 2026-04-30 --no-satellite --databricks-mirror`. Without past seasons there are no season
    tabs, and titles give only the days to bloom. The run needs 3 earlier winters, so 2023 is the first season it can fill.
- **Chill curves** are worked out in the notebook from Phytech's daily temperatures, because the tables hold no daily chill.
  §4 prepares the weather as the run does (including the neighbor area it uses in place of a new weather station), so the
  chill matches the forecast. The functions for this come from the same package, which §0 installs with
  `%pip install --no-deps` and a GitHub token (`GITHUB_PAT`, from a Databricks secret).

### One-time setup
1. GitHub PAT with read access to `PhytechGit` → `databricks secrets create-scope github` then
   `databricks secrets put-secret github pat`.
2. Cluster / Job cluster → **Advanced → Environment variables** → `GITHUB_PAT={{secrets/github/pat}}`.
- **Discover IL almond clients** — every area with an Almond project, mapped
  **area → the company on its latest almond projects**, kept where the company is an IL `salesforce_account_type = Customer`
  and `test_account = false`, grouped by client. The `clients` widget picks who
  gets a report: `All`, or one or more clients from a fixed list (`CLIENT_IDS` in §1; add an id there to offer
  a new client). §3 names active almond clients that aren't on the list. `exclude_companies` drops companies,
  by default the trial, research and vendor accounts. Areas with no almond data in the 365 days
  before the issue date are skipped (`ACTIVE_DAYS` in §1) and listed in §3.
- **One report per client** — the client's almond areas become **tabs** in a single report; each
  area keeps its full interactive report (bloom timeline, chill-accumulation chart, variety chips,
  bee-hive window), DOM-isolated in its own frame.
- **Title per report**, e.g. "41 days to bloom and 18 chill units to gain", counted from the issue date to 50% bloom of
  the first variety. Chill is what that variety still lacks, in chill portions (mean of past seasons at bloom, minus this
  season so far). With several areas, the title and the opening tab follow the area that blooms first.
- **Publish** to each client's Personal Area, **dry-run → DEV → prod**.

## Recipients
Per client: the client's **growers** (users with role `client`) attached to those areas
(`send_to_grower`, **prod only**: DEV publishes go only to `extra_emails`), excluding Phytech staff, plus any `extra_emails` (added to every client).
All recipients are validated as Phytoweb users before publishing.

## Running it (follow the publish-customer-report skill)
1. Keep `dry_run = true`, `env = dev`. For a safe test, untick `send_to_grower` and put your own
   address in `extra_emails`. Pick one client in `clients`.
2. Run all → check the DEV Personal Area.
3. Only after an explicit OK: `env = prod`, `send_to_grower = true`, `dry_run = false`.

## Widgets
`env`, `dry_run`, `send_to_grower`, `extra_emails`, `issue_date`, `catalog`, `results_schema`,
`clients`, `exclude_companies`, `preview_reports` (reports drawn in §5; `0` is fastest).
