from contextlib import contextmanager
import hashlib
from pathlib import Path
import threading
from typing import Any, Optional
import tempfile
import zipfile

import oracledb

from backend.config import settings


class OracleConfigError(RuntimeError):
    pass


_POOL_LOCK = threading.Lock()
_POOL: Optional[oracledb.ConnectionPool] = None
_DB = settings.database


def _validate_config() -> None:
    if not _DB.user or not _DB.password or not _DB.resolved_dsn:
        raise OracleConfigError(
            "Oracle credentials are missing. Set ORACLE_USER, ORACLE_PASSWORD, and ORACLE_DSN or Easy Connect settings."
        )
    if not _DB.wallet_location:
        raise OracleConfigError(
            "Oracle wallet configuration is missing. Set ORACLE_WALLET_LOCATION."
        )


def _is_connect_descriptor(dsn: str) -> bool:
    return dsn.lstrip().startswith("(")


def _find_wallet_zip(wallet_location: str) -> Optional[str]:
    wallet_path = Path(wallet_location)
    if wallet_path.is_file() and wallet_path.suffix.lower() == ".zip":
        return str(wallet_path)
    if wallet_path.is_dir():
        matches = sorted(wallet_path.glob("Wallet_*.zip"))
        if matches:
            return str(matches[0])
    return None


def _extract_wallet_zip(wallet_zip_path: str) -> str:
    wallet_zip = Path(wallet_zip_path)
    stat = wallet_zip.stat()
    signature = f"{wallet_zip.resolve()}:{stat.st_mtime_ns}:{stat.st_size}"
    digest = hashlib.sha256(signature.encode("utf-8")).hexdigest()[:16]
    extract_dir = Path(tempfile.gettempdir()) / f"oracle_wallet_{digest}"
    marker = extract_dir / ".wallet_ready"

    if marker.exists():
        return str(extract_dir)

    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(wallet_zip) as zf:
        zf.extractall(extract_dir)
    marker.write_text("ok", encoding="ascii")
    return str(extract_dir)


def _build_connect_params() -> tuple[str, str, str, str]:
    dsn = _DB.resolved_dsn
    wallet_location = _DB.wallet_location
    config_dir = _DB.config_dir
    wallet_password = _DB.wallet_password

    if _is_connect_descriptor(dsn):
        return dsn, wallet_location, config_dir, wallet_password

    if config_dir and Path(config_dir, "tnsnames.ora").exists():
        return dsn, wallet_location, config_dir, wallet_password

    wallet_zip = _find_wallet_zip(wallet_location)
    if wallet_zip:
        extracted_wallet_dir = _extract_wallet_zip(wallet_zip)
        return dsn, extracted_wallet_dir, extracted_wallet_dir, wallet_password

    return dsn, wallet_location, config_dir, wallet_password


def _build_connect_kwargs() -> dict[str, Any]:
    _validate_config()
    dsn, wallet_location, config_dir, wallet_password = _build_connect_params()

    connect_kwargs: dict[str, Any] = {
        "user": _DB.user,
        "password": _DB.password,
        "dsn": dsn,
    }
    if wallet_location:
        connect_kwargs["wallet_location"] = wallet_location
    if config_dir:
        connect_kwargs["config_dir"] = config_dir
    if wallet_password:
        connect_kwargs["wallet_password"] = wallet_password
    return connect_kwargs


def get_pool() -> oracledb.ConnectionPool:
    global _POOL

    with _POOL_LOCK:
        if _POOL is None:
            _POOL = oracledb.create_pool(
                min=_DB.pool_min,
                max=_DB.pool_max,
                increment=_DB.pool_increment,
                stmtcachesize=_DB.statement_cache_size,
                **_build_connect_kwargs(),
            )
        return _POOL


def get_connection() -> oracledb.Connection:
    return get_pool().acquire()


def close_pool() -> None:
    global _POOL

    with _POOL_LOCK:
        if _POOL is not None:
            _POOL.close()
            _POOL = None


@contextmanager
def get_cursor():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        yield conn, cursor
    finally:
        cursor.close()
        conn.close()
