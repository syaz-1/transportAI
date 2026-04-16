import logging
import threading
from io import BytesIO
from typing import Any, Optional

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from backend.config import settings

logger = logging.getLogger(__name__)
_SESSION_LOCK = threading.Lock()
_SESSION: Optional[requests.Session] = None
_DATA = settings.data


def _build_session() -> requests.Session:
    retry = Retry(
        total=_DATA.max_retries,
        backoff_factor=_DATA.backoff_factor,
        status_forcelist=_DATA.retry_status_codes,
        allowed_methods=frozenset({"GET"}),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def _get_session() -> requests.Session:
    global _SESSION

    with _SESSION_LOCK:
        if _SESSION is None:
            _SESSION = _build_session()
        return _SESSION


def fetch_api_data(url: Optional[str] = None) -> Any:
    source_url = url or _DATA.source_url
    logger.info("Fetching API data from %s", source_url)
    response = _get_session().get(source_url, timeout=_DATA.request_timeout_seconds)
    response.raise_for_status()
    fmt = (_DATA.source_format or "csv").strip().lower()
    if fmt == "json":
        return response.json()
    return response.content


def source_to_dataframe(payload: Any) -> pd.DataFrame:
    fmt = (_DATA.source_format or "csv").strip().lower()
    if fmt == "csv":
        df = pd.read_csv(BytesIO(payload))
        logger.info("Loaded %s rows from CSV source payload", len(df))
        return df

    if fmt == "parquet":
        df = pd.read_parquet(BytesIO(payload))
        logger.info("Loaded %s rows from Parquet source payload", len(df))
        return df

    if isinstance(payload, list):
        df = pd.DataFrame(payload)
    elif isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            df = pd.DataFrame(payload["data"])
        else:
            df = pd.DataFrame([payload])
    else:
        raise ValueError(f"Unsupported payload type: {type(payload)}")

    logger.info("Loaded %s rows from source payload", len(df))
    return df
