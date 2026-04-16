from fastapi import APIRouter, HTTPException, Query

from backend.models.request_models import (
    FeedbackRequest,
    FeedbackResponse,
    FeedbackReviewListResponse,
    FeedbackReviewUpdateRequest,
)
from backend.services.feedback_service import create_feedback, list_feedback, update_feedback_review

router = APIRouter(tags=["feedback"])


@router.post("/feedback", response_model=FeedbackResponse)
def submit_feedback(payload: FeedbackRequest) -> FeedbackResponse:
    try:
        feedback_id = create_feedback(payload.model_dump())
        return FeedbackResponse(feedback_id=feedback_id, status="saved")
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Feedback could not be saved") from exc


@router.get("/feedback/review", response_model=FeedbackReviewListResponse)
def review_feedback(
    status: str = Query(default="all"),
    limit: int = Query(default=50, ge=1, le=200),
) -> FeedbackReviewListResponse:
    try:
        payload = list_feedback(status_filter=status, limit=limit)
        return FeedbackReviewListResponse(**payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Feedback review list could not be loaded") from exc


@router.post("/feedback/review/{feedback_id}", response_model=FeedbackResponse)
def update_review(feedback_id: str, payload: FeedbackReviewUpdateRequest) -> FeedbackResponse:
    try:
        update_feedback_review(feedback_id, payload.model_dump())
        return FeedbackResponse(feedback_id=feedback_id, status="saved")
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Feedback review could not be updated") from exc
