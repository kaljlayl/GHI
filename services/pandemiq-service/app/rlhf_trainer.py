"""RLHF Training Module for PandemIQ Service.

Provides reward model training and PPO fine-tuning capabilities
using human preference data from the GHI backend.
"""

import json
import logging
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
from uuid import uuid4

import torch
from pydantic import BaseModel
from peft import LoraConfig, get_peft_model, PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer
from trl import PPOTrainer, PPOConfig

logger = logging.getLogger(__name__)

# Directories
ADAPTERS_DIR = Path(os.getenv("ADAPTERS_DIR", "/app/models/adapters"))
REWARD_MODELS_DIR = Path(os.getenv("REWARD_MODELS_DIR", "/app/models/reward"))
TRAINING_DATA_DIR = Path(os.getenv("TRAINING_DATA_DIR", "/app/data/training"))


class TrainingStatus(BaseModel):
    """Training job status."""
    job_id: str
    job_type: str  # "reward_model" or "ppo"
    status: str  # "pending", "running", "completed", "failed"
    progress: float = 0.0
    current_step: int = 0
    total_steps: int = 0
    metrics: Dict[str, Any] = {}
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    output_path: Optional[str] = None


class PreferencePair(BaseModel):
    """A preference pair for training."""
    prompt: str
    response_a: str
    response_b: str
    preferred: str  # "A", "B", or "E"


class RLHFTrainer:
    """Manages RLHF training for PandemIQ model."""

    def __init__(self, base_model, tokenizer):
        self.base_model = base_model
        self.tokenizer = tokenizer
        self.device = next(base_model.parameters()).device
        
        # Training state
        self._current_job: Optional[TrainingStatus] = None
        self._training_thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        
        # Ensure directories exist
        ADAPTERS_DIR.mkdir(parents=True, exist_ok=True)
        REWARD_MODELS_DIR.mkdir(parents=True, exist_ok=True)
        TRAINING_DATA_DIR.mkdir(parents=True, exist_ok=True)

    def get_status(self) -> Optional[TrainingStatus]:
        """Get current training status."""
        return self._current_job

    def is_training(self) -> bool:
        """Check if training is in progress."""
        return self._current_job is not None and self._current_job.status == "running"

    def start_reward_model_training(
        self,
        preferences: List[PreferencePair],
        epochs: int = 3,
        batch_size: int = 4,
        learning_rate: float = 2e-5
    ) -> TrainingStatus:
        """Start reward model training in background."""
        if self.is_training():
            raise RuntimeError("Training already in progress")

        job_id = str(uuid4())
        self._current_job = TrainingStatus(
            job_id=job_id,
            job_type="reward_model",
            status="pending",
            total_steps=epochs * (len(preferences) // batch_size),
            started_at=datetime.utcnow().isoformat()
        )

        # Start training in background
        self._training_thread = threading.Thread(
            target=self._train_reward_model,
            args=(preferences, epochs, batch_size, learning_rate),
            daemon=True
        )
        self._training_thread.start()

        return self._current_job

    def start_ppo_training(
        self,
        prompts: List[str],
        reward_model_path: Optional[str] = None,
        epochs: int = 1,
        batch_size: int = 4,
        learning_rate: float = 1e-5
    ) -> TrainingStatus:
        """Start PPO training in background."""
        if self.is_training():
            raise RuntimeError("Training already in progress")

        job_id = str(uuid4())
        steps_per_epoch = len(prompts) // batch_size
        self._current_job = TrainingStatus(
            job_id=job_id,
            job_type="ppo",
            status="pending",
            total_steps=epochs * steps_per_epoch,
            started_at=datetime.utcnow().isoformat()
        )

        # Start training in background
        self._training_thread = threading.Thread(
            target=self._train_ppo,
            args=(prompts, reward_model_path, epochs, batch_size, learning_rate),
            daemon=True
        )
        self._training_thread.start()

        return self._current_job

    def cancel_training(self) -> bool:
        """Cancel current training."""
        if not self.is_training():
            return False
        
        self._stop_flag.set()
        if self._training_thread:
            self._training_thread.join(timeout=10)
        
        if self._current_job:
            self._current_job.status = "cancelled"
        
        return True

    def _train_reward_model(
        self,
        preferences: List[PreferencePair],
        epochs: int,
        batch_size: int,
        learning_rate: float
    ):
        """Train the reward model (runs in background thread)."""
        try:
            self._current_job.status = "running"
            logger.info(f"Starting reward model training with {len(preferences)} pairs")

            # Simple reward model using encoder
            from transformers import AutoModelForSequenceClassification
            
            reward_model = AutoModelForSequenceClassification.from_pretrained(
                "distilbert-base-uncased",
                num_labels=1
            ).to(self.device)

            optimizer = torch.optim.AdamW(reward_model.parameters(), lr=learning_rate)
            reward_tokenizer = AutoTokenizer.from_pretrained("distilbert-base-uncased")

            step = 0
            for epoch in range(epochs):
                if self._stop_flag.is_set():
                    break

                epoch_loss = 0
                for i in range(0, len(preferences), batch_size):
                    if self._stop_flag.is_set():
                        break

                    batch = preferences[i:i+batch_size]
                    
                    # Prepare batch
                    texts_a = [f"{p.prompt}\n{p.response_a}" for p in batch]
                    texts_b = [f"{p.prompt}\n{p.response_b}" for p in batch]
                    labels = torch.tensor([
                        1.0 if p.preferred == "A" else (0.0 if p.preferred == "B" else 0.5)
                        for p in batch
                    ], device=self.device)

                    # Tokenize
                    enc_a = reward_tokenizer(texts_a, padding=True, truncation=True, 
                                             max_length=512, return_tensors="pt").to(self.device)
                    enc_b = reward_tokenizer(texts_b, padding=True, truncation=True,
                                             max_length=512, return_tensors="pt").to(self.device)

                    # Forward pass
                    score_a = reward_model(**enc_a).logits.squeeze()
                    score_b = reward_model(**enc_b).logits.squeeze()

                    # Bradley-Terry loss
                    probs = torch.sigmoid(score_a - score_b)
                    loss = torch.nn.functional.binary_cross_entropy(probs, labels)

                    # Backward
                    optimizer.zero_grad()
                    loss.backward()
                    optimizer.step()

                    epoch_loss += loss.item()
                    step += 1

                    # Update progress
                    self._current_job.current_step = step
                    self._current_job.progress = step / self._current_job.total_steps
                    self._current_job.metrics["loss"] = loss.item()

                logger.info(f"Epoch {epoch+1}/{epochs}, Loss: {epoch_loss:.4f}")

            # Save model
            version = datetime.now().strftime("reward-%Y%m%d-%H%M%S")
            output_path = REWARD_MODELS_DIR / version
            output_path.mkdir(parents=True, exist_ok=True)
            reward_model.save_pretrained(str(output_path))
            reward_tokenizer.save_pretrained(str(output_path))

            self._current_job.status = "completed"
            self._current_job.completed_at = datetime.utcnow().isoformat()
            self._current_job.output_path = str(output_path)
            self._current_job.progress = 1.0

            logger.info(f"Reward model saved to {output_path}")

        except Exception as e:
            logger.error(f"Reward model training failed: {e}")
            self._current_job.status = "failed"
            self._current_job.error = str(e)

    def _train_ppo(
        self,
        prompts: List[str],
        reward_model_path: Optional[str],
        epochs: int,
        batch_size: int,
        learning_rate: float
    ):
        """Train with PPO (runs in background thread)."""
        try:
            self._current_job.status = "running"
            logger.info(f"Starting PPO training with {len(prompts)} prompts")

            # Load reward model
            if reward_model_path:
                from transformers import AutoModelForSequenceClassification
                reward_model = AutoModelForSequenceClassification.from_pretrained(
                    reward_model_path
                ).to(self.device)
                reward_tokenizer = AutoTokenizer.from_pretrained(reward_model_path)
            else:
                # Use latest reward model
                reward_models = sorted(REWARD_MODELS_DIR.iterdir())
                if not reward_models:
                    raise RuntimeError("No reward model available")
                reward_path = reward_models[-1]
                from transformers import AutoModelForSequenceClassification
                reward_model = AutoModelForSequenceClassification.from_pretrained(
                    str(reward_path)
                ).to(self.device)
                reward_tokenizer = AutoTokenizer.from_pretrained(str(reward_path))

            # Create LoRA model
            lora_config = LoraConfig(
                r=16,
                lora_alpha=32,
                target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
                lora_dropout=0.05,
                bias="none",
                task_type="CAUSAL_LM"
            )
            peft_model = get_peft_model(self.base_model, lora_config)
            peft_model.print_trainable_parameters()

            # PPO config
            ppo_config = PPOConfig(
                learning_rate=learning_rate,
                batch_size=batch_size,
                mini_batch_size=1,
                gradient_accumulation_steps=4,
                ppo_epochs=4,
                log_with=None
            )

            # Initialize PPO trainer
            ppo_trainer = PPOTrainer(
                config=ppo_config,
                model=peft_model,
                ref_model=self.base_model,
                tokenizer=self.tokenizer
            )

            step = 0
            for epoch in range(epochs):
                if self._stop_flag.is_set():
                    break

                for i in range(0, len(prompts), batch_size):
                    if self._stop_flag.is_set():
                        break

                    batch_prompts = prompts[i:i+batch_size]

                    # Tokenize
                    query_tensors = [
                        self.tokenizer(p, return_tensors="pt").input_ids.squeeze().to(self.device)
                        for p in batch_prompts
                    ]

                    # Generate
                    response_tensors = []
                    for q in query_tensors:
                        r = ppo_trainer.generate(q, max_new_tokens=256)
                        response_tensors.append(r.squeeze())

                    # Get rewards
                    responses = [self.tokenizer.decode(r, skip_special_tokens=True) 
                                 for r in response_tensors]
                    
                    reward_texts = [f"{p}\n{r}" for p, r in zip(batch_prompts, responses)]
                    reward_enc = reward_tokenizer(
                        reward_texts, padding=True, truncation=True,
                        max_length=512, return_tensors="pt"
                    ).to(self.device)
                    
                    with torch.no_grad():
                        rewards = reward_model(**reward_enc).logits.squeeze()
                    
                    rewards = [r for r in rewards]

                    # PPO step
                    stats = ppo_trainer.step(query_tensors, response_tensors, rewards)

                    step += 1
                    self._current_job.current_step = step
                    self._current_job.progress = step / self._current_job.total_steps
                    self._current_job.metrics.update({
                        "mean_reward": sum(r.item() for r in rewards) / len(rewards),
                        "ppo_loss": stats.get("ppo/loss/total", 0)
                    })

                logger.info(f"PPO Epoch {epoch+1}/{epochs} complete")

            # Save adapter
            version = datetime.now().strftime("ppo-%Y%m%d-%H%M%S")
            output_path = ADAPTERS_DIR / version
            peft_model.save_pretrained(str(output_path))

            self._current_job.status = "completed"
            self._current_job.completed_at = datetime.utcnow().isoformat()
            self._current_job.output_path = str(output_path)
            self._current_job.progress = 1.0

            logger.info(f"LoRA adapter saved to {output_path}")

        except Exception as e:
            logger.error(f"PPO training failed: {e}")
            self._current_job.status = "failed"
            self._current_job.error = str(e)

    def list_adapters(self) -> List[str]:
        """List available LoRA adapters."""
        if not ADAPTERS_DIR.exists():
            return []
        return sorted([d.name for d in ADAPTERS_DIR.iterdir() if d.is_dir()])

    def list_reward_models(self) -> List[str]:
        """List available reward models."""
        if not REWARD_MODELS_DIR.exists():
            return []
        return sorted([d.name for d in REWARD_MODELS_DIR.iterdir() if d.is_dir()])

    def load_adapter(self, adapter_name: str) -> bool:
        """Load a LoRA adapter onto the base model."""
        adapter_path = ADAPTERS_DIR / adapter_name
        if not adapter_path.exists():
            logger.error(f"Adapter not found: {adapter_path}")
            return False

        try:
            self.base_model = PeftModel.from_pretrained(
                self.base_model, str(adapter_path)
            )
            logger.info(f"Loaded adapter: {adapter_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to load adapter: {e}")
            return False

    def generate_comparison(
        self,
        prompt: str,
        adapter_name: Optional[str] = None,
        temperature_a: float = 0.7,
        temperature_b: float = 0.9
    ) -> Dict[str, str]:
        """Generate two responses for A/B comparison."""
        model = self.base_model
        
        # Load adapter if specified
        if adapter_name:
            adapter_path = ADAPTERS_DIR / adapter_name
            if adapter_path.exists():
                model = PeftModel.from_pretrained(self.base_model, str(adapter_path))

        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)

        # Generate response A
        with torch.no_grad():
            output_a = model.generate(
                **inputs,
                max_new_tokens=512,
                temperature=temperature_a,
                do_sample=True,
                pad_token_id=self.tokenizer.eos_token_id
            )
        response_a = self.tokenizer.decode(output_a[0], skip_special_tokens=True)
        response_a = response_a[len(prompt):].strip()

        # Generate response B with different temperature
        with torch.no_grad():
            output_b = model.generate(
                **inputs,
                max_new_tokens=512,
                temperature=temperature_b,
                do_sample=True,
                pad_token_id=self.tokenizer.eos_token_id
            )
        response_b = self.tokenizer.decode(output_b[0], skip_special_tokens=True)
        response_b = response_b[len(prompt):].strip()

        return {
            "prompt": prompt,
            "response_a": response_a,
            "response_b": response_b
        }
