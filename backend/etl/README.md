# Backend ETL Usage

ETL loads Data.gov.my transport usage data into Oracle table `RIDERSHIP`.

## ETL Architecture

- No MCP in runtime ETL path.
- DB writes use direct Oracle driver (`oracledb`).
- Load strategy uses batch `MERGE` upsert keyed by:
  - `RIDERSHIP_DATE`
  - `MODE_NAME`

## Source

- `https://storage.data.gov.my/transportation/ridership_headline.csv`

## Transform

Normalized columns:
- `RIDERSHIP_DATE`
- `MODE_NAME`
- `RIDERSHIP`

Behavior:
- detects date column from source payload
- melts wide mode columns to long-form rows
- converts date and numeric values
- filters rows to `DATA_FROM_YEAR` onward
- drops invalid/null records

## Load

- Batch upsert into `RIDERSHIP` using Oracle `MERGE`
- Normal refreshes also remove any rows older than `DATA_FROM_YEAR`
- Existing rows: update `RIDERSHIP`
- New rows: insert record

## Config File

For this project, ETL uses the same backend config file as the API:

```bash
cp backend/.env.example backend/.env
```

Edit `backend/.env` with the Oracle and source settings you want. The ETL code loads that file through `backend/config.py`.

Override order:
- default source: `backend/.env`
- optional environment overlay: `backend/.env.<TRANSPORTAI_ENV>`
- optional alternate file: `TRANSPORTAI_CONFIG_FILE=/path/to/file.env`
- explicit OS environment variables still override file values

ETL-relevant config groups:
- `database`: Oracle credentials, wallet, and pool settings
- `data`: headline source URL, OD source template, retry settings, and batch sizes

Key ETL-related entries:

```bash
ORACLE_USER=HKTR1G2
ORACLE_PASSWORD=change-me
ORACLE_DSN=hkt202602_high
ORACLE_CONNECT_STRING=
ORACLE_CLOUDCONFIG_ZIP=/home/opc/wallet/Wallet_HKT202602.zip
ORACLE_CONFIG_DIR=/home/opc/wallet
ORACLE_WALLET_LOCATION=/home/opc/wallet
ORACLE_WALLET_PASSWORD=
ORACLE_STMT_CACHE_SIZE=40

DATA_SOURCE_URL=https://storage.data.gov.my/transportation/ridership_headline.csv
DATA_FROM_YEAR=2020
REQUEST_TIMEOUT_SECONDS=30
MAX_RETRIES=3
BACKOFF_FACTOR=1.0
BATCH_SIZE=200
```

## Run

API-driven ingest:

```bash
curl -X POST http://localhost:9000/ingest
```

Direct ETL run:

```bash
python -m backend.etl.etl
```

Rapid Rail OD load (current station dataset path):

```bash
python -m backend.scripts.load_rapidrail_od_year --from-year 2026 --replace-existing
```

Idempotency validation:

```bash
python -m backend.scripts.validate_ingest_idempotency
```

Context metadata load (2019 weather/service CSVs into staging + mapped context tables):

```bash
python -m backend.scripts.load_context_2019
```

Optional staging-only load:

```bash
python -m backend.scripts.load_context_2019 --skip-mapping
```

## Folder Quick Map

- `backend/etl/api_client.py` - API fetch + retry + DataFrame conversion
- `backend/etl/etl.py` - transform + batch orchestration
- `backend/etl/oracle_loader.py` - Oracle `MERGE` batch writer
- `backend/etl/rapidrail_od_etl.py` - chunked Rapid Rail OD normalization + Oracle load
- `backend/etl/context_loader.py` - CSV validation + Oracle load for 2019 context metadata
