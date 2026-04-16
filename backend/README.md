# TransitGPT Malaysia Backend

FastAPI backend for chat-driven transport usage analytics and ingestion.

## Current Backend Architecture

- API server: FastAPI
- Chat SQL execution: Python `oracledb`
- ETL/load execution: Python `oracledb` batch `MERGE`
- LLM modes:
  - `rules` (deterministic)
  - `oci_genai` (OCI GenAI SQL + answer generation)
- SQL safety model:
  - `SELECT` only
  - headline `RIDERSHIP` table plus station `RIDERSHIP_RAPIDRAIL_OD` where supported
  - disallowed DDL/DML blocked

## Structure

```text
backend/
  main.py                        # FastAPI app wiring
  config.py                      # Structured settings loader
  requirements.txt               # Python dependencies
  .env                           # Active backend config file
  .env.example                   # Config template

  db/
    connection.py                # Wallet-aware Oracle connection

  models/
    request_models.py            # ChatRequest model (question + optional session_id)

  routes/
    health.py                    # GET /health
    ingest.py                    # POST /ingest
    chat.py                      # POST /chat orchestration + session memory

  services/
    sql_service.py               # Guardrails + python-oracledb execution + dashboard cache
    llm_service.py               # SQL generation + answer generation
    insight_service.py           # Summary + plain-language dashboard insights
    relationship_service.py      # Station-vs-network movement analysis and contribution drivers

  etl/
    api_client.py                # Source API fetch/retry
    etl.py                       # Normalize + batching orchestration
    oracle_loader.py             # python-oracledb MERGE upsert into Oracle tables

  scripts/
    start_backend_9000.sh
    test_context_chat.sh
    test_conversational_chat.sh
    test_behavior_switch_chat.sh
    test_relationship_chat.sh
    validate_ingest_idempotency.py
```

## Config System

```bash
cp backend/.env.example backend/.env
```

Backend loads `backend/.env` automatically, then applies environment-specific overlays and OS overrides.

Load order:
- `backend/.env`
- `backend/.env.<TRANSPORTAI_ENV>` if present
- `TRANSPORTAI_CONFIG_FILE=/path/to/file.env` if set
- explicit OS environment variables override all file values

Private backend groups:
- `app`: API title and version
- `api`: host and port
- `logging`: level and log format
- `database`: Oracle credentials, wallet, pool settings, and optional Easy Connect inputs
- `llm`: rule or OCI GenAI settings
- `data`: source URLs, ETL batching, and retry settings

Key config entries:

```bash
TRANSPORTAI_ENV=development
APP_NAME=TransitGPT Malaysia API
APP_VERSION=0.1.0
API_HOST=0.0.0.0
API_PORT=9000
LOG_LEVEL=INFO
LOG_FORMAT=%(asctime)s | %(levelname)s | %(name)s | %(message)s

LLM_PROVIDER=rules
LLM_MODEL=cohere.command-r-08-2024
LLM_TEMPERATURE=0.1
LLM_MAX_TOKENS=96
LLM_ANSWER_MAX_TOKENS=220
LLM_SQL_CACHE_TTL_SECONDS=600

OCI_GENAI_COMPARTMENT_ID=
OCI_GENAI_ENDPOINT=
OCI_AUTH_TYPE=api_key
OCI_CONFIG_FILE=/home/opc/.oci/config.syazwan
OCI_CONFIG_PROFILE=DEFAULT
OCI_REGION=us-chicago-1

ORACLE_USER=HKTR1G2
ORACLE_PASSWORD=change-me
ORACLE_DSN=hkt202602_high
ORACLE_CONNECT_STRING=
ORACLE_HOST=
ORACLE_PORT=1522
ORACLE_SERVICE_NAME=
ORACLE_CLOUDCONFIG_ZIP=/home/opc/wallet/Wallet_HKT202602.zip
ORACLE_CONFIG_DIR=/home/opc/wallet
ORACLE_WALLET_LOCATION=/home/opc/wallet
ORACLE_WALLET_PASSWORD=
ORACLE_POOL_MIN=1
ORACLE_POOL_MAX=6
ORACLE_POOL_INCREMENT=1
ORACLE_STMT_CACHE_SIZE=40

DATA_SOURCE_URL=https://storage.data.gov.my/transportation/ridership_headline.csv
DATA_SOURCE_FORMAT=csv
DATA_FROM_YEAR=2020
RAPIDRAIL_OD_URL_TEMPLATE=https://storage.data.gov.my/transportation/rail/rapidrail_{year}_daily.csv
RAPIDRAIL_OD_CHUNK_SIZE=50000
RAPIDRAIL_OD_BATCH_SIZE=500
REQUEST_TIMEOUT_SECONDS=30
MAX_RETRIES=3
BACKOFF_FACTOR=1.0
BATCH_SIZE=200
```

Oracle connection strategy:
- current default stays on wallet + TNS alias via `ORACLE_DSN`
- optional Easy Connect is supported by `ORACLE_CONNECT_STRING`
- you can also build Easy Connect from `ORACLE_HOST`, `ORACLE_PORT`, and `ORACLE_SERVICE_NAME`

## Run

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 9000
```

or use the helper, which reads `API_HOST` and `API_PORT` from config before startup:

```bash
./backend/scripts/start_backend_9000.sh
```

## Migration Notes

- Old flat values still work because `backend/config.py` exposes compatibility aliases.
- New code should prefer grouped settings like `settings.database`, `settings.api`, and `settings.data`.
- Keep secrets in backend env files or OS env vars only. Do not copy them into the frontend.

## Quick Usage

Health check:

```bash
curl http://localhost:9000/health
```

Chat:

```bash
curl -X POST http://localhost:9000/chat \
  -H "Content-Type: application/json" \
  -d '{"question":"Which mode had the highest passenger trips this year?","session_id":"demo-session-1"}'
```

Ingest:

```bash
curl -X POST http://localhost:9000/ingest
```

Direct ETL run:

```bash
python -m backend.etl.etl
```

Validation utility:

```bash
python -m backend.scripts.validate_ingest_idempotency
```

Conversational regression:

```bash
./backend/scripts/test_conversational_chat.sh
```

Behavior-switch regression:

```bash
./backend/scripts/test_behavior_switch_chat.sh
```

Relationship-analysis regression:

```bash
./backend/scripts/test_relationship_chat.sh
```

## Endpoint Behavior

### `POST /chat`

Input:
- `question` (required)
- `session_id` (optional, recommended for follow-ups)

Output includes:
- `session_id`
- `sql`
- `answer`
- `suggestions`
- `insights` (`summary`, `items`, `scopeLabel`)
- `chart_data` (`trendData`, `modeData`)
- `kpis`
- `dashboard`

Notes:
- Session memory keeps recent turns for conversational follow-up.
- Short follow-ups such as `show it weekly` and `what about daily` are rewritten against the recent turn when possible.
- Station questions route to `RIDERSHIP_RAPIDRAIL_OD` when OD data is loaded.
- Relationship-analysis questions can compare a recent station focus against overall rail usage or overall ridership when the date scope overlaps across both datasets.
- Relationship-analysis questions can also return month-to-month station contribution drivers and top movement-similarity rankings for the busiest stations.
- If GenAI SQL violates guardrails, backend falls back to rule SQL.
- Answer generation is grounded on SQL rows + KPI + dashboard context.

Relationship-analysis examples:
- `does AG07: Masjid Jamek move in the same direction as overall rail usage this year?`
- `which stations explain the March increase?`
- `which top stations are most correlated with overall rail trend this year?`
- `compare station trend and total ridership trend for this year`

Relationship-analysis limits:
- Current relationship analysis is strongest inside the shared overlap between headline ridership and Rapid Rail OD data.
- At the moment, that shared overlap is effectively `2026`, because station OD data is currently maintained for `2026` only.
- Correlation-style answers in this MVP describe movement similarity and contribution; they do not prove causation.

### `POST /ingest`

- Pulls source data from Data.gov.my.
- Normalizes into `RIDERSHIP_DATE | MODE_NAME | RIDERSHIP`.
- Keeps only rows from `DATA_FROM_YEAR` onward during refreshes.
- Uses python-oracledb batch `MERGE` upsert into `RIDERSHIP`.

### `GET /health`

- Simple service liveness response.
