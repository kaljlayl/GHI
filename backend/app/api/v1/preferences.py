"""
Preference Collection API for RLHF

Endpoints for collecting human preferences between AI responses.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime, timezone
from uuid import UUID

from app.database import get_db
from app.models.schema import Preference, Signal, User, ModelVersion
from app.auth import get_current_user

router = APIRouter()


# === Pydantic Schemas ===

class PreferenceCreate(BaseModel):
    signal_id: UUID
    prompt: str
    response_a: str
    response_b: str
    preferred: str  # 'A', 'B', or 'E'
    notes: Optional[str] = None


class PreferenceResponse(BaseModel):
    id: UUID
    signal_id: UUID
    prompt: str
    response_a: str
    response_b: str
    preferred: str
    user_id: UUID
    notes: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class PreferenceStats(BaseModel):
    total_preferences: int
    preferences_by_choice: dict
    recent_count: int  # Last 24 hours


class ModelVersionResponse(BaseModel):
    id: UUID
    version: str
    adapter_path: str
    base_model: str
    training_samples: int
    reward_score: Optional[float]
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class GenerateComparisonRequest(BaseModel):
    signal_id: UUID


class GenerateComparisonResponse(BaseModel):
    signal_id: UUID
    prompt: str
    response_a: str
    response_b: str


# === Endpoints ===

@router.post("/", response_model=PreferenceResponse)
def submit_preference(
    preference: PreferenceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Submit a preference between two AI responses.
    
    Requires: Analyst, Senior Analyst, Director, or Admin role.
    """
    if current_user.role not in ["Analyst", "Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    # Validate preference value
    if preference.preferred not in ['A', 'B', 'E']:
        raise HTTPException(
            status_code=400,
            detail="Preferred must be 'A', 'B', or 'E' (equal)"
        )

    # Verify signal exists
    signal = db.query(Signal).filter(Signal.id == preference.signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")

    # Create preference record
    db_preference = Preference(
        signal_id=preference.signal_id,
        prompt=preference.prompt,
        response_a=preference.response_a,
        response_b=preference.response_b,
        preferred=preference.preferred,
        user_id=current_user.id,
        notes=preference.notes
    )
    db.add(db_preference)
    db.commit()
    db.refresh(db_preference)

    return db_preference


@router.get("/", response_model=List[PreferenceResponse])
def list_preferences(
    skip: int = 0,
    limit: int = 50,
    signal_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """List preference records with optional filtering."""
    if current_user.role not in ["Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    query = db.query(Preference)
    if signal_id:
        query = query.filter(Preference.signal_id == signal_id)

    return query.order_by(Preference.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/stats", response_model=PreferenceStats)
def get_preference_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get statistics about collected preferences."""
    if current_user.role not in ["Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    total = db.query(Preference).count()

    # Count by choice
    choices = {'A': 0, 'B': 0, 'E': 0}
    for pref in db.query(Preference.preferred).all():
        choices[pref[0]] = choices.get(pref[0], 0) + 1

    # Recent count (last 24 hours)
    from datetime import timedelta
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    recent = db.query(Preference).filter(Preference.created_at >= yesterday).count()

    return PreferenceStats(
        total_preferences=total,
        preferences_by_choice=choices,
        recent_count=recent
    )


@router.post("/generate-comparison", response_model=GenerateComparisonResponse)
async def generate_comparison(
    request: GenerateComparisonRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Generate two AI responses for comparison.
    
    Uses the active model (or base model if none active) to generate
    two responses with different sampling for comparison.
    """
    if current_user.role not in ["Analyst", "Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    # Get signal
    signal = db.query(Signal).filter(Signal.id == request.signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")

    # Build prompt from signal
    prompt = _build_prompt_from_signal(signal)

    # Check for active model version
    active_model = db.query(ModelVersion).filter(ModelVersion.is_active == True).first()
    adapter_name = active_model.version if active_model else None

    # Generate two responses with different temperatures
    try:
        from app.ml.model_loader import ModelLoader

        response_a = ModelLoader.generate(
            prompt,
            max_new_tokens=512,
            temperature=0.7,
            adapter_name=adapter_name
        )
        response_b = ModelLoader.generate(
            prompt,
            max_new_tokens=512,
            temperature=0.9,  # Higher temperature for variety
            adapter_name=adapter_name
        )
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail=f"Model generation failed: {str(e)}"
        )

    return GenerateComparisonResponse(
        signal_id=signal.id,
        prompt=prompt,
        response_a=response_a,
        response_b=response_b
    )


# === Model Version Endpoints ===

@router.get("/models", response_model=List[ModelVersionResponse])
def list_model_versions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """List all trained model versions."""
    if current_user.role not in ["Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    return db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).all()


@router.post("/models/{version}/activate")
def activate_model(
    version: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Activate a specific model version."""
    if current_user.role != "Admin":
        raise HTTPException(status_code=403, detail="Admin only")

    model = db.query(ModelVersion).filter(ModelVersion.version == version).first()
    if not model:
        raise HTTPException(status_code=404, detail="Model version not found")

    # Deactivate all other models
    db.query(ModelVersion).update({ModelVersion.is_active: False})

    # Activate this one
    model.is_active = True
    model.activated_at = datetime.now(timezone.utc)
    db.commit()

    return {"message": f"Model {version} activated"}


# === Helper Functions ===

def _build_prompt_from_signal(signal: Signal) -> str:
    """Build a prompt string from signal data."""
    parts = [
        f"Disease: {signal.disease}",
        f"Location: {signal.country}"
    ]
    if signal.location:
        parts[-1] += f", {signal.location}"
    if signal.cases:
        parts.append(f"Cases: {signal.cases}")
    if signal.deaths:
        parts.append(f"Deaths: {signal.deaths}")
    if signal.description:
        parts.append(f"Description: {signal.description}")

    context = "\n".join(parts)

    return f"""You are a pandemic intelligence analyst. Analyze the following disease outbreak signal and provide:
1. Risk assessment (Critical/High/Medium/Low)
2. Key concerns
3. Recommended actions

Signal Information:
{context}

Analysis:"""
