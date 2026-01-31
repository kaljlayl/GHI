# ML Module for RLHF Pipeline
"""
This module contains the machine learning components for training
and fine-tuning PandemIQ-Llama using RLHF.

Components:
- PreferenceStore: Preference data collection and management
- TrainingJobQueue: Background training job queue management

Note: torch-dependent modules (ModelLoader, RewardModel, PPOTrainerWrapper)
are only used by pandemiq-service which has torch installed.
"""

# Only import modules that don't require torch
from app.ml.preference_db import PreferenceStore, PreferenceChoice, PreferencePair, FeedbackLog
from app.ml.training_queue import TrainingJobQueue, JobType, JobStatus, TrainingJob

__all__ = [
    "PreferenceStore",
    "PreferenceChoice",
    "PreferencePair",
    "FeedbackLog",
    "TrainingJobQueue",
    "JobType",
    "JobStatus",
    "TrainingJob",
]
