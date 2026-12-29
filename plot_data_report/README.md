# Plot data report — sensor data as Excel

Databricks notebook that collects the dendrometer, soil, irrigation and weather data of one or more plots, checks the
health of every sensor, and publishes the result to the recipients' Phytoweb **Personal Area**
(publish-personal-inbox-report skill, Route A). Recipients get an automatic Phytoweb email with a link, so **the report
is not emailed separately**. It is meant for research plots, where the reader wants the data itself.

## What a report holds
- **Excel file**, one tab per dataset: `sensor_health`, `alerts`, `sensor_map`, `hourly_dendrometer`, `hourly_soil`,
  `hourly_fruit`, `daily_plant`, `daily_soil`, `daily_irrigation_sensors`, `daily_irrigation_valves`, `daily_fruit`,
  `daily_irrigation`, `daily_weather`.
- **Summary page**: sensors per plot, faulty sensors, alerts, and MDS and growth against normal.
- **Data guide** (`README_….md`) that explains every tab and unit, for people and AI tools.

## Sensor list
With `sensor_sheet_url`, only the sensors listed in that Google Sheet are included, and its columns (site, project,
sample, slot) are added to the tables. **A sensor needs both:** a row in the sheet, and its plot in `plot_ids`. A sensor
whose plot is missing from `plot_ids` appears in the report as "no data".

The sheet must be readable by link, so keep its address in the job parameters and not in this repo, which is public.

## Parameters
Widgets, so a job can override them. **A value saved in the job wins over the default in the notebook.**

| Parameter | Default | Meaning |
|---|---|---|
| `plot_ids` | 13 plots | Plot ids, comma-separated |
| `sensor_sheet_url`, `sensor_sheet_tabs` | empty, `plant,soil,irrigation` | Sensor list, one tab per kind |
| `report_types` | `all` | Tabs to include |
| `recipients` | report owner | Emails, all existing Phytoweb users |
| `season_start` | 1 Jan this year | First date of the daily tabs |
| `report_name` | `Gilat lysimeter data` | Title, the date is added |
| `hourly_days` | `90` | Days of hourly dendrometer and fruit data, 0 = whole season |
| `hourly_soil_days` | `30` | Days of hourly soil data, 0 = whole season |
| `analysis_days`, `z_threshold` | `7`, `3` | Window and cut-off for the health and "abnormal" checks |
| `valves` | 13 valves | Valves for `daily_irrigation_valves`, as `name:project_id:valve_id:flow_id:line_sensor_id` |
| `env`, `dry_run` | `dev`, `true` | Where to publish, and whether to publish at all |

## File size
A publish is limited to 8 MB, so the notebook keeps the Excel file under 7.3 MB. When it is too large it shortens, in
this order: hourly soil and fruit (down to 7 days), hourly dendrometers (15 days at a time), and then drops the hourly
tabs and shortens the daily ones. The report states what was shortened, and the run prints the file size.

## Running it (follow the publish-personal-inbox-report skill)
1. Keep `dry_run = true`, `env = dev`. Run all, and check the file size line and that `Attachments:` is not `(none)`.
2. **DEV publish:** `dry_run = false`, recipient = the report owner. Check it in the DEV Personal Area.
3. **Prod, only after an explicit OK:** `env = prod`, real recipients.

## Notes
- Stored as a Databricks **source** notebook. Import it into the workspace as a notebook.
- Replaced sensors drop out of the report once they are removed from the sheet, including their history.
