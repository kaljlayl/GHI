"""
Model Loader for PandemIQ-Llama

Handles loading the base model, tokenizer, and LoRA adapters.
"""

import logging
import os
from pathlib import Path
from typing import Optional, Tuple

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from peft import PeftModel, LoraConfig, get_peft_model

logger = logging.getLogger(__name__)

# Default model configuration
DEFAULT_MODEL_ID = "Paschalidis-NOC-Lab/PandemIQ-Llama"
MODELS_DIR = Path(os.getenv("MODELS_DIR", "./models"))
ADAPTERS_DIR = MODELS_DIR / "adapters"


class ModelLoader:
    """
    Manages loading and switching between PandemIQ-Llama base and fine-tuned models.
    """

    _instance = None
    _model = None
    _tokenizer = None
    _current_adapter: Optional[str] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def get_model_and_tokenizer(
        cls,
        adapter_name: Optional[str] = None,
        load_in_8bit: bool = False,
        load_in_4bit: bool = True,
        device_map: str = "auto"
    ) -> Tuple[AutoModelForCausalLM, AutoTokenizer]:
        """
        Load PandemIQ-Llama model and tokenizer.

        Args:
            adapter_name: Optional LoRA adapter to load
            load_in_8bit: Use 8-bit quantization
            load_in_4bit: Use 4-bit quantization (default, saves VRAM)
            device_map: Device mapping strategy

        Returns:
            Tuple of (model, tokenizer)
        """
        if cls._model is None or cls._current_adapter != adapter_name:
            cls._load_model(adapter_name, load_in_8bit, load_in_4bit, device_map)
        return cls._model, cls._tokenizer

    @classmethod
    def _load_model(
        cls,
        adapter_name: Optional[str],
        load_in_8bit: bool,
        load_in_4bit: bool,
        device_map: str
    ):
        """Internal method to load the model."""
        logger.info(f"Loading PandemIQ-Llama model...")

        # Configure quantization
        quantization_config = None
        if load_in_4bit:
            quantization_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
                bnb_4bit_quant_type="nf4"
            )
        elif load_in_8bit:
            quantization_config = BitsAndBytesConfig(load_in_8bit=True)

        # Load base model
        cls._model = AutoModelForCausalLM.from_pretrained(
            DEFAULT_MODEL_ID,
            quantization_config=quantization_config,
            device_map=device_map,
            torch_dtype=torch.float16,
            trust_remote_code=True
        )

        # Load tokenizer
        cls._tokenizer = AutoTokenizer.from_pretrained(DEFAULT_MODEL_ID)
        cls._tokenizer.pad_token = cls._tokenizer.eos_token

        # Load LoRA adapter if specified
        if adapter_name:
            adapter_path = ADAPTERS_DIR / adapter_name
            if adapter_path.exists():
                logger.info(f"Loading LoRA adapter: {adapter_name}")
                cls._model = PeftModel.from_pretrained(cls._model, str(adapter_path))
                cls._current_adapter = adapter_name
            else:
                logger.warning(f"Adapter not found: {adapter_path}")
        else:
            cls._current_adapter = None

        logger.info("Model loaded successfully")

    @classmethod
    def create_lora_model(
        cls,
        r: int = 16,
        lora_alpha: int = 32,
        lora_dropout: float = 0.05,
        target_modules: Optional[list] = None
    ) -> AutoModelForCausalLM:
        """
        Create a new LoRA-wrapped model for training.

        Args:
            r: LoRA rank
            lora_alpha: LoRA alpha scaling
            lora_dropout: Dropout probability
            target_modules: Modules to apply LoRA to

        Returns:
            PEFT-wrapped model ready for training
        """
        if target_modules is None:
            target_modules = ["q_proj", "k_proj", "v_proj", "o_proj"]

        model, _ = cls.get_model_and_tokenizer()

        lora_config = LoraConfig(
            r=r,
            lora_alpha=lora_alpha,
            target_modules=target_modules,
            lora_dropout=lora_dropout,
            bias="none",
            task_type="CAUSAL_LM"
        )

        peft_model = get_peft_model(model, lora_config)
        peft_model.print_trainable_parameters()

        return peft_model

    @classmethod
    def save_adapter(cls, model: PeftModel, adapter_name: str):
        """Save a trained LoRA adapter."""
        adapter_path = ADAPTERS_DIR / adapter_name
        adapter_path.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(str(adapter_path))
        logger.info(f"Adapter saved to: {adapter_path}")

    @classmethod
    def list_adapters(cls) -> list:
        """List all available LoRA adapters."""
        if not ADAPTERS_DIR.exists():
            return []
        return [d.name for d in ADAPTERS_DIR.iterdir() if d.is_dir()]

    @classmethod
    def generate(
        cls,
        prompt: str,
        max_new_tokens: int = 512,
        temperature: float = 0.7,
        top_p: float = 0.9,
        adapter_name: Optional[str] = None
    ) -> str:
        """
        Generate text using the model.

        Args:
            prompt: Input prompt
            max_new_tokens: Maximum tokens to generate
            temperature: Sampling temperature
            top_p: Top-p sampling
            adapter_name: Optional adapter to use

        Returns:
            Generated text
        """
        model, tokenizer = cls.get_model_and_tokenizer(adapter_name)

        inputs = tokenizer(prompt, return_tensors="pt").to(model.device)

        with torch.no_grad():
            outputs = model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                temperature=temperature,
                top_p=top_p,
                do_sample=True,
                pad_token_id=tokenizer.eos_token_id
            )

        response = tokenizer.decode(outputs[0], skip_special_tokens=True)
        return response[len(prompt):].strip()

    @classmethod
    def unload(cls):
        """Unload model from memory."""
        if cls._model is not None:
            del cls._model
            cls._model = None
        if cls._tokenizer is not None:
            del cls._tokenizer
            cls._tokenizer = None
        cls._current_adapter = None
        torch.cuda.empty_cache()
        logger.info("Model unloaded from memory")
