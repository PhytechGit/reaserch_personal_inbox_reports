# Almond bloom forecast — California, per client

Databricks notebook that builds **one almond-bloom forecast report per California client** (Customer accounts
only) and publishes each to that client's Phytoweb **Personal Area**. Same structure as
`almond_bloom_il_client_report`: areas as tabs, bloom timeline, chill chart, variety chips, bee-hive window.

## The model is a low-confidence draft
The California model is registered as `status: draft`, `confidence: low` in
[`almond_bloom_forecast`](https://github.com/PhytechGit/almond_bloom_forecast). It is fitted to satellite bloom, not to
field dates, and its fit on 2026 is about 8 days late on average. The report tells the grower it is an early version, and
adds a note to any past season the model missed by 5 days or more. §4 prints the model's date per season next to
its recorded miss. Check it before publishing to prod.

## Setup (once)
Store a GitHub token with read access to the model repo as a Databricks secret, scope `github`, key `pat`. §0 reads it
from there, which works on serverless. Never type the token in the notebook.

## What differs from the Israeli report
| | Israel | California |
|---|---|---|
| Varieties | fitted per variety; all shown | one date per area + a fixed offset per variety (UC trials); only the area's own varieties |
| Station weather | shifted to the grid scale | used as is (the model was fitted that way) |
| Chill chart | Dynamic, Tsur-Miron-Peres | Dynamic, chill hours, Utah |
| Client list | fixed ids in §1 | filled from the data in §3, so new clients appear by themselves |
| `send_to_grower` default | on | off |
| Past seasons | full-season weather | same, labelled as model estimates |

## Which clients and areas
- Non-archived areas inside the model's California box, with almond data in the 365 days before the issue date, on a
  company with `salesforce_account_type = Customer` and `test_account = false`.
- `exclude_companies` drops demo, trial, university and vendor accounts by default (ids only: this repo is public).
- An area needs one complete past winter (1 Nov – 30 Apr) of weather. §4 lists the areas that have none.

## Running it
1. First run: `env = dev`, `dry_run = true`, your own address in `extra_emails`, one client in `clients`. The `clients`
   list appears after §3 has run once.
2. `dry_run = false` to publish to the DEV Personal Area, and check it there.
3. Only after an explicit OK: `env = prod`, `send_to_grower = true`, `dry_run = false`.

Growers (role `client` on the client's areas) are recipients only in prod.
