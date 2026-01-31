"""
Training Job Queue for RLHF

Manages background training jobs for reward model and PPO training.
Handles job scheduling, status tracking, and model version management.
"""

import logging
import threading
import time
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, Any, List
from uuid import UUID, uuid4
import json

from sqlalchemy import Column, String, DateTime, Text, Integer, Float, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID as PGUUID, JSONB
from sqlalchemy.orm import Session

from app.database import Base
from app.models.schema import ModelVersion

logger = logging.getLogger(__name__)


class JobStatus(str, Enum):
    """Training job status."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobType(str, Enum):
    """Type of training job."""
    REWARD_MODEL = "reward_model"
    PPO = "ppo"
    SFT = "sft"  # Supervised fine-tuning


class TrainingJob(Base):
    """
    Represents a training job in the queue.
    """
    __tablename__ = "training_jobs"

    id = Column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)

    # Job configuration
    job_type = Column(SQLEnum(JobType), nullable=False)
    config = Column(JSONB, default=dict)  # Training hyperparameters

    # Status tracking
    status = Column(SQLEnum(JobStatus), default=JobStatus.PENDING)
    progress = Column(Float, default=0.0)  # 0-100
    current_step = Column(Integer, default=0)
    total_steps = Column(Integer, nullable=True)

    # Results
    metrics = Column(JSONB, default=dict)  # Training metrics
    output_path = Column(String(500), nullable=True)  # Path to saved model/adapter
    error_message = Column(Text, nullable=True)

    # Timing
    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    # Requester
    requested_by = Column(PGUUID(as_uuid=True), nullable=True)

    # Model versioning
    model_version = Column(String(100), nullable=True)
    parent_version = Column(String(100), nullable=True)  # Version this builds on


class TrainingJobQueue:
    """
    Manages the training job queue and execution.
    """

    def __init__(self, db: Session):
        self.db = db
        self._worker_thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        self._current_job: Optional[TrainingJob] = None

    def create_job(
        self,
        job_type: JobType,
        config: Dict[str, Any],
        requested_by: Optional[UUID] = None,
        parent_version: Optional[str] = None
    ) -> TrainingJob:
        """
        Create a new training job.

        Args:
            job_type: Type of training (reward_model, ppo, sft)
            config: Training configuration/hyperparameters
            requested_by: User who requested the job
            parent_version: Model version to build upon

        Returns:
            Created TrainingJob
        """
        job = TrainingJob(
            job_type=job_type,
            config=config,
            requested_by=requested_by,
            parent_version=parent_version
        )
        self.db.add(job)
        self.db.commit()
        logger.info(f"Created training job {job.id} of type {job_type}")
        return job

    def get_job(self, job_id: UUID) -> Optional[TrainingJob]:
        """Get a job by ID."""
        return self.db.query(TrainingJob).filter(TrainingJob.id == job_id).first()

    def get_pending_jobs(self) -> List[TrainingJob]:
        """Get all pending jobs in order."""
        return (
            self.db.query(TrainingJob)
            .filter(TrainingJob.status == JobStatus.PENDING)
            .order_by(TrainingJob.created_at)
            .all()
        )

    def get_recent_jobs(self, limit: int = 20) -> List[TrainingJob]:
        """Get recent jobs."""
        return (
            self.db.query(TrainingJob)
            .order_by(TrainingJob.created_at.desc())
            .limit(limit)
            .all()
        )

    def cancel_job(self, job_id: UUID) -> bool:
        """Cancel a pending or running job."""
        job = self.get_job(job_id)
        if not job:
            return False

        if job.status in [JobStatus.PENDING, JobStatus.RUNNING]:
            job.status = JobStatus.CANCELLED
            job.completed_at = datetime.utcnow()
            self.db.commit()
            logger.info(f"Cancelled job {job_id}")
            return True
        return False

    def update_job_progress(
        self,
        job_id: UUID,
        progress: float,
        current_step: int,
        metrics: Optional[Dict] = None
    ):
        """Update job progress."""
        job = self.get_job(job_id)
        if job:
            job.progress = progress
            job.current_step = current_step
            if metrics:
                job.metrics = {**job.metrics, **metrics}
            self.db.commit()

    def complete_job(
        self,
        job_id: UUID,
        output_path: str,
        metrics: Dict[str, Any],
        model_version: Optional[str] = None
    ):
        """Mark a job as completed."""
        job = self.get_job(job_id)
        if job:
            job.status = JobStatus.COMPLETED
            job.progress = 100.0
            job.output_path = output_path
            job.metrics = metrics
            job.model_version = model_version
            job.completed_at = datetime.utcnow()
            self.db.commit()
            logger.info(f"Job {job_id} completed. Output: {output_path}")

    def fail_job(self, job_id: UUID, error_message: str):
        """Mark a job as failed."""
        job = self.get_job(job_id)
        if job:
            job.status = JobStatus.FAILED
            job.error_message = error_message
            job.completed_at = datetime.utcnow()
            self.db.commit()
            logger.error(f"Job {job_id} failed: {error_message}")

    def create_model_version(
        self,
        version: str,
        version_type: str,
        artifact_path: str,
        training_job_id: Optional[UUID] = None,
        parent_version: Optional[str] = None,
        metrics: Optional[Dict] = None,
        config: Optional[Dict] = None,
        notes: Optional[str] = None,
        created_by: Optional[UUID] = None
    ) -> ModelVersion:
        """
        Register a new model version.

        Args:
            version: Version string (e.g., "v1.0.0", "reward-2024-01-15")
            version_type: Type of model artifact (stored in training_config)
            artifact_path: Path to saved model (adapter_path)
            training_job_id: Job that produced this version (stored in training_config)
            parent_version: Version this was trained from (stored in training_config)
            metrics: Evaluation metrics (reward_score from metrics if available)
            config: Training config used
            notes: Human-readable notes (stored in training_config)
            created_by: User who created (stored in training_config)

        Returns:
            Created ModelVersion
        """
        # Store extended info in training_config since schema.py has limited fields
        training_config = config or {}
        training_config["version_type"] = version_type
        if training_job_id:
            training_config["training_job_id"] = str(training_job_id)
        if parent_version:
            training_config["parent_version"] = parent_version
        if metrics:
            training_config["metrics"] = metrics
        if notes:
            training_config["notes"] = notes
        if created_by:
            training_config["created_by"] = str(created_by)

        model_version = ModelVersion(
            version=version,
            adapter_path=artifact_path,
            training_config=training_config,
            is_active=False
        )
        self.db.add(model_version)
        self.db.commit()
        logger.info(f"Registered model version {version} at {artifact_path}")
        return model_version

    def get_active_version(self, version_type: str) -> Optional[ModelVersion]:
        """Get the currently active version for a model type."""
        # Since version_type is stored in training_config, we query all active and filter
        active_versions = (
            self.db.query(ModelVersion)
            .filter(ModelVersion.is_active == True)
            .all()
        )
        for v in active_versions:
            if v.training_config and v.training_config.get("version_type") == version_type:
                return v
        return None

    def set_active_version(self, version: str) -> bool:
        """Set a version as the active deployment."""
        model_version = (
            self.db.query(ModelVersion)
            .filter(ModelVersion.version == version)
            .first()
        )
        if not model_version:
            return False

        version_type = None
        if model_version.training_config:
            version_type = model_version.training_config.get("version_type")

        # Deactivate current active version of same type
        if version_type:
            for v in self.db.query(ModelVersion).filter(ModelVersion.is_active == True).all():
                if v.training_config and v.training_config.get("version_type") == version_type:
                    v.is_active = False

        # Activate new version
        model_version.is_active = True
        model_version.activated_at = datetime.utcnow()
        self.db.commit()
        logger.info(f"Set {version} as active {version_type}")
        return True

    def list_versions(
        self,
        version_type: Optional[str] = None,
        limit: int = 50
    ) -> List[ModelVersion]:
        """List model versions."""
        query = self.db.query(ModelVersion)
        versions = query.order_by(ModelVersion.created_at.desc()).limit(limit * 2).all()

        if version_type:
            # Filter by version_type stored in training_config
            versions = [
                v for v in versions
                if v.training_config and v.training_config.get("version_type") == version_type
            ][:limit]
        else:
            versions = versions[:limit]

        return versions

    def get_queue_status(self) -> Dict[str, Any]:
        """Get overall queue status."""
        pending = self.db.query(TrainingJob).filter(
            TrainingJob.status == JobStatus.PENDING
        ).count()
        running = self.db.query(TrainingJob).filter(
            TrainingJob.status == JobStatus.RUNNING
        ).count()
        completed = self.db.query(TrainingJob).filter(
            TrainingJob.status == JobStatus.COMPLETED
        ).count()
        failed = self.db.query(TrainingJob).filter(
            TrainingJob.status == JobStatus.FAILED
        ).count()

        return {
            "pending_jobs": pending,
            "running_jobs": running,
            "completed_jobs": completed,
            "failed_jobs": failed,
            "current_job": str(self._current_job.id) if self._current_job else None,
            "worker_active": self._worker_thread is not None and self._worker_thread.is_alive()
        }

    def start_worker(self):
        """Start the background worker thread."""
        if self._worker_thread and self._worker_thread.is_alive():
            logger.warning("Worker already running")
            return

        self._stop_flag.clear()
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()
        logger.info("Training worker started")

    def stop_worker(self):
        """Stop the background worker thread."""
        self._stop_flag.set()
        if self._worker_thread:
            self._worker_thread.join(timeout=10)
        logger.info("Training worker stopped")

    def _worker_loop(self):
        """Background worker that processes jobs.

        Creates a new database session per iteration to avoid thread-safety issues
        with request-scoped sessions.
        """
        from app.database import SessionLocal

        while not self._stop_flag.is_set():
            # Create fresh session for each iteration to avoid thread-safety issues
            db = SessionLocal()
            try:
                # Check for pending jobs using fresh session
                pending_jobs = (
                    db.query(TrainingJob)
                    .filter(TrainingJob.status == JobStatus.PENDING)
                    .order_by(TrainingJob.created_at)
                    .all()
                )
                if pending_jobs:
                    job = pending_jobs[0]
                    self._execute_job_with_session(job, db)
                else:
                    # No jobs, sleep
                    time.sleep(10)
            except Exception as e:
                logger.error(f"Worker error: {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                time.sleep(30)
            finally:
                db.close()

    def _execute_job(self, job: TrainingJob):
        """Execute a single training job (legacy, uses self.db)."""
        self._execute_job_with_session(job, self.db)

    def _execute_job_with_session(self, job: TrainingJob, db: Session):
        """Execute a single training job with explicit session."""
        self._current_job = job
        job.status = JobStatus.RUNNING
        job.started_at = datetime.utcnow()
        db.commit()

        try:
            logger.info(f"Starting job {job.id} ({job.job_type})")

            if job.job_type == JobType.REWARD_MODEL:
                self._train_reward_model_with_session(job, db)
            elif job.job_type == JobType.PPO:
                self._train_ppo_with_session(job, db)
            elif job.job_type == JobType.SFT:
                self._train_sft(job)
            else:
                raise ValueError(f"Unknown job type: {job.job_type}")

        except Exception as e:
            self._fail_job_with_session(job.id, str(e), db)
            logger.exception(f"Job {job.id} failed")
        finally:
            self._current_job = None

    def _fail_job_with_session(self, job_id: UUID, error_message: str, db: Session):
        """Mark a job as failed using explicit session."""
        job = db.query(TrainingJob).filter(TrainingJob.id == job_id).first()
        if job:
            job.status = JobStatus.FAILED
            job.error_message = error_message
            job.completed_at = datetime.utcnow()
            db.commit()
            logger.error(f"Job {job_id} failed: {error_message}")

    def _train_reward_model(self, job: TrainingJob):
        """Execute reward model training (legacy, uses self.db)."""
        self._train_reward_model_with_session(job, self.db)

    def _train_reward_model_with_session(self, job: TrainingJob, db: Session):
        """Execute reward model training with explicit session."""
        try:
            from app.ml.reward_model import RewardModel
            from app.ml.preference_db import PreferenceStore
        except ImportError as e:
            raise RuntimeError(
                f"ML dependencies not installed. Install torch and transformers to use RLHF training. "
                f"Missing: {e.name}"
            )

        config = job.config

        # Get training data
        store = PreferenceStore(db)
        training_data = store.get_training_data(
            min_confidence=config.get("min_confidence", 0.5),
            exclude_used=config.get("exclude_used", True)
        )

        if len(training_data) < config.get("min_samples", 100):
            raise ValueError(
                f"Insufficient training data: {len(training_data)} samples, "
                f"need at least {config.get('min_samples', 100)}"
            )

        # Prepare data
        prompts = [d["prompt"] for d in training_data]
        responses_a = [d["response_a"] for d in training_data]
        responses_b = [d["response_b"] for d in training_data]
        preferences = [d["preference"] for d in training_data]

        # Train
        reward_model = RewardModel(model_name=config.get("base_model", "distilbert-base-uncased"))

        output_dir = config.get("output_dir", f"./models/reward_model/{job.id}")

        metrics = reward_model.train(
            prompts=prompts,
            responses_a=responses_a,
            responses_b=responses_b,
            preferences=preferences,
            output_dir=output_dir,
            epochs=config.get("epochs", 3),
            batch_size=config.get("batch_size", 8),
            learning_rate=config.get("learning_rate", 2e-5)
        )

        # Mark data as used
        pair_ids = [UUID(d["id"]) for d in training_data]
        store.mark_as_trained(pair_ids, str(job.id))

        # Create version using db session
        version = f"reward-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        self._create_model_version_with_session(
            db=db,
            version=version,
            version_type="reward_model",
            artifact_path=output_dir,
            training_job_id=job.id,
            metrics=metrics,
            config=config
        )

        self._complete_job_with_session(job.id, output_dir, metrics, version, db)

    def _create_model_version_with_session(
        self,
        db: Session,
        version: str,
        version_type: str,
        artifact_path: str,
        training_job_id: Optional[UUID] = None,
        parent_version: Optional[str] = None,
        metrics: Optional[Dict] = None,
        config: Optional[Dict] = None,
        notes: Optional[str] = None,
        created_by: Optional[UUID] = None
    ) -> ModelVersion:
        """Register a new model version with explicit session."""
        training_config = config or {}
        training_config["version_type"] = version_type
        if training_job_id:
            training_config["training_job_id"] = str(training_job_id)
        if parent_version:
            training_config["parent_version"] = parent_version
        if metrics:
            training_config["metrics"] = metrics
        if notes:
            training_config["notes"] = notes
        if created_by:
            training_config["created_by"] = str(created_by)

        model_version = ModelVersion(
            version=version,
            adapter_path=artifact_path,
            training_config=training_config,
            is_active=False
        )
        db.add(model_version)
        db.commit()
        logger.info(f"Registered model version {version} at {artifact_path}")
        return model_version

    def _complete_job_with_session(
        self,
        job_id: UUID,
        output_path: str,
        metrics: Dict[str, Any],
        model_version: Optional[str],
        db: Session
    ):
        """Mark a job as completed with explicit session."""
        job = db.query(TrainingJob).filter(TrainingJob.id == job_id).first()
        if job:
            job.status = JobStatus.COMPLETED
            job.progress = 100.0
            job.output_path = output_path
            job.metrics = metrics
            job.model_version = model_version
            job.completed_at = datetime.utcnow()
            db.commit()
            logger.info(f"Job {job_id} completed. Output: {output_path}")

    def _train_ppo(self, job: TrainingJob):
        """Execute PPO training (legacy, uses self.db)."""
        self._train_ppo_with_session(job, self.db)

    def _train_ppo_with_session(self, job: TrainingJob, db: Session):
        """Execute PPO training with explicit session."""
        try:
            from app.ml.ppo_trainer import PPOTrainerWrapper
            from app.ml.reward_model import RewardModel
        except ImportError as e:
            raise RuntimeError(
                f"ML dependencies not installed. Install torch and transformers to use RLHF training. "
                f"Missing: {e.name}"
            )

        config = job.config

        # Load reward model
        reward_model_version = config.get("reward_model_version")
        if reward_model_version:
            rm_version = db.query(ModelVersion).filter(
                ModelVersion.version == reward_model_version
            ).first()
            if rm_version:
                reward_model = RewardModel()
                reward_model.load(rm_version.adapter_path)
            else:
                raise ValueError(f"Reward model version not found: {reward_model_version}")
        else:
            # Use active reward model
            active_rm = self.get_active_version("reward_model")
            if active_rm:
                reward_model = RewardModel()
                reward_model.load(active_rm.adapter_path)
            else:
                raise ValueError("No reward model available for PPO training")

        # Create PPO trainer
        trainer = PPOTrainerWrapper(
            reward_model=reward_model,
            learning_rate=config.get("learning_rate", 1e-5),
            batch_size=config.get("batch_size", 4),
            ppo_epochs=config.get("ppo_epochs", 4),
            kl_penalty=config.get("kl_penalty", "kl"),
            init_kl_coef=config.get("init_kl_coef", 0.2)
        )

        # Get training prompts (from config or generate)
        prompts = config.get("prompts", [])
        if not prompts:
            # TODO: Generate prompts from signals
            raise ValueError("No training prompts provided")

        output_dir = config.get("output_dir", f"./models/ppo_adapters/{job.id}")

        # Train
        results = trainer.train(
            prompts=prompts,
            epochs=config.get("epochs", 1),
            steps_per_epoch=config.get("steps_per_epoch", 100),
            batch_size=config.get("batch_size", 4),
            save_steps=config.get("save_steps", 50),
            output_dir=output_dir
        )

        # Create version
        version = f"ppo-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        self._create_model_version_with_session(
            db=db,
            version=version,
            version_type="ppo_adapter",
            artifact_path=output_dir,
            training_job_id=job.id,
            parent_version=job.parent_version,
            metrics={"total_steps": results["total_steps"]},
            config=config
        )

        trainer.cleanup()
        self._complete_job_with_session(job.id, output_dir, results, version, db)

    def _train_sft(self, job: TrainingJob):
        """Execute supervised fine-tuning."""
        # Placeholder for SFT training
        # This would integrate with the existing sft_instruct_lora.py
        raise NotImplementedError("SFT training not yet implemented via queue")
