# Almond bloom forecast — IL, per client

Databricks notebook that builds **one almond-bloom forecast report per Israeli client**
(Customer accounts only) and publishes each to that client's Phytoweb **Personal Area**
(publish-customer-report skill, Route A).

## What it does
- **§0 Model from git** — the model repo
  [`PhytechGit/almond_bloom_forecast`](https://github.com/PhytechGit/almond_bloom_forecast)
  is a **private** repo, so `%pip install git+https://…` can't authenticate from the cluster.
  Add it once under **Databricks Repos** (branch `develop`, using the workspace's linked GitHub
  credentials — no token in the notebook); §0 then puts that path on `sys.path`. The report tracks
  the released IL bloom model (`v20261128`) rather than a vendored copy; pull the repo in Repos to
  update. Only the chill-accumulation chart curves and the TMP weight are computed in-notebook, from
  the repo's thermal primitives.
- **Discover IL almond clients** — every area with an Almond project, mapped
  **area → owner user → company**, kept where the company is an IL `salesforce_account_type = Customer`
  and `test_account = false`, grouped by client. `only_companies` / `exclude_companies` widgets
  narrow the run (e.g. drop research/trial accounts).
- **Forecast** every almond area × season with the git IL model (50% bloom, 10–80% window, overlap).
- **One report per client** — the client's almond areas become **tabs** in a single report; each
  area keeps its full interactive report (bloom timeline, chill-accumulation chart, variety chips,
  bee-hive window), DOM-isolated in its own frame.
- **Publish** to each client's Personal Area, **dry-run → DEV → prod**.

## Recipients
Per client: the client's **growers** (users with role `client`) attached to those areas
(`send_to_grower`), excluding Phytech staff, plus any `extra_emails` (added to every client).
All recipients are validated as Phytoweb users before publishing.

## Running it (follow the publish-customer-report skill)
1. Keep `dry_run = true`, `env = dev`. For a safe test, untick `send_to_grower` and put your own
   address in `extra_emails`.
2. Run all → check the DEV Personal Area.
3. Only after an explicit OK: `env = prod`, `send_to_grower = true`, `dry_run = false`.

## Widgets
`env`, `dry_run`, `send_to_grower`, `extra_emails`, `issue_date`, `catalog`,
`exclude_companies`, `only_companies`.
