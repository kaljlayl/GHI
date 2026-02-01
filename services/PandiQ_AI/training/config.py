"""
Configuration for the Digital IHR Officer Training Pipeline.

This file allows easy switching between different base models
(PandemIQ-Llama, Llama-3.1, Meerkat, DeepSeek, etc.)
"""

import os
from dataclasses import dataclass, field
from typing import Optional, List
from pathlib import Path


@dataclass
class ModelConfig:
    """Configuration for a single model."""
    name: str
    path: str
    description: str = ""
    quantization: str = "4bit"
    max_seq_length: int = 4096
    
    
@dataclass
class TeacherModelConfig(ModelConfig):
    """Configuration specific to teacher models (for CoT generation)."""
    temperature: float = 0.3  # Low temp for consistent reasoning
    max_new_tokens: int = 1024


@dataclass
class StudentModelConfig(ModelConfig):
    """Configuration specific to student models (for fine-tuning)."""
    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    target_modules: List[str] = field(default_factory=lambda: [
        "q_proj", "k_proj", "v_proj", "o_proj", 
        "gate_proj", "up_proj", "down_proj"
    ])


# =============================================================================
# PRE-CONFIGURED MODEL OPTIONS
# =============================================================================

# Teacher Models (for Chain-of-Thought generation)
TEACHER_MODELS = {
    "deepseek-r1-distill": TeacherModelConfig(
        name="DeepSeek-R1-Distill-Llama-8B",
        path="deepseek-ai/DeepSeek-R1-Distill-Llama-8B",
        description="Best for logical reasoning and CoT generation",
        temperature=0.3,
        max_new_tokens=1024
    ),
    "deepseek-r1-distill-local": TeacherModelConfig(
        name="DeepSeek-R1-Distill-Llama-8B (Local)",
        path=str(Path(__file__).parent.parent.parent.parent / "models" / "DeepSeek-R1-Distill-Llama-8B"),
        description="Local copy of DeepSeek-R1-Distill",
        temperature=0.3,
        max_new_tokens=1024
    ),
}

# Student Models (for fine-tuning as the IHR Officer)
STUDENT_MODELS = {
    "llama-3.1-8b-instruct-local": StudentModelConfig(
        name="Llama-3.1-8B-Instruct (Local)",
        path=str(Path(__file__).parent.parent.parent.parent / "models" / "Llama-3.1-8B-Instruct"),
        description="Local copy of Llama-3.1-8B-Instruct - best baseline for fine-tuning",
        lora_r=16,
        lora_alpha=32
    ),
    "llama-3.1-8b-instruct": StudentModelConfig(
        name="Llama-3.1-8B-Instruct",
        path="meta-llama/Llama-3.1-8B-Instruct",
        description="Best baseline for general fine-tuning, stable ecosystem",
        lora_r=16,
        lora_alpha=32
    ),
    "meerkat-8b": StudentModelConfig(
        name="Llama-3-Meerkat-8B",
        path="dmis-lab/Llama-3-Meerkat-8B",
        description="Medical domain specialist, excellent for clinical NER",
        lora_r=16,
        lora_alpha=32
    ),
    "bio-medical-llama": StudentModelConfig(
        name="Bio-Medical-Llama-3-8B",
        path="ContactDoctor/Bio-Medical-Llama-3-8B",
        description="Biomedical domain specialist",
        lora_r=16,
        lora_alpha=32
    ),
}


@dataclass
class TrainingConfig:
    """Complete training pipeline configuration."""
    
    # Model Selection
    teacher_model_key: str = "deepseek-r1-distill-local"
    student_model_key: str = "llama-3.1-8b-instruct-local"
    
    # Data Paths
    training_data_dir: str = ""
    output_dir: str = ""
    
    # Training Hyperparameters
    num_epochs: int = 3
    batch_size: int = 4
    gradient_accumulation_steps: int = 4
    learning_rate: float = 2e-4
    warmup_ratio: float = 0.03
    
    # Data Generation
    synthetic_negatives_count: int = 500
    use_teacher_for_cot: bool = True
    
    # Hardware
    device: str = "auto"
    quantization: str = "4bit"
    cuda_memory_fraction: float = 0.7
    
    def __post_init__(self):
        """Set default paths based on project structure."""
        base_dir = Path(__file__).parent.parent.parent.parent
        
        if not self.training_data_dir:
            self.training_data_dir = str(base_dir / "training_data")
        
        if not self.output_dir:
            self.output_dir = str(base_dir / "models" / "ihr_officer_lora")
    
    @property
    def teacher_config(self) -> TeacherModelConfig:
        """Get the selected teacher model configuration."""
        if self.teacher_model_key not in TEACHER_MODELS:
            raise ValueError(f"Unknown teacher model: {self.teacher_model_key}. "
                           f"Available: {list(TEACHER_MODELS.keys())}")
        return TEACHER_MODELS[self.teacher_model_key]
    
    @property
    def student_config(self) -> StudentModelConfig:
        """Get the selected student model configuration."""
        if self.student_model_key not in STUDENT_MODELS:
            raise ValueError(f"Unknown student model: {self.student_model_key}. "
                           f"Available: {list(STUDENT_MODELS.keys())}")
        return STUDENT_MODELS[self.student_model_key]
    
    @classmethod
    def from_env(cls) -> "TrainingConfig":
        """Create configuration from environment variables."""
        return cls(
            teacher_model_key=os.getenv("IHR_TEACHER_MODEL", "deepseek-r1-distill-local"),
            student_model_key=os.getenv("IHR_STUDENT_MODEL", "llama-3.1-8b-instruct-local"),
            training_data_dir=os.getenv("IHR_TRAINING_DATA_DIR", ""),
            output_dir=os.getenv("IHR_OUTPUT_DIR", ""),
            num_epochs=int(os.getenv("IHR_EPOCHS", "3")),
            batch_size=int(os.getenv("IHR_BATCH_SIZE", "4")),
            learning_rate=float(os.getenv("IHR_LEARNING_RATE", "2e-4")),
            device=os.getenv("IHR_DEVICE", "auto"),
            quantization=os.getenv("IHR_QUANTIZATION", "4bit"),
            cuda_memory_fraction=float(os.getenv("CUDA_MEMORY_FRACTION", "0.7")),
        )
    
    @classmethod
    def from_json(cls, json_path: str) -> "TrainingConfig":
        """Load configuration from a JSON file."""
        import json
        with open(json_path, 'r') as f:
            data = json.load(f)
        return cls(**data)
    
    def to_json(self, json_path: str):
        """Save configuration to a JSON file."""
        import json
        from dataclasses import asdict
        with open(json_path, 'w') as f:
            json.dump(asdict(self), f, indent=2)
    
    def add_custom_teacher_model(
        self,
        key: str,
        name: str,
        path: str,
        description: str = "",
        **kwargs
    ):
        """Add a custom teacher model to the registry."""
        TEACHER_MODELS[key] = TeacherModelConfig(
            name=name,
            path=path,
            description=description,
            **kwargs
        )
        self.teacher_model_key = key
    
    def add_custom_student_model(
        self,
        key: str,
        name: str,
        path: str,
        description: str = "",
        **kwargs
    ):
        """Add a custom student model to the registry."""
        STUDENT_MODELS[key] = StudentModelConfig(
            name=name,
            path=path,
            description=description,
            **kwargs
        )
        self.student_model_key = key


def get_default_config() -> TrainingConfig:
    """Get the default training configuration."""
    return TrainingConfig()


def list_available_models():
    """Print all available pre-configured models."""
    print("\n=== TEACHER MODELS (for Chain-of-Thought generation) ===")
    for key, config in TEACHER_MODELS.items():
        print(f"  {key}:")
        print(f"    Name: {config.name}")
        print(f"    Path: {config.path}")
        print(f"    Description: {config.description}")
        print()
    
    print("\n=== STUDENT MODELS (for fine-tuning) ===")
    for key, config in STUDENT_MODELS.items():
        print(f"  {key}:")
        print(f"    Name: {config.name}")
        print(f"    Path: {config.path}")
        print(f"    Description: {config.description}")
        print(f"    LoRA r={config.lora_r}, alpha={config.lora_alpha}")
        print()


if __name__ == "__main__":
    list_available_models()
