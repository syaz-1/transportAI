# TransitGPT Malaysia - AI Transport Intelligence MVP

TransitGPT Malaysia helps non-technical users ask natural-language questions about Malaysia public transport usage and see matching visual answers only when the question benefits from them.

## What This App Does

- Ingests Malaysia transport usage data from Data.gov.my.
- Stores normalized data in Oracle Autonomous Database table `RIDERSHIP`.
- Accepts natural-language questions through `/chat`.
- Generates SQL (rule-based or OCI GenAI), then enforces SQL guardrails.
- Returns both narrative answer and a structured analytics payload for inline visuals, pinned analysis, KPIs, trends, comparisons, and insight summaries.
- Supports chat sessions with follow-up context via `session_id`.
- Supports station questions through `RIDERSHIP_RAPIDRAIL_OD` when Rapid Rail OD data is loaded.

## Recommended Product Plan

The best practical plan is to position TransitGPT Malaysia as an **AI transport usage intelligence app**.

That means the product should focus on:
- trend analysis by day, week, month, and year
- line or mode comparison
- conversational follow-up analysis
- insight generation in plain business language
- service-context explanation when official disruption or maintenance events are available

The current version should not be positioned as:
- a booking app
- a live crowd prediction app
- a route optimizer
- a commuter journey planner

Those use cases need station-level, OD-level, or hourly data that is not present in the current headline ridership dataset.

### Practical rollout sequence

#### 1. Stabilize the current mode-level analytics experience
- Make natural-language understanding reliable for time scope and comparison questions.
- Ensure dashboard grain always matches the question grain.
- Keep answers transparent when the app falls back to a default query.

#### 2. Add station-level Rapid Rail analysis
- Ingest `ridership_od_rapidrail_daily` from Data.gov.my.
- Route station questions to a dedicated `RIDERSHIP_RAPIDRAIL_OD` table instead of the headline `RIDERSHIP` table.
- Support questions like `which station is busiest last month` and `show station trend for AG01: Sentul Timur`.

#### 3. Enrich insights with official service context
- Join official Rapid KL service or maintenance events by date and line.
- Use this to explain dips, spikes, and unusual periods more usefully.

#### 4. Add peak-hour and corridor use cases only when hourly or OD data is available
- This is the phase that can support `8am`, `11am`, or `3pm to 4pm` crowd questions.
- Do not promise this strongly before the data exists.

## Recommended Use Cases

TransitGPT Malaysia is strongest as a transport demand intelligence dashboard for planning, operations review, and stakeholder communication.

### 1. Demand Trend Monitoring
- Show how passenger trips change over time using daily, weekly, biweekly, monthly, or bimonthly views.
- Help teams identify periods of stronger or weaker demand across the available data range.

Example questions:
- `show passenger trip trend by date`
- `show weekly trend for 2025`
- `show bimonthly trend`

### 2. Mode Comparison and Network Mix
- Compare which transport modes contribute the most or least passenger trips.
- Surface how concentrated demand is across the leading modes.

Example questions:
- `which transport mode had the highest passenger trips in 2025?`
- `which mode had the lowest passenger trips?`
- `compare transport usage by mode`

### 3. Rapid Rail Station Analysis
- Use the separate Rapid Rail OD dataset for busiest-station and single-station trend questions.
- Keep station analytics isolated from the headline mode dataset so answers stay honest about data scope.

Example questions:
- `which station is the busiest this year?`
- `which station has the lowest passenger trips last month?`
- `show daily trend for AG01: Sentul Timur`

### 4. Executive Insight Summaries
- Convert charts into plain-language summaries for non-technical audiences.
- Highlight strongest and weakest periods, overall direction, and mode dominance.

Example questions:
- `what are the key insights from this trend?`
- `summarize this transport usage pattern`

### 5. Station-to-Network Relationship Analysis
- Compare one station against the wider rail or overall ridership trend using the data that overlaps across both datasets.
- Show whether a station generally moves with the broader network, and surface which stations contributed most to a month-to-month increase or drop.
- Rank the busiest stations by how closely their daily movement matches the wider rail trend.

Example questions:
- `does AG07: Masjid Jamek move in the same direction as overall rail usage this year?`
- `which stations explain the March increase?`
- `which top stations are most correlated with overall rail trend this year?`
- `compare station trend and total ridership trend for this year`

Notes:
- This relationship analysis currently uses the shared overlap between headline ridership and Rapid Rail station OD data.
- In practice, that means the current relationship view is strongest for `2026` because station OD coverage is currently limited to `2026`.
- These answers describe movement similarity and contribution, not proven causation.

### 6. Follow-Up Analytical Exploration
- Support conversational analysis where users refer back to previous results such as `that month` or `that period`.
- Let users drill from a broad trend into a narrower daily or weekly view without starting over.
- Preserve station context across follow-ups such as `does it move in the same direction as overall rail usage?` after a previous station answer.

Example questions:
- `what is the daily trend on that month`
- `show the weekly trend for that period`
- `which station is the busiest this year?` -> `does it move in the same direction as overall rail usage?`

### 7. Service Context Around Ridership Changes
- Attach official Rapid KL service or maintenance context to ridership trends when relevant events exist in the same time window.
- Help stakeholders see whether a dip or unusual movement happened near a reported technical issue, maintenance item, or service advisory.

Example questions:
- `show passenger trip trend by date`
- `why did usage change around this period?`

## What This App Does Not Yet Do

The current app does not support:
- route-level busiest corridor analysis
- station-pair corridor analysis yet
- hourly peak analysis such as `8am`, `11am`, or `4pm`
- station congestion prediction
- ticket booking or advance seat planning
- commuter-specific journey recommendation

These use cases would require route-level, pair-level, or hourly operational data that is not fully present in the current app experience.

## Runtime Architecture

- API framework: FastAPI (`backend/main.py`)
- Frontend: React + Vite (`frontend/`)
- DB write path (ETL): Python `oracledb` batch `MERGE` execution
- DB read/query path (chat/dashboard): Python `oracledb` queries
- LLM options:
  - `LLM_PROVIDER=rules` (deterministic SQL patterns)
  - `LLM_PROVIDER=oci_genai` (OCI GenAI SQL + answer generation)

### Architecture Diagram

![TransitGPT Malaysia architecture](docs/architecture/transportai-architecture.png)

Editable source:
- [transportai-architecture.drawio](docs/architecture/transportai-architecture.drawio)

## Folder Structure (Quick Description)

```text
transportAI/
  README.md                  # Main project documentation
  changes.md                 # Consolidated change log and current working notes
  AGENTS.md                  # Hackathon environment instructions

  sql/
    schema.sql               # RIDERSHIP table DDL
    indexes.sql              # RIDERSHIP indexes

  backend/
    README.md                # Backend-specific docs
    main.py                  # FastAPI app bootstrap
    config.py                # Structured backend settings loader
    .env                     # Active backend config file
    .env.example             # Example backend config file

    db/
      connection.py          # Oracle connection helpers (wallet-aware)

    models/
      request_models.py      # Request schemas (question + session_id)

    routes/
      health.py              # GET /health
      ingest.py              # POST /ingest
      chat.py                # POST /chat orchestration

    services/
      sql_service.py         # SQL guardrails + python-oracledb query execution + dashboard cache
      llm_service.py         # SQL/answer generation (rules or OCI GenAI)
      insight_service.py     # Summary + plain-language insight generation
      relationship_service.py # Station-vs-network analysis, contribution drivers, and movement similarity ranking

    etl/
      api_client.py          # Source API fetch + retry
      etl.py                 # Normalize + batch ingest orchestration
      oracle_loader.py       # python-oracledb MERGE upsert helpers
      README.md              # ETL-specific docs

    scripts/
      start_backend_9000.sh            # Safe backend restart helper
      test_context_chat.sh             # Context-focused smoke test
      test_conversational_chat.sh      # Single-session conversational regression
      test_behavior_switch_chat.sh     # Context-switch regression across mode, station, and trend intents
      test_relationship_chat.sh        # Relationship-analysis regression for station-vs-network questions
      validate_ingest_idempotency.py   # Ingest consistency check

  frontend/
    README.md                # Frontend-specific docs
    .env.example             # Public frontend config template
    package.json             # Frontend dependencies/scripts
    vite.config.js           # Vite config + proxy
    src/
      config.js              # Public frontend config loader
      pages/ChatPage.jsx     # Chat page state + session handling
      components/            # Chat, dashboard, charts, insights components
      api/client.js          # Axios client (/chat)
      styles.css             # UI theme + responsive styling
```

## Database Setup

Run in Oracle:

```sql
@sql/schema.sql
@sql/indexes.sql
```

Expected table:
- `RIDERSHIP(RIDERSHIP_DATE DATE, MODE_NAME VARCHAR2(50), RIDERSHIP NUMBER)`
- PK: `(RIDERSHIP_DATE, MODE_NAME)`

## Backend Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

Create backend config file:

```bash
cp backend/.env.example backend/.env
```

Then edit `backend/.env` with the values you want.

## Unified Config System

Configuration is now split by responsibility instead of one flat runtime file:

- backend private config: `backend/.env`
- backend environment overlays: `backend/.env.development`, `backend/.env.test`, `backend/.env.production`
- optional backend override file: `TRANSPORTAI_CONFIG_FILE=/path/to/file.env`
- frontend public config: `frontend/.env`, `frontend/.env.development`, `frontend/.env.production`
- final override layer: explicit OS environment variables

Backend config groups:
- `app`: app name and version
- `api`: backend host and port
- `logging`: level and format
- `database`: Oracle credentials, wallet, pool settings, and optional Easy Connect inputs
- `llm`: provider and OCI GenAI settings
- `data`: headline and OD source settings plus ETL retry and batching

Frontend config is public-only:
- only `VITE_*` values are read by the frontend build
- do not put Oracle, wallet, or backend secrets in frontend env files

Backend loading order:
- `backend/.env`
- `backend/.env.<TRANSPORTAI_ENV>` if present
- `TRANSPORTAI_CONFIG_FILE` if provided
- OS environment variables override all file values

Typical backend config values:

```bash
TRANSPORTAI_ENV=development
APP_NAME=TransitGPT Malaysia API
API_HOST=0.0.0.0
API_PORT=9000
LOG_LEVEL=INFO

ORACLE_USER=HKTR1G2
ORACLE_PASSWORD=change-me
ORACLE_DSN=hkt202602_high
ORACLE_CONNECT_STRING=
ORACLE_HOST=
ORACLE_SERVICE_NAME=
ORACLE_CLOUDCONFIG_ZIP=/home/opc/wallet/Wallet_HKT202602.zip
ORACLE_CONFIG_DIR=/home/opc/wallet
ORACLE_WALLET_LOCATION=/home/opc/wallet
ORACLE_WALLET_PASSWORD=
ORACLE_STMT_CACHE_SIZE=40

LLM_PROVIDER=rules
LLM_MODEL=cohere.command-r-08-2024
OCI_AUTH_TYPE=api_key
OCI_CONFIG_FILE=/home/opc/.oci/config.syazwan
OCI_CONFIG_PROFILE=DEFAULT
OCI_REGION=us-chicago-1
OCI_GENAI_COMPARTMENT_ID=

DATA_SOURCE_URL=https://storage.data.gov.my/transportation/ridership_headline.csv
DATA_SOURCE_FORMAT=csv
DATA_FROM_YEAR=2020
RAPIDRAIL_OD_URL_TEMPLATE=https://storage.data.gov.my/transportation/rail/rapidrail_{year}_daily.csv
```

Oracle connection notes:
- default working mode for this app is wallet + TNS alias via `ORACLE_DSN=hkt202602_high`
- optional Easy Connect is supported with `ORACLE_CONNECT_STRING`, or with `ORACLE_HOST` + `ORACLE_PORT` + `ORACLE_SERVICE_NAME`
- keep using the current TNS alias unless you have the actual host and service details for Easy Connect

Run backend:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 9000
```

or use helper script (kills stale listener on port 9000, then starts backend):

```bash
./backend/scripts/start_backend_9000.sh
```

## Frontend Setup

```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0 --port 5173
```

Create frontend config file if you want to override the defaults:

```bash
cp frontend/.env.example frontend/.env
```

Frontend config is intentionally public-only. Safe values include:

```bash
VITE_API_BASE_URL=
VITE_API_TIMEOUT_MS=60000
VITE_API_PROXY_TARGET=http://localhost:9000
VITE_PUBLIC_APP_NAME=TransitGPT Malaysia
VITE_PUBLIC_ASSISTANT_NAME=TransitGPT Assistant
```

Default UI URL:
- `http://localhost:5173`

## Migration Guide

If you were using the older flat setup:

1. Keep your backend secrets in `backend/.env` instead of exporting them manually in every shell.
2. Put backend runtime values like `API_HOST`, `API_PORT`, and `LOG_LEVEL` in `backend/.env`.
3. Put frontend-safe values only in `frontend/.env` with the `VITE_*` prefix.
4. If you need environment-specific overrides, create `backend/.env.test` or `backend/.env.production` and set `TRANSPORTAI_ENV`.
5. If you previously relied only on `ORACLE_DSN`, that still works unchanged.
6. If you later move to Easy Connect, set `ORACLE_CONNECT_STRING` or `ORACLE_HOST` plus `ORACLE_SERVICE_NAME` without changing application code.

## Ingest Usage

```bash
curl -X POST http://localhost:9000/ingest
```

or direct ETL job:

```bash
python -m backend.etl.etl
```

Load Rapid Rail station-level OD data:

```bash
python -m backend.scripts.load_rapidrail_od_year --from-year 2026 --replace-existing
```

Load 2019 context metadata from CSV templates into staging and mapped context tables:

```bash
python -m backend.scripts.load_context_2019
```

## API Endpoints

- `GET /health`
- `POST /chat`
- `POST /ingest`

Example chat request:

```json
{
  "question": "Which mode had the highest passenger trips this year?",
  "session_id": "optional-session-id"
}
```

Quick context smoke test (health + why/suggestion/monthly behavior):

```bash
./backend/scripts/test_context_chat.sh
```

Quick conversational regression (single-session carry-forward across trend, mode, station, count, and scope changes):

```bash
./backend/scripts/test_conversational_chat.sh
```

If you replace the starter weather/service CSVs with fuller 2019 extracts, reload them with:

```bash
python -m backend.scripts.load_context_2019
```

## Stakeholder Demo Script

Use these in order during demo:

1. `Can you show me the trend for last month?`
- Expected: answer stays natural; dashboard shows daily trend with scope label `last month`.

2. `Which mode is the busiest?`
- Expected: answer carries forward `last month`; dashboard switches to a mode result.

3. `Show it weekly.`
- Expected: app keeps the same month scope and converts the previous mode result into a weekly trend.

4. `Which station is the busiest?`
- Expected: app switches to station-level OD data for the same carried scope.

5. `Show the daily trend for AG07: Masjid Jamek.`
- Expected: dashboard returns a station trend for the same scope.

6. Click `New Chat`, then ask: `How many dates are in this dataset?`
- Expected: fresh conversation context, direct count-style answer, and no inherited scope label.

Demo tips:
- Keep one `session_id` per conversation to preserve follow-up context.
- Start a new `session_id` (or `New Chat`) when beginning a fresh scenario.
- If a date-range question returns no data, verify loaded dataset date scope first.

## Documentation Index

- Main overview: `README.md`
- Full change log: `changes.md`
- Backend details: `backend/README.md`
- Frontend details: `frontend/README.md`
- ETL details: `backend/etl/README.md`
