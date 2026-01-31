"""
RLHF API Endpoints

Provides API endpoints for:
- Preference collection (A/B comparisons)
- Training job management
- Model version management
- RLHF statistics
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional
from uuid import UUID
from datetime import datetime
from pydantic import BaseModel

from app.database import get_db
from app.models.schema import User
from app.auth import get_current_user
from app.ml.preference_db import PreferenceStore, PreferenceChoice, PreferencePair
from app.ml.training_queue import TrainingJobQueue, JobType, JobStatus

router = APIRouter()


# ============== Pydantic Models ==============

class PreferencePairCreate(BaseModel):
    """Create a new preference pair."""
    prompt: str
    response_a: str
    response_b: str
    signal_id: Optional[UUID] = None
    response_a_metadata: Optional[dict] = None
    response_b_metadata: Optional[dict] = None


class PreferencePairResponse(BaseModel):
    """Preference pair response."""
    id: UUID
    prompt: str
    response_a: str
    response_b: str
    signal_id: Optional[UUID]
    preference: Optional[str]
    reviewer_notes: Optional[str]
    confidence: Optional[float]
    created_at: datetime
    reviewed_at: Optional[datetime]

    class Config:
        from_attributes = True


class PreferenceSubmit(BaseModel):
    """Submit a preference."""
    preference: str  # "A", "B", "E", "N"
    notes: Optional[str] = None
    confidence: Optional[float] = None


class FeedbackSubmit(BaseModel):
    """Submit feedback for an AI output."""
    signal_id: UUID
    ai_output: dict
    verdict: str  # "verified", "rejected", "partially_correct"
    correction: Optional[dict] = None
    notes: Optional[str] = None


class TrainingJobCreate(BaseModel):
    """Create a training job."""
    job_type: str  # "reward_model", "ppo", "sft"
    config: dict
    parent_version: Optional[str] = None


class TrainingJobResponse(BaseModel):
    """Training job response."""
    id: UUID
    job_type: str
    status: str
    progress: float
    current_step: int
    total_steps: Optional[int]
    metrics: dict
    output_path: Optional[str]
    error_message: Optional[str]
    model_version: Optional[str]
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]

    class Config:
        from_attributes = True


class ModelVersionResponse(BaseModel):
    """Model version response."""
    id: UUID
    version: str
    version_type: str
    artifact_path: str
    metrics: dict
    is_active: str
    created_at: datetime
    notes: Optional[str]

    class Config:
        from_attributes = True


class PreferenceStatsResponse(BaseModel):
    """Preference statistics."""
    total_pairs: int
    reviewed_pairs: int
    pending_pairs: int
    trained_pairs: int
    available_for_training: int
    preference_distribution: dict
    total_feedback_logs: int


class QueueStatusResponse(BaseModel):
    """Training queue status."""
    pending_jobs: int
    running_jobs: int
    completed_jobs: int
    failed_jobs: int
    current_job: Optional[str]
    worker_active: bool


# ============== Preference Endpoints ==============

@router.post("/preferences", response_model=PreferencePairResponse)
def create_preference_pair(
    data: PreferencePairCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new preference pair for human evaluation."""
    store = PreferenceStore(db)
    pair = store.create_preference_pair(
        prompt=data.prompt,
        response_a=data.response_a,
        response_b=data.response_b,
        signal_id=data.signal_id,
        response_a_metadata=data.response_a_metadata,
        response_b_metadata=data.response_b_metadata
    )
    db.commit()
    return pair


@router.get("/preferences/pending", response_model=List[PreferencePairResponse])
def get_pending_preferences(
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get preference pairs awaiting human review."""
    store = PreferenceStore(db)
    return store.get_pending_pairs(limit=limit)


@router.get("/preferences/{pair_id}", response_model=PreferencePairResponse)
def get_preference_pair(
    pair_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get a specific preference pair."""
    pair = db.query(PreferencePair).filter(PreferencePair.id == pair_id).first()
    if not pair:
        raise HTTPException(status_code=404, detail="Preference pair not found")
    return pair


@router.post("/preferences/{pair_id}/submit", response_model=PreferencePairResponse)
def submit_preference(
    pair_id: UUID,
    data: PreferenceSubmit,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Submit a human preference for a pair."""
    try:
        preference = PreferenceChoice(data.preference)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid preference. Must be one of: A, B, E, N"
        )

    store = PreferenceStore(db)
    try:
        pair = store.submit_preference(
            pair_id=pair_id,
            preference=preference,
            reviewer_id=current_user.id,
            notes=data.notes,
            confidence=data.confidence
        )
        db.commit()
        return pair
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/preferences/stats", response_model=PreferenceStatsResponse)
def get_preference_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get preference data statistics."""
    store = PreferenceStore(db)
    return store.get_statistics()


@router.post("/feedback")
def submit_feedback(
    data: FeedbackSubmit,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Submit feedback for an AI output."""
    store = PreferenceStore(db)
    log = store.log_feedback(
        signal_id=data.signal_id,
        ai_output=data.ai_output,
        verdict=data.verdict,
        reviewer_id=current_user.id,
        correction=data.correction,
        notes=data.notes
    )
    db.commit()
    return {"id": str(log.id), "status": "logged"}


@router.post("/feedback/convert")
def convert_feedback_to_preferences(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Convert feedback logs to preference pairs for training."""
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    store = PreferenceStore(db)
    count = store.convert_feedback_to_preferences()
    db.commit()
    return {"converted": count}


@router.post("/preferences/export")
def export_training_data(
    output_path: str = "./data/preferences_export.json",
    format: str = "json",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Export preference data for external training."""
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    store = PreferenceStore(db)
    path = store.export_training_data(output_path, format)
    return {"exported_to": path}


# ============== Training Job Endpoints ==============

@router.post("/training/jobs", response_model=TrainingJobResponse)
def create_training_job(
    data: TrainingJobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new training job."""
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    try:
        job_type = JobType(data.job_type)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid job type. Must be one of: reward_model, ppo, sft"
        )

    queue = TrainingJobQueue(db)
    job = queue.create_job(
        job_type=job_type,
        config=data.config,
        requested_by=current_user.id,
        parent_version=data.parent_version
    )
    return job


@router.get("/training/jobs", response_model=List[TrainingJobResponse])
def list_training_jobs(
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """List recent training jobs."""
    queue = TrainingJobQueue(db)
    return queue.get_recent_jobs(limit=limit)


@router.get("/training/jobs/{job_id}", response_model=TrainingJobResponse)
def get_training_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get a specific training job."""
    queue = TrainingJobQueue(db)
    job = queue.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/training/jobs/{job_id}/cancel")
def cancel_training_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Cancel a pending or running job."""
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    queue = TrainingJobQueue(db)
    if queue.cancel_job(job_id):
        return {"status": "cancelled"}
    raise HTTPException(status_code=400, detail="Cannot cancel job")


@router.get("/training/queue/status", response_model=QueueStatusResponse)
def get_queue_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get training queue status."""
    queue = TrainingJobQueue(db)
    return queue.get_queue_status()


@router.post("/training/queue/start")
def start_training_worker(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Start the training worker."""
    if current_user.role not in ["Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    queue = TrainingJobQueue(db)
    queue.start_worker()
    return {"status": "worker_started"}


@router.post("/training/queue/stop")
def stop_training_worker(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Stop the training worker."""
    if current_user.role not in ["Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    queue = TrainingJobQueue(db)
    queue.stop_worker()
    return {"status": "worker_stopped"}


# ============== Model Version Endpoints ==============

@router.get("/models/versions", response_model=List[ModelVersionResponse])
def list_model_versions(
    version_type: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """List model versions."""
    queue = TrainingJobQueue(db)
    return queue.list_versions(version_type=version_type, limit=limit)


@router.get("/models/versions/active/{version_type}", response_model=ModelVersionResponse)
def get_active_version(
    version_type: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get the active version for a model type."""
    queue = TrainingJobQueue(db)
    version = queue.get_active_version(version_type)
    if not version:
        raise HTTPException(status_code=404, detail=f"No active {version_type} version")
    return version


@router.post("/models/versions/{version}/activate")
def activate_model_version(
    version: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Set a version as active."""
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    queue = TrainingJobQueue(db)
    if queue.set_active_version(version):
        return {"status": "activated", "version": version}
    raise HTTPException(status_code=404, detail="Version not found")


# ============== Quick Training Triggers ==============

@router.post("/training/reward-model/start")
async def start_reward_model_training(
    background_tasks: BackgroundTasks,
    min_samples: int = 100,
    epochs: int = 3,
    batch_size: int = 8,
    learning_rate: float = 2e-5,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Quick-start reward model training with defaults."""
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    # Check if we have enough data
    store = PreferenceStore(db)
    stats = store.get_statistics()

    if stats["available_for_training"] < min_samples:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient training data: {stats['available_for_training']} available, need {min_samples}"
        )

    # Create job
    queue = TrainingJobQueue(db)
    job = queue.create_job(
        job_type=JobType.REWARD_MODEL,
        config={
            "min_samples": min_samples,
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "exclude_used": True,
            "min_confidence": 0.5
        },
        requested_by=current_user.id
    )

    return {
        "job_id": str(job.id),
        "status": "created",
        "available_samples": stats["available_for_training"]
    }


@router.post("/training/ppo/start")
async def start_ppo_training(
    background_tasks: BackgroundTasks,
    reward_model_version: Optional[str] = None,
    epochs: int = 1,
    steps_per_epoch: int = 100,
    batch_size: int = 4,
    learning_rate: float = 1e-5,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Quick-start PPO training with defaults."""
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    queue = TrainingJobQueue(db)

    # Check for reward model
    if not reward_model_version:
        active = queue.get_active_version("reward_model")
        if not active:
            raise HTTPException(
                status_code=400,
                detail="No active reward model. Train one first or specify reward_model_version"
            )
        reward_model_version = active.version

    job = queue.create_job(
        job_type=JobType.PPO,
        config={
            "reward_model_version": reward_model_version,
            "epochs": epochs,
            "steps_per_epoch": steps_per_epoch,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "ppo_epochs": 4,
            "kl_penalty": "kl",
            "init_kl_coef": 0.2
        },
        requested_by=current_user.id
    )

    return {
        "job_id": str(job.id),
        "status": "created",
        "reward_model_version": reward_model_version
    }
