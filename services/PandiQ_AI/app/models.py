"""Pydantic models for request/response validation."""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class AnalysisRequest(BaseModel):
    """Request model for signal analysis."""

    text: str = Field(..., description="Text content to analyze")
    task: str = Field(
        default="triage",
        description="Analysis task: 'triage' for priority scoring or 'assessment' for RRA"
    )
    context: Optional[Dict] = Field(
        default=None,
        description="Additional context information (location, source, metadata)"
    )


class AnalysisResponse(BaseModel):
    """Response model for signal analysis results."""

    priority_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Priority score from 0 (low) to 100 (high)"
    )
    classification: str = Field(
        ...,
        description="Classification category (e.g., outbreak, rumor, misinformation)"
    )
    summary: str = Field(
        ...,
        description="Brief summary of the signal"
    )
    suggested_actions: List[str] = Field(
        ...,
        description="List of recommended actions"
    )
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence score from 0.0 to 1.0"
    )
    rra_data: Optional[Dict] = Field(
        default=None,
        description="Rapid Risk Assessment data (if task is 'assessment')"
    )
