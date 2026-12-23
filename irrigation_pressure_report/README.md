# Irrigation Shift & Pressure Optimization Report

Databricks notebook that builds a **per-area irrigation pressure and shift-timing report** from live
Phytech data and publishes it to the grower's Phytoweb **Personal Area**
(publish-personal-inbox-report skill, Route A). It works for any area: set the **Area ID** widget.

## What it does
- **Pull data** for the area and period: valves, irrigation spans, 10-minute pressure, trunk growth,
  MDS and soil moisture at 40–55 cm.
- **Group valves by pump** from the Phytech configuration when it covers at least 80% of the valves,
  otherwise inferred from pressure.
- **Diagnose each valve**:

  | Diagnosis | Meaning |
  |---|---|
  | `OK` | no pressure problem found |
  | `SCHEDULE` | reaches the minimum when its pump is light, so re-time it |
  | `BLOCK` | low at any load, so check it in the field |
  | `SETPOINT` | sits just under the minimum; regulator set close to the threshold |
  | `EPISODE` | low in one stretch of days, then recovered |
  | `MIXED` | intermittent, so watch it |

- **Suggest shift changes** for `SCHEDULE` valves.
- **Compare with the trees and soil**: whether low-pressure blocks show it in trunk growth and MDS,
  and whether water reaches about 45 cm.
- **Render and publish**: the message body is the one-page summary; the full report is attached as a
  PDF and the per-valve table as a CSV. The total must stay under 8 MB.

## Recipients
The `recipients` list is rebuilt for each area from the company's users, the CSM and the person
running the notebook, who is the only one ticked by default. `extra_recipients` adds emails by hand.
Only existing Phytoweb users are kept.

## Running it (follow the publish-personal-inbox-report skill)
1. Fill `area_id`, keep `environment = dev` and `dry_run = true`. Run all and check the preview.
   After changing the area, run all again so the recipient list is rebuilt.
2. **DEV publish:** `dry_run = false`, recipient = **yourself / the report owner**. Check in the DEV
   Personal Area that the report lists, renders, and the attachments open.
3. **Prod, only after an explicit OK:** `environment = prod`, real recipients, one publish.

## Widgets
`area_id`, `environment`, `dry_run`, `weeks`, `end_date`, `min_psi`, `recipients`, `extra_recipients`.

## Notes
- Stored as a Databricks **source** notebook (`# Databricks notebook source`); import it into the
  workspace as a notebook, don't run it as a plain script.
- Don't commit an `.ipynb` export: its outputs and saved widget values contain grower names and emails.
- Needs `/Workspace/Shared/report_publisher` in the workspace. Fonts are downloaded from the jsDelivr
  CDN on the first run.
