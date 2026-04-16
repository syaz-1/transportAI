# TransitGPT Malaysia - Change Log

## 2026-04-16 (Conversational UX, Feedback Loop, Demo Pack)

### Hybrid Intent for Soft Conversational Questions

- Added a narrow hybrid intent path that uses OCI GenAI only for softer conversational understanding while keeping structured analytics routing deterministic.
- Added hybrid intent config flags in the centralized config:
  - `LLM_HYBRID_INTENT_ENABLED`
  - `LLM_HYBRID_INTENT_CONFIDENCE_THRESHOLD`
- Added intent classification support for:
  - data coverage follow-ups
  - plain-language term definitions
  - app capability or help questions
- Kept rule-based analytics routing as the final authority for trends, rankings, comparisons, station logic, and dashboard shaping.

### Text-Only Conversational Support

- Added plain-language text-only responses for:
  - `ridership`
  - `OD`
  - `LRT`
  - app capability or help questions
- Improved coverage handling for more natural follow-ups such as:
  - `how much history do those station records go back?`
  - `from this period, which is the busiest station`
- Preserved text-only render mode for definition and coverage answers so the UI does not force charts when they are not useful.

### Context Stability Across Chat and Dashboard Switches

- Improved session memory so text-only turns no longer break the most recent analytical focus.
- Follow-up prompts such as:
  - `show it weekly`
  - `show trend for it`
  - `from this period`
  now correctly reuse the most recent relevant analytical focus or scoped period.
- Added a mixed chat/dashboard regression flow to verify context continuity across:
  - definition answers
  - help answers
  - station coverage answers
  - chart-producing analytical follow-ups

### Chart and Dashboard Behavior Adjustments

- Fixed chart visibility for single-result ranking answers so visuals are still available when the backend returns one mode or one station result.
- Confirmed that `what is the busiest route this year` currently resolves to mode-level output, not true corridor analysis, and exposed chart rendering for that result.
- Fixed `what is lrt?` so it now behaves as a clean text-only definition instead of occasionally leaking into analytics routing.
- Reviewed `show monthly trend for last month` and confirmed the current single-point chart is technically correct but not ideal UX; left unchanged for now and avoided it in the live demo path.

### Multi-Pin Analytics Workspace

- Reworked the frontend so users can pin multiple visual answers instead of only one.
- Added a pinned workspace on the right side that now supports:
  - multiple pinned charts
  - per-card removal
  - `Clear All`
- Added a simple guardrail limiting the current UI to 4 pinned analytics cards at once.

### Feedback Capture and Improvement Loop

- Added structured chat feedback support in the UI with:
  - `Helpful`
  - `Needs Fix`
- Added issue categories for negative feedback:
  - `wrong_answer`
  - `wrong_chart`
  - `wrong_scope`
  - `missing_context`
  - `other`
- Added backend persistence for feedback:
  - new `POST /feedback` route
  - Oracle-backed `CHAT_FEEDBACK` table
  - stored payload includes question, answer, SQL, session id, message id, issue type, comment, and dashboard snapshot JSON
- Verified live feedback insert into Oracle and cleaned up smoke-test rows after validation.

### Demo and Presentation Pack

- Added a UI-first demo guide:
  - `docs/demo/demo_use_cases.md`
- Added a browser-based presenter guide:
  - `docs/demo/presenter_script.md`
- Added a repeatable internal demo validation script:
  - `backend/scripts/test_demo_showcase.sh`
- Adjusted the demo flow to use the most stable tested conversational path for live presentation.
- Explicitly separated:
  - live browser demo flow for judges or stakeholders
  - internal shell-based validation for rehearsal only

### Verification

- Re-ran and passed:
  - `bash backend/scripts/test_text_only_chat.sh`
  - `./backend/scripts/test_conversational_chat.sh`
  - `bash backend/scripts/test_mixed_context_chat.sh`
  - `bash backend/scripts/test_demo_showcase.sh`
  - `npm run build`
- Verified:
  - normal `/chat` still works after feedback-route changes
  - `/feedback` saves correctly
  - Oracle smoke-test feedback rows were removed after validation

## 2026-04-16 (Relationship Analysis MVP)

### New Chat-Driven Analysis Use Cases

- Added a new relationship-analysis path for questions that compare a station against broader rail or overall ridership movement.
- Added support for conversational prompts such as:
  - `does it move in the same direction as overall rail usage?`
  - `which stations explain the March increase?`
  - `which top stations are most correlated with overall rail trend this year?`
  - `compare station trend and total ridership trend for this year`
- The chat flow now reuses the recent station context for follow-up relationship questions instead of making the user repeat the station name.

### Dashboard Support

- Added dashboard chart metadata so comparison views can render clearer labels such as:
  - `Indexed Trend Comparison`
  - `Station Contribution to Change`
  - `Correlation Ranking`
- Relationship answers now return both conversational explanation and dashboard-ready comparison payloads.

### Scope and Data Guardrails

- Relationship analysis automatically clamps to the shared overlap between headline ridership data and Rapid Rail OD station data.
- Current practical relationship-analysis scope is strongest for `2026`, because station OD coverage is currently maintained for `2026` only.
- Correlation-style answers describe movement similarity and contribution, not proven causation.

### Verification

- Added `backend/scripts/test_relationship_chat.sh` for relationship-analysis regression coverage.
- Re-ran:
  - `./backend/scripts/test_relationship_chat.sh`
  - `./backend/scripts/test_conversational_chat.sh`
  - `./backend/scripts/test_behavior_switch_chat.sh`
  - `npm run build`

## 2026-04-16 (Python Oracle Runtime, OD Support, Benchmark)

### Runtime Architecture

- Backend runtime now uses direct Python `oracledb` for reads and writes end to end.
- App runtime no longer uses SQLcl subprocess execution for database queries.
- `backend/db/connection.py` now provides a shared Oracle connection pool.
- Wallet handling supports both direct wallet directory config and zip fallback extraction for runtime connections.
- SQLcl remains acceptable for manual operator workflows and MCP tooling, but not for backend runtime execution.

### Database and Load Path

- `backend/services/sql_service.py` now executes read-only SQL directly through Python Oracle connections.
- `backend/etl/oracle_loader.py` now handles both headline ridership and Rapid Rail OD upserts through Python `MERGE` plus `executemany`.
- `backend/scripts/load_service_events_json.py` now loads service-context data through Python Oracle writes.
- Verified Python connectivity using the settings documented in `20260416-db-connection-guide.md`.

### Data Scope and Product Behavior

- Continued using `RIDERSHIP` as the headline daily passenger-trip table for mode and line analytics.
- Continued limiting the maintained headline ridership scope to `2020-01-01` onward.
- Added and used `RIDERSHIP_RAPIDRAIL_OD` as the station-level Rapid Rail daily OD table.
- Current OD operating scope is `2026` only.
- Station questions are now supported when OD data is present, including:
  - busiest station
  - lowest station
  - single-station trend questions
- Updated the user-facing disclaimer in the chat panel so it explains:
  - headline daily trip totals cover `2020` to `Mar 2026`
  - station-level train data currently covers `2026` only
  - source data comes from `Data.gov.my`
  - hourly peak and true route-level analysis are not yet supported

### Verification

- Verified backend health at `http://127.0.0.1:9000/health`.
- Verified live `/chat` responses for both mode and station questions after the Python migration.

### Benchmark

- Added `benchmark.md` with live measurements after the Python migration.
- Measured direct Python query execution versus SQLcl subprocess execution:
  - simple query: `1.0 ms` Python vs `5116.8 ms` SQLcl
  - top-mode aggregate: `17.2 ms` Python vs `6977.4 ms` SQLcl
  - busiest-station query: `62.9 ms` Python vs `5488.5 ms` SQLcl
- Measured live end-to-end `/chat` timings on the current backend:
  - top-mode question: about `138.3 ms` average
  - busiest-station question: about `142.2 ms` average
- Main performance gain comes from removing SQLcl startup overhead on every runtime query.

### Notes

- Any older note that describes backend runtime reads going through SQLcl is now outdated.
- The current steady state is direct Python `oracledb` for runtime reads, ETL writes, and helper loaders.

## 2026-04-14 (Current Consolidated Update)

### Platform and Runtime

- Standardized backend service port to `9000` and frontend to `5173`.
- Confirmed firewall/host accessibility workflow for external browser testing.
- Added and aligned OCI GenAI runtime configuration:
  - `OCI_CONFIG_FILE`, `OCI_CONFIG_PROFILE`, `OCI_REGION`, `OCI_AUTH_TYPE`, `OCI_GENAI_COMPARTMENT_ID`.
- Set OCI target region usage to `us-chicago-1` for GenAI access.

### Database and Data Layer

- Recreated `RIDERSHIP` table to app-required schema:
  - `RIDERSHIP_DATE DATE`
  - `MODE_NAME VARCHAR2(50)`
  - `RIDERSHIP NUMBER`
  - PK on `(RIDERSHIP_DATE, MODE_NAME)`
- Added indexes:
  - `IDX_RIDERSHIP_DATE`
  - `IDX_RIDERSHIP_MODE_NAME`
- Loaded source data into Oracle (`RIDERSHIP`) and validated data availability for app queries.

### ETL

- Kept ETL as direct Oracle load path with `oracledb`.
- ETL continues to:
  - fetch Data.gov.my payload,
  - normalize to (`RIDERSHIP_DATE`, `MODE_NAME`, `RIDERSHIP`),
  - batch `MERGE` into Oracle.
- Improved ETL reliability/logging for batch failures.

### Backend Chat and Analytics

- Added conversational session memory:
  - `session_id` support in request model.
  - in-memory recent turns retained for follow-up context.
  - session cleanup with TTL.
- Implemented GenAI-first SQL generation with guarded fallback:
  - OCI GenAI generates SQL when enabled.
  - strict SQL guardrails enforce SELECT-only and RIDERSHIP-only.
  - automatic fallback to deterministic rule SQL when invalid.
- Added SQL cache for repeated/related questions.
- Improved dashboard query performance:
  - batched SQLcl execution for dashboard data.
  - dashboard response cache (TTL).
- Added question-aware dashboard shaping:
  - trend questions emphasize trend chart,
  - mode questions emphasize mode comparison.
- Fixed answer/dashboard discontinuity:
  - answer generation now receives dashboard summary/anomalies/trend/mode context,
  - anomaly follow-up questions prioritize anomaly list context.

### Frontend UX and Interaction

- Added persistent per-chat session id behavior.
- Added **New Chat** action:
  - resets message history,
  - resets dashboard state,
  - creates a fresh session context.
- Fixed chat scrolling behavior:
  - internal chat window auto-scrolls to latest message,
  - prevents requiring full-page scroll for long conversations.
- Implemented professional visual redesign:
  - stronger visual hierarchy,
  - enhanced KPI cards/charts/alerts styling,
  - improved stakeholder presentation quality.

### Language/Terminology Improvements

- Replaced technical user-facing wording from “ridership” to clearer terms such as:
  - “passenger trips”
  - “transport usage”
- Updated frontend labels/placeholders and backend answer phrasing accordingly.

### Documentation

- Updated root `README.md` with corrected architecture and expanded setup details.
- Updated `backend/README.md` with current API, guardrails, session behavior, and runtime notes.
- Updated `frontend/README.md` with session-aware `/chat` integration and UI behavior.
- Updated `backend/etl/README.md` with current ETL behavior and env details.
- Added this consolidated `changes.md` file.

## Notes / Known Limits

- Dataset currently loaded in environment may represent a limited date range (for example, 2019-only loads). Date-range questions outside loaded scope can return empty results.
- SQL guardrails intentionally restrict queries to the `RIDERSHIP` table to reduce risk and hallucinated SQL.

## 2026-04-14 (Evening Context and Ops Update)

### Backend Logic
- Enforced monthly trend SQL for monthly trend questions (`TRUNC(RIDERSHIP_DATE, 'MM')`).
- Added causal-answer guardrails with context-aware associations (holiday/weather/service) while preserving non-causation wording.
- Added limited-data suggestion mode for recommendation questions.
- Added dashboard summary disclaimer for suggestion intent.

### Context Data and Mapping
- Added 2019-only staging tables and constraints:
  - `HOLIDAY_STAGING_2019`, `WEATHER_STAGING_2019`, `SERVICE_STAGING_2019`
- Added ETL mapping SQL from staging into context tables:
  - `sql/context_mapping_2019.sql`
- Seeded and mapped starter context rows to validate pipeline.

### Operations and Testing
- Added backend safe restart helper:
  - `backend/scripts/start_backend_9000.sh`
- Added context behavior smoke test helper:
  - `backend/scripts/test_context_chat.sh`
- Added repeatable 2019 context CSV loader:
  - `backend/etl/context_loader.py`
  - `backend/scripts/load_context_2019.py`
- Added handoff documentation for next-day continuation:
  - `handoff_2026-04-14.md`
