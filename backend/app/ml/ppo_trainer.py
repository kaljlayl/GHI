"""
PPO Trainer Wrapper for RLHF

Implements Proximal Policy Optimization for fine-tuning
PandemIQ-Llama using reward signals from the reward model.
"""

import logging
from pathlib import Path
from typing import List, Optional, Dict, Any
from datetime import datetime

import torch
from trl import PPOTrainer, PPOConfig
from transformers import AutoTokenizer
from peft import PeftModel

from app.ml.model_loader import ModelLoader
from app.ml.reward_model import RewardModel

logger = logging.getLogger(__name__)


class PPOTrainerWrapper:
    """
    Wrapper around TRL's PPOTrainer for fine-tuning PandemIQ-Llama.
    """

    def __init__(
        self,
        reward_model: RewardModel,
        learning_rate: float = 1e-5,
        batch_size: int = 4,
        mini_batch_size: int = 1,
        gradient_accumulation_steps: int = 4,
        ppo_epochs: int = 4,
        max_grad_norm: float = 1.0,
        kl_penalty: str = "kl",
        init_kl_coef: float = 0.2,
        target_kl: float = 6.0,
    ):
        """
        Initialize the PPO trainer.

        Args:
            reward_model: Trained reward model for scoring responses
            learning_rate: Learning rate for PPO
            batch_size: Batch size for training
            mini_batch_size: Mini-batch size for PPO updates
            gradient_accumulation_steps: Steps to accumulate gradients
            ppo_epochs: Number of PPO epochs per batch
            max_grad_norm: Max gradient norm for clipping
            kl_penalty: KL penalty type ('kl' or 'abs')
            init_kl_coef: Initial KL coefficient
            target_kl: Target KL divergence
        """
        self.reward_model = reward_model
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        # PPO Configuration
        self.ppo_config = PPOConfig(
            learning_rate=learning_rate,
            batch_size=batch_size,
            mini_batch_size=mini_batch_size,
            gradient_accumulation_steps=gradient_accumulation_steps,
            ppo_epochs=ppo_epochs,
            max_grad_norm=max_grad_norm,
            kl_penalty=kl_penalty,
            init_kl_coef=init_kl_coef,
            target_kl=target_kl,
            log_with=None,  # Disable wandb/tensorboard for now
        )

        self.model = None
        self.ref_model = None
        self.tokenizer = None
        self.ppo_trainer = None
        self.training_stats: List[Dict[str, Any]] = []

    def setup(self):
        """Set up the PPO trainer with LoRA model."""
        logger.info("Setting up PPO trainer...")

        # Get base model and tokenizer
        _, self.tokenizer = ModelLoader.get_model_and_tokenizer()

        # Create LoRA model for training
        self.model = ModelLoader.create_lora_model()

        # Reference model (frozen) for KL divergence
        self.ref_model, _ = ModelLoader.get_model_and_tokenizer()

        # Initialize PPO trainer
        self.ppo_trainer = PPOTrainer(
            config=self.ppo_config,
            model=self.model,
            ref_model=self.ref_model,
            tokenizer=self.tokenizer,
        )

        logger.info("PPO trainer setup complete")

    def train_step(
        self,
        prompts: List[str],
        max_new_tokens: int = 256,
        temperature: float = 0.7
    ) -> Dict[str, float]:
        """
        Perform one PPO training step.

        Args:
            prompts: List of prompts to generate responses for
            max_new_tokens: Max tokens to generate
            temperature: Sampling temperature

        Returns:
            Training statistics
        """
        if self.ppo_trainer is None:
            self.setup()

        # Tokenize prompts
        query_tensors = [
            self.tokenizer(p, return_tensors="pt").input_ids.squeeze().to(self.device)
            for p in prompts
        ]

        # Generate responses
        response_tensors = []
        for query in query_tensors:
            response = self.ppo_trainer.generate(
                query,
                max_new_tokens=max_new_tokens,
                temperature=temperature,
                do_sample=True,
                pad_token_id=self.tokenizer.eos_token_id
            )
            response_tensors.append(response.squeeze())

        # Decode responses
        responses = [
            self.tokenizer.decode(r, skip_special_tokens=True)
            for r in response_tensors
        ]

        # Get rewards from reward model
        rewards = []
        for prompt, response in zip(prompts, responses):
            reward = self.reward_model.get_reward(prompt, response)
            rewards.append(torch.tensor(reward, device=self.device))

        # PPO update
        stats = self.ppo_trainer.step(query_tensors, response_tensors, rewards)

        # Log statistics
        step_stats = {
            "mean_reward": sum(r.item() for r in rewards) / len(rewards),
            "ppo_loss": stats.get("ppo/loss/total", 0),
            "kl_divergence": stats.get("ppo/mean_kl", 0),
            "timestamp": datetime.now().isoformat()
        }
        self.training_stats.append(step_stats)

        logger.info(
            f"PPO Step - Reward: {step_stats['mean_reward']:.4f}, "
            f"KL: {step_stats['kl_divergence']:.4f}"
        )

        return step_stats

    def train(
        self,
        prompts: List[str],
        epochs: int = 1,
        steps_per_epoch: int = 100,
        batch_size: int = 4,
        save_steps: int = 50,
        output_dir: str = "./ppo_checkpoints"
    ) -> Dict[str, Any]:
        """
        Full training loop.

        Args:
            prompts: Training prompts
            epochs: Number of training epochs
            steps_per_epoch: Steps per epoch
            batch_size: Prompts per step
            save_steps: Save checkpoint every N steps
            output_dir: Output directory for checkpoints

        Returns:
            Training summary
        """
        logger.info(f"Starting PPO training: {epochs} epochs, {steps_per_epoch} steps each")

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        total_steps = 0
        for epoch in range(epochs):
            logger.info(f"=== Epoch {epoch + 1}/{epochs} ===")

            for step in range(steps_per_epoch):
                # Sample batch of prompts
                batch_prompts = prompts[
                    (step * batch_size) % len(prompts):
                    ((step + 1) * batch_size) % len(prompts) or len(prompts)
                ]

                if not batch_prompts:
                    batch_prompts = prompts[:batch_size]

                # Training step
                self.train_step(batch_prompts)
                total_steps += 1

                # Save checkpoint
                if total_steps % save_steps == 0:
                    checkpoint_name = f"checkpoint-{total_steps}"
                    self.save_adapter(output_path / checkpoint_name)

        # Save final model
        final_name = f"final-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        self.save_adapter(output_path / final_name)

        return {
            "total_steps": total_steps,
            "final_adapter": final_name,
            "stats": self.training_stats
        }

    def save_adapter(self, path: Path):
        """Save the trained LoRA adapter."""
        path.mkdir(parents=True, exist_ok=True)
        self.model.save_pretrained(str(path))
        logger.info(f"Adapter saved to {path}")

    def get_training_stats(self) -> List[Dict[str, Any]]:
        """Get training statistics."""
        return self.training_stats

    def cleanup(self):
        """Clean up resources."""
        ModelLoader.unload()
        self.model = None
        self.ref_model = None
        self.ppo_trainer = None
        torch.cuda.empty_cache()
