# Almond bloom forecast — IL, per client

Databricks notebook that builds **one almond-bloom forecast report per Israeli client**
(Customer accounts only) and publishes each to that client's Phytoweb **Personal Area**
(publish-customer-report skill, Route A).

## What it does
- **§0 Model from git** — the model repo
  [`PhytechGit/almond_bloom_forecast`](https://github.com/PhytechGit/almond_bloom_forecast)
  is a **private** repo, so §0 installs it at runtime with
  `%pip install --no-deps "git+https://${GITHUB_PAT}@github.com/PhytechGit/almond_bloom_forecast.git@develop"`
  (`--no-deps`: the model needs only numpy/pandas, already on the cluster — this avoids a conflict with
  Databricks' injected `immutable-package-constraints.txt`).
  `GITHUB_PAT` comes from a Databricks secret via a cluster/Job env var
  (`GITHUB_PAT={{secrets/github/pat}}`), so the notebook runs unattended (interactive and as a Job)
  with the token redacted from logs and never written in the notebook. The report tracks the released
  IL bloom model (`v20261128`) rather than a vendored copy — pin `@develop` to a tag/commit for a
  reproducible Job. Only the chill-accumulation chart curves and the TMP weight are computed
  in-notebook, from the repo's thermal primitives.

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
- **Forecast** every almond area × season with the git IL model (50% bloom, 10–80% window, overlap).
- **One report per client** — the client's almond areas become **tabs** in a single report; each
  area keeps its full interactive report (bloom timeline, chill-accumulation chart, variety chips,
  bee-hive window), DOM-isolated in its own frame.
- **Title per report**, e.g. "Chill at 43% of target, 41 days to almond bloom in <area name>", counted from the issue date to 50% bloom of
  the first variety. The target is the chill portions that variety
  had at bloom in past seasons, on average; the percentage is this season's chill so far, rounded down. With several areas, the title and the opening tab follow the area that blooms first.
- **Notification email**: its subject is the title. Its text and image are the report's own too: the blossom photo with the
  days to bloom and the chill so far. With several areas, the text has a line for each (`email_text` and `email_image` in §5).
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
`env`, `dry_run`, `send_to_grower`, `extra_emails`, `issue_date`, `catalog`,
`clients`, `exclude_companies`, `preview_reports` (reports drawn in §5; `0` is fastest).
