"""Configuration module for PandemIQ AI Service."""

import os
from typing import Optional


class Config:
    """Configuration settings loaded from environment variables."""

    # Model settings
    MODEL_NAME: str = (
        os.getenv("PANDEMIQ_MODEL_NAME")
        or os.getenv("MODEL_NAME")
        or "Paschalidis-NOC-Lab/PandemIQ-Llama"
    )
    MODEL_PATH: Optional[str] = os.getenv("PANDEMIQ_MODEL_PATH")

    # Quantization settings
    USE_QUANTIZATION: bool = os.getenv("USE_QUANTIZATION", "true").lower() == "true"
    _quant_env = os.getenv("QUANTIZATION_BITS") or os.getenv("QUANTIZATION") or "8"
    if _quant_env.endswith("bit"):
        _quant_env = _quant_env.replace("bit", "")
    QUANTIZATION_BITS: int = int(_quant_env)  # 4 or 8

    # Generation settings
    MAX_NEW_TOKENS: int = int(os.getenv("MAX_NEW_TOKENS", "512"))
    TEMPERATURE: float = float(os.getenv("TEMPERATURE", "0.7"))
    TOP_P: float = float(os.getenv("TOP_P", "0.9"))

    # Device settings
    DEVICE: str = os.getenv("DEVICE", "auto")  # auto, cuda, cpu

    # Cache settings
    CACHE_DIR: str = os.getenv("CACHE_DIR", "./models")

    @classmethod
    def get_model_path(cls) -> str:
        """Get the model path or name to load."""
        return cls.MODEL_PATH if cls.MODEL_PATH else cls.MODEL_NAME


config = Config()
