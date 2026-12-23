# Chill & Spray-Timing Report — Kay Dix (Alex)

Databricks notebook that builds a **block-level chill & spray-timing report** (cherries + pears)
from live Phytech climate-sensor data and publishes it to the customer's Phytoweb **Personal Area**
(publish-personal-inbox-report skill, Route A). The customer gets an automatic Phytoweb email with a
deep link — **the report is not emailed separately**.

## What it does
- **Embedded template** — a self-contained interactive HTML report (crop tabs, per-block chart,
  metric toggle, spray-timing guardrails) is carried base64-encoded in the notebook; live data is
  injected into its `__DATA__` placeholder at render time.
- **Pull hourly temperature** — measured-only air temperature for the current dormancy season plus
  the three prior ones (season anchored on **Sept 1**), from the block climate sensors.
- **Chill models** — daily cumulative **Dynamic CP** (Fishman–Erez / chillR), **chill hours** and
  **Utah units** per block and season.
- **Render** — the full interactive report (the attachment) and the Personal-Area body.
- **Spray-timing guardrails** — cherry rest-breaking windows (Dormex 45–50 CP; CAN-17 50–58 CP),
  with projected dates from the current season's accrual rate.
- **Publish** to the customer's Personal Area, **dry-run → DEV → prod**.

## Recipients
Set via the `recipients` widget (comma-separated), else the per-env default. All recipients are
validated as existing Phytoweb users before publishing — one unknown email fails the whole call.

## Running it (follow the publish-personal-inbox-report skill)
1. Keep `dry_run = true`, `env = dev`. Run all → confirm the dry-run `Attachments:` line is **not**
   `(none)`.
2. **DEV publish:** `env = dev`, `dry_run = false`, recipient = **yourself / the report owner**.
   Open dev.phytech.com → Personal Area and check the report lists, renders, and the attachment opens.
3. **Prod — only after an explicit OK:** `env = prod`, real recipients, one publish.

## Widgets
`env`, `dry_run`, `model_start`, `recipients`.

## Notes
- Stored as a Databricks **source** notebook (`# Databricks notebook source`); import it into the
  workspace as a notebook, don't run it as a plain script.
- Regional reference lines (CIMIS / WeatherLink) render dashed until the station IDs + API key are
  wired — see the in-report checklist.
