from pydantic import BaseModel, Field
from typing import Any, Optional


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1)
    session_id: Optional[str] = None


class FeedbackRequest(BaseModel):
    session_id: Optional[str] = Field(default=None, max_length=128)
    message_id: Optional[str] = Field(default=None, max_length=128)
    question: str = Field(..., min_length=1)
    answer: str = Field(..., min_length=1)
    sql: str = Field(default="", max_length=20000)
    feedback_type: str = Field(..., pattern="^(positive|negative)$")
    issue_type: Optional[str] = Field(
        default=None,
        pattern="^(wrong_answer|wrong_chart|wrong_scope|missing_context|other)?$",
    )
    comment: str = Field(default="", max_length=4000)
    dashboard: Optional[dict[str, Any]] = None


class FeedbackResponse(BaseModel):
    feedback_id: str
    status: str


class DatasetCoverageItem(BaseModel):
    loaded: bool
    startDate: str = ""
    endDate: str = ""
    coverageText: str


class DatasetCoverageResponse(BaseModel):
    main: DatasetCoverageItem
    station: DatasetCoverageItem


class FeedbackReviewItem(BaseModel):
    feedback_id: str
    session_id: str
    message_id: str
    question: str
    answer: str
    sql: str
    feedback_type: str
    issue_type: str
    comment: str
    dashboard: Optional[dict[str, Any]] = None
    created_at: str
    review_status: str
    review_note: str
    reviewed_at: str
    reviewed_by: str


class FeedbackReviewListResponse(BaseModel):
    items: list[FeedbackReviewItem]
    total: int
    status_filter: str


class FeedbackReviewUpdateRequest(BaseModel):
    review_status: str = Field(..., pattern="^(open|accepted|dismissed)$")
    review_note: str = Field(default="", max_length=4000)
    reviewed_by: str = Field(default="", max_length=128)


class IngestResponse(BaseModel):
    total_rows: int
    success_batches: int
    failed_batches: int
