import logging

from fastapi import APIRouter, HTTPException

from backend.etl.etl import run_ingest
from backend.models.request_models import IngestResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ingest"])


@router.post("/ingest", response_model=IngestResponse)
def ingest() -> IngestResponse:
    try:
        result = run_ingest()
        return IngestResponse(**result)
    except Exception as exc:
        logger.exception("Ingest failed: %s", exc)
        raise HTTPException(status_code=500, detail="Ingest failed") from exc
