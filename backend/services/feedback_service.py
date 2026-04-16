import json
import threading
import uuid
from typing import Any

import oracledb

from backend.db.connection import get_connection

_TABLE_LOCK = threading.Lock()
_TABLE_READY = False

_CREATE_FEEDBACK_TABLE_SQL = """
CREATE TABLE CHAT_FEEDBACK (
    FEEDBACK_ID VARCHAR2(36) PRIMARY KEY,
    SESSION_ID VARCHAR2(128),
    MESSAGE_ID VARCHAR2(128),
    QUESTION CLOB NOT NULL,
    ANSWER_TEXT CLOB NOT NULL,
    SQL_TEXT CLOB,
    FEEDBACK_TYPE VARCHAR2(16) NOT NULL,
    ISSUE_TYPE VARCHAR2(32),
    COMMENT_TEXT CLOB,
    DASHBOARD_JSON CLOB,
    CREATED_AT TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
)
""".strip()

_CREATE_FEEDBACK_TIME_INDEX_SQL = """
CREATE INDEX CHAT_FEEDBACK_CREATED_AT_IDX
ON CHAT_FEEDBACK (CREATED_AT)
""".strip()

_ALTER_FEEDBACK_COLUMNS_SQL = (
    "ALTER TABLE CHAT_FEEDBACK ADD ("
    "REVIEW_STATUS VARCHAR2(16) DEFAULT 'open' NOT NULL, "
    "REVIEW_NOTE CLOB, "
    "REVIEWED_AT TIMESTAMP, "
    "REVIEWED_BY VARCHAR2(128)"
    ")"
)

_VALID_REVIEW_STATUSES = {"open", "accepted", "dismissed"}


def _execute_ddl(statement: str) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(statement)
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def _ignore_already_exists(exc: Exception) -> bool:
    if not isinstance(exc, oracledb.DatabaseError):
        return False
    error_obj = exc.args[0] if exc.args else None
    return bool(getattr(error_obj, "code", None) in {955, 1408, 1430})


def _read_lob(value: Any) -> Any:
    if isinstance(value, oracledb.LOB):
        return value.read()
    return value


def _serialize_feedback_row(columns: list[str], values: tuple[Any, ...]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for idx, column in enumerate(columns):
        value = _read_lob(values[idx])
        row[column] = value
    return row


def _normalize_review_status(value: str) -> str:
    normalized = str(value or "").strip().lower()
    return normalized if normalized in _VALID_REVIEW_STATUSES else "open"


def _map_feedback_item(row: dict[str, Any]) -> dict[str, Any]:
    dashboard_raw = str(row.get("DASHBOARD_JSON") or "").strip()
    dashboard_payload: dict[str, Any] | None = None
    if dashboard_raw:
        try:
            parsed = json.loads(dashboard_raw)
            dashboard_payload = parsed if isinstance(parsed, dict) else None
        except Exception:
            dashboard_payload = None

    return {
        "feedback_id": str(row.get("FEEDBACK_ID") or "").strip(),
        "session_id": str(row.get("SESSION_ID") or "").strip(),
        "message_id": str(row.get("MESSAGE_ID") or "").strip(),
        "question": str(row.get("QUESTION") or "").strip(),
        "answer": str(row.get("ANSWER_TEXT") or "").strip(),
        "sql": str(row.get("SQL_TEXT") or "").strip(),
        "feedback_type": str(row.get("FEEDBACK_TYPE") or "").strip(),
        "issue_type": str(row.get("ISSUE_TYPE") or "").strip(),
        "comment": str(row.get("COMMENT_TEXT") or "").strip(),
        "dashboard": dashboard_payload,
        "created_at": str(row.get("CREATED_AT") or "").strip(),
        "review_status": _normalize_review_status(str(row.get("REVIEW_STATUS") or "")),
        "review_note": str(row.get("REVIEW_NOTE") or "").strip(),
        "reviewed_at": str(row.get("REVIEWED_AT") or "").strip(),
        "reviewed_by": str(row.get("REVIEWED_BY") or "").strip(),
    }


def ensure_feedback_table() -> None:
    global _TABLE_READY

    if _TABLE_READY:
        return

    with _TABLE_LOCK:
        if _TABLE_READY:
            return
        for statement in (
            _CREATE_FEEDBACK_TABLE_SQL,
            _CREATE_FEEDBACK_TIME_INDEX_SQL,
            _ALTER_FEEDBACK_COLUMNS_SQL,
        ):
            try:
                _execute_ddl(statement)
            except Exception as exc:
                if not _ignore_already_exists(exc):
                    raise
        _TABLE_READY = True


def create_feedback(payload: dict[str, Any]) -> str:
    ensure_feedback_table()

    feedback_id = str(uuid.uuid4())
    dashboard_json = ""
    dashboard = payload.get("dashboard")
    if isinstance(dashboard, dict) and dashboard:
        dashboard_json = json.dumps(dashboard, ensure_ascii=True)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO CHAT_FEEDBACK (
                FEEDBACK_ID,
                SESSION_ID,
                MESSAGE_ID,
                QUESTION,
                ANSWER_TEXT,
                SQL_TEXT,
                FEEDBACK_TYPE,
                ISSUE_TYPE,
                COMMENT_TEXT,
                DASHBOARD_JSON
            ) VALUES (
                :feedback_id,
                :session_id,
                :message_id,
                :question,
                :answer_text,
                :sql_text,
                :feedback_type,
                :issue_type,
                :comment_text,
                :dashboard_json
            )
            """,
            {
                "feedback_id": feedback_id,
                "session_id": str(payload.get("session_id", "") or "") or None,
                "message_id": str(payload.get("message_id", "") or "") or None,
                "question": str(payload.get("question", "") or ""),
                "answer_text": str(payload.get("answer", "") or ""),
                "sql_text": str(payload.get("sql", "") or "") or None,
                "feedback_type": str(payload.get("feedback_type", "") or ""),
                "issue_type": str(payload.get("issue_type", "") or "") or None,
                "comment_text": str(payload.get("comment", "") or "") or None,
                "dashboard_json": dashboard_json or None,
            },
        )
        conn.commit()
        return feedback_id
    finally:
        cursor.close()
        conn.close()


def list_feedback(status_filter: str = "all", limit: int = 50) -> dict[str, Any]:
    ensure_feedback_table()

    normalized_status = str(status_filter or "all").strip().lower()
    if normalized_status not in {"all", *sorted(_VALID_REVIEW_STATUSES)}:
        normalized_status = "all"
    safe_limit = max(1, min(int(limit), 200))

    where_clause = ""
    binds: dict[str, Any] = {}
    if normalized_status != "all":
        where_clause = "WHERE REVIEW_STATUS = :review_status"
        binds["review_status"] = normalized_status

    count_sql = f"SELECT COUNT(*) AS TOTAL_ROWS FROM CHAT_FEEDBACK {where_clause}"
    list_sql = (
        "SELECT "
        "FEEDBACK_ID, SESSION_ID, MESSAGE_ID, QUESTION, ANSWER_TEXT, SQL_TEXT, "
        "FEEDBACK_TYPE, ISSUE_TYPE, COMMENT_TEXT, DASHBOARD_JSON, "
        "TO_CHAR(CREATED_AT, 'YYYY-MM-DD HH24:MI:SS') AS CREATED_AT, "
        "REVIEW_STATUS, REVIEW_NOTE, "
        "TO_CHAR(REVIEWED_AT, 'YYYY-MM-DD HH24:MI:SS') AS REVIEWED_AT, "
        "REVIEWED_BY "
        f"FROM CHAT_FEEDBACK {where_clause} "
        "ORDER BY CREATED_AT DESC "
        f"FETCH FIRST {safe_limit} ROWS ONLY"
    )

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(count_sql, binds)
        total_row = cursor.fetchone() or (0,)
        total = int(total_row[0] or 0)

        cursor.execute(list_sql, binds)
        columns = [str(column[0]) for column in (cursor.description or [])]
        items = [_map_feedback_item(_serialize_feedback_row(columns, values)) for values in cursor.fetchall()]
        return {
            "items": items,
            "total": total,
            "status_filter": normalized_status,
        }
    finally:
        cursor.close()
        conn.close()


def update_feedback_review(feedback_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_feedback_table()

    normalized_status = _normalize_review_status(str(payload.get("review_status") or "open"))
    review_note = str(payload.get("review_note", "") or "")
    reviewed_by = str(payload.get("reviewed_by", "") or "")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if normalized_status == "open":
            cursor.execute(
                """
                UPDATE CHAT_FEEDBACK
                SET REVIEW_STATUS = 'open',
                    REVIEW_NOTE = :review_note,
                    REVIEWED_BY = NULL,
                    REVIEWED_AT = NULL
                WHERE FEEDBACK_ID = :feedback_id
                """,
                {
                    "feedback_id": feedback_id,
                    "review_note": review_note or None,
                },
            )
        else:
            cursor.execute(
                """
                UPDATE CHAT_FEEDBACK
                SET REVIEW_STATUS = :review_status,
                    REVIEW_NOTE = :review_note,
                    REVIEWED_BY = :reviewed_by,
                    REVIEWED_AT = SYSTIMESTAMP
                WHERE FEEDBACK_ID = :feedback_id
                """,
                {
                    "feedback_id": feedback_id,
                    "review_status": normalized_status,
                    "review_note": review_note or None,
                    "reviewed_by": reviewed_by or None,
                },
            )

        if cursor.rowcount == 0:
            raise LookupError("Feedback item not found")

        conn.commit()
        return {
            "feedback_id": feedback_id,
            "review_status": normalized_status,
            "review_note": review_note,
            "reviewed_by": reviewed_by,
        }
    finally:
        cursor.close()
        conn.close()
