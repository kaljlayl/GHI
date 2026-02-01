"""
Digital IHR Officer Training Pipeline

This package provides tools for training AI systems to automate
IHR Annex 2 assessment and generate WHO-style Disease Outbreak News reports.

Quick Start:
    from training import IHROfficerPipeline, TrainingConfig
    
    # Use default configuration (PandemIQ-Llama as student)
    config = TrainingConfig()
    pipeline = IHROfficerPipeline(config)
    
    # Or switch to a different model
    config = TrainingConfig(student_model_key="llama-3.1-8b-instruct")
    pipeline = IHROfficerPipeline(config)
    
    # Generate training data and train
    pipeline.generate_training_data(ebola_csv="path/to/data.csv")
    pipeline.train_student_model()
"""

from .config import (
    TrainingConfig,
    TeacherModelConfig,
    StudentModelConfig,
    TEACHER_MODELS,
    STUDENT_MODELS,
    get_default_config,
    list_available_models,
)

from .ihr_officer_pipeline import (
    IHROfficerPipeline,
    IHRPreFilter,
    IHRAssessment,
    IHRCriterion,
    NotificationLevel,
    TrainingExample,
    TeacherModel,
    DataLinearizer,
    TrainingDataGenerator,
    IHROfficerTrainer,
    ALWAYS_NOTIFIABLE_PATHOGENS,
    ASSESSMENT_REQUIRED_PATHOGENS,
)

__all__ = [
    # Configuration
    "TrainingConfig",
    "TeacherModelConfig", 
    "StudentModelConfig",
    "TEACHER_MODELS",
    "STUDENT_MODELS",
    "get_default_config",
    "list_available_models",
    
    # Pipeline
    "IHROfficerPipeline",
    "IHRPreFilter",
    "IHRAssessment",
    "IHRCriterion",
    "NotificationLevel",
    "TrainingExample",
    "TeacherModel",
    "DataLinearizer",
    "TrainingDataGenerator",
    "IHROfficerTrainer",
    
    # Constants
    "ALWAYS_NOTIFIABLE_PATHOGENS",
    "ASSESSMENT_REQUIRED_PATHOGENS",
]

__version__ = "1.0.0"
