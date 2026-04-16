# 2019 Context Metadata and ETL Mapping

Scope: 2019 only, aligned with `RIDERSHIP` data year.

## Sources included (based on your selection)

1. Public holidays / school holiday reference
- Source: Malaysia Government portal (`malaysia.gov.my`) and KPM portal (`moe.gov.my`)
- Target staging table: `HOLIDAY_STAGING_2019`

2. Weather and warning metadata
- Source: MET Malaysia / data.gov.my weather APIs
- Target staging table: `WEATHER_STAGING_2019`

3. Service disruption / operational event metadata
- Source: MyRapid / operator official service update pages
- Target staging table: `SERVICE_STAGING_2019`

## Staging table metadata fields

### HOLIDAY_STAGING_2019
- `HOLIDAY_DATE` (DATE, 2019-only)
- `HOLIDAY_NAME` (VARCHAR2)
- `HOLIDAY_SCOPE` (VARCHAR2)
- `HOLIDAY_TYPE` (VARCHAR2)
- `SOURCE_NAME` (VARCHAR2)
- `SOURCE_URL` (VARCHAR2)

### WEATHER_STAGING_2019
- `OBS_DATE` (DATE, 2019-only)
- `LOCATION_CODE` (VARCHAR2)
- `LOCATION_NAME` (VARCHAR2)
- `WEATHER_LABEL` (VARCHAR2)
- `RAINFALL_MM` (NUMBER)
- `TEMP_C` (NUMBER)
- `WARNING_LEVEL` (VARCHAR2)
- `SOURCE_NAME` (VARCHAR2)
- `SOURCE_URL` (VARCHAR2)

### SERVICE_STAGING_2019
- `EVENT_DATE` (DATE, 2019-only)
- `MODE_NAME` (VARCHAR2)
- `EVENT_TYPE` (VARCHAR2)
- `SEVERITY` (VARCHAR2)
- `DESCRIPTION` (VARCHAR2)
- `SOURCE_NAME` (VARCHAR2)
- `SOURCE_URL` (VARCHAR2)

## Curated mapping targets

- Holidays map to `RIDERSHIP_CALENDAR_CONTEXT`
  - set `IS_PUBLIC_HOLIDAY='Y'`
  - set `HOLIDAY_NAME`

- Weather maps to `RIDERSHIP_WEATHER_CONTEXT`
  - set `WEATHER_LABEL`, `RAINFALL_MM`, `TEMP_C`, `WARNING_LEVEL`, `SOURCE_NAME`

- Service events map to `RIDERSHIP_SERVICE_CONTEXT`
  - insert deduplicated events by date/mode/type/source

## SQL scripts

- Create staging tables:
  - `sql/context_staging_2019.sql`
- Map staging to context tables:
  - `sql/context_mapping_2019.sql`
- Existing context structures and seed:
  - `sql/context_schema.sql`
  - `sql/context_seed.sql`

## Current database status

- `HOLIDAY_STAGING_2019`: seeded with 14 rows (2019 federal/public holidays)
- `WEATHER_STAGING_2019`: created, pending 2019 weather load
- `SERVICE_STAGING_2019`: created, pending 2019 service-event load

## Starter load applied

A sample 2019 starter load was applied to validate flow:
- `WEATHER_STAGING_2019`: 3 rows
- `SERVICE_STAGING_2019`: 3 rows
- mapped into context:
  - `RIDERSHIP_WEATHER_CONTEXT`: 3 informative rows (out of 365 dates)
  - `RIDERSHIP_SERVICE_CONTEXT`: 3 rows

Files for starter input:
- `data/context/weather_2019_template.csv`
- `data/context/service_2019_template.csv`
- `sql/templates/load_context_staging_sample_2019.sql`
