"""
Reward Model for RLHF

Learns to predict human preferences between AI responses.
Used to generate reward signals for PPO training.
"""

import logging
from pathlib import Path
from typing import List, Optional, Tuple

import torch
import torch.nn as nn
from transformers import AutoModel, AutoTokenizer, Trainer, TrainingArguments
from torch.utils.data import Dataset

logger = logging.getLogger(__name__)


class PreferenceDataset(Dataset):
    """Dataset for preference pairs."""

    def __init__(
        self,
        prompts: List[str],
        responses_a: List[str],
        responses_b: List[str],
        preferences: List[str],  # 'A', 'B', or 'E'
        tokenizer: AutoTokenizer,
        max_length: int = 512
    ):
        self.prompts = prompts
        self.responses_a = responses_a
        self.responses_b = responses_b
        self.preferences = preferences
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self):
        return len(self.prompts)

    def __getitem__(self, idx):
        prompt = self.prompts[idx]
        response_a = self.responses_a[idx]
        response_b = self.responses_b[idx]
        preference = self.preferences[idx]

        # Create input texts
        text_a = f"{prompt}\n\nResponse: {response_a}"
        text_b = f"{prompt}\n\nResponse: {response_b}"

        # Tokenize
        encoding_a = self.tokenizer(
            text_a,
            max_length=self.max_length,
            padding="max_length",
            truncation=True,
            return_tensors="pt"
        )
        encoding_b = self.tokenizer(
            text_b,
            max_length=self.max_length,
            padding="max_length",
            truncation=True,
            return_tensors="pt"
        )

        # Label: 1 if A preferred, 0 if B preferred, 0.5 if equal
        if preference == 'A':
            label = 1.0
        elif preference == 'B':
            label = 0.0
        else:  # 'E' for equal
            label = 0.5

        return {
            "input_ids_a": encoding_a["input_ids"].squeeze(),
            "attention_mask_a": encoding_a["attention_mask"].squeeze(),
            "input_ids_b": encoding_b["input_ids"].squeeze(),
            "attention_mask_b": encoding_b["attention_mask"].squeeze(),
            "label": torch.tensor(label, dtype=torch.float)
        }


class RewardModelNetwork(nn.Module):
    """Neural network for reward prediction."""

    def __init__(self, base_model_name: str = "distilbert-base-uncased"):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(base_model_name)
        self.reward_head = nn.Sequential(
            nn.Linear(self.encoder.config.hidden_size, 256),
            nn.ReLU(),
            nn.Dropout(0.1),
            nn.Linear(256, 1)
        )

    def forward(self, input_ids, attention_mask):
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        # Use [CLS] token representation
        cls_output = outputs.last_hidden_state[:, 0, :]
        reward = self.reward_head(cls_output)
        return reward.squeeze(-1)


class RewardModel:
    """
    Reward model that learns to predict human preferences.
    """

    def __init__(
        self,
        model_name: str = "distilbert-base-uncased",
        device: Optional[str] = None
    ):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model_name = model_name
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = RewardModelNetwork(model_name).to(self.device)
        self.is_trained = False

    def train(
        self,
        prompts: List[str],
        responses_a: List[str],
        responses_b: List[str],
        preferences: List[str],
        output_dir: str = "./reward_model",
        epochs: int = 3,
        batch_size: int = 8,
        learning_rate: float = 2e-5,
        validation_split: float = 0.1
    ) -> dict:
        """
        Train the reward model on preference data.

        Args:
            prompts: List of prompts/contexts
            responses_a: List of first responses
            responses_b: List of second responses
            preferences: List of preferences ('A', 'B', or 'E')
            output_dir: Directory to save model
            epochs: Number of training epochs
            batch_size: Training batch size
            learning_rate: Learning rate
            validation_split: Fraction for validation

        Returns:
            Training metrics
        """
        logger.info(f"Training reward model on {len(prompts)} preference pairs...")

        # Create dataset
        dataset = PreferenceDataset(
            prompts, responses_a, responses_b, preferences,
            self.tokenizer
        )

        # Split into train/val
        val_size = int(len(dataset) * validation_split)
        train_size = len(dataset) - val_size
        train_dataset, val_dataset = torch.utils.data.random_split(
            dataset, [train_size, val_size]
        )

        # Training loop
        optimizer = torch.optim.AdamW(self.model.parameters(), lr=learning_rate)
        train_loader = torch.utils.data.DataLoader(
            train_dataset, batch_size=batch_size, shuffle=True
        )

        self.model.train()
        total_loss = 0
        for epoch in range(epochs):
            epoch_loss = 0
            for batch in train_loader:
                optimizer.zero_grad()

                # Get rewards for both responses
                reward_a = self.model(
                    batch["input_ids_a"].to(self.device),
                    batch["attention_mask_a"].to(self.device)
                )
                reward_b = self.model(
                    batch["input_ids_b"].to(self.device),
                    batch["attention_mask_b"].to(self.device)
                )

                # Bradley-Terry loss
                labels = batch["label"].to(self.device)
                probs = torch.sigmoid(reward_a - reward_b)
                loss = nn.BCELoss()(probs, labels)

                loss.backward()
                optimizer.step()
                epoch_loss += loss.item()

            avg_loss = epoch_loss / len(train_loader)
            logger.info(f"Epoch {epoch + 1}/{epochs}, Loss: {avg_loss:.4f}")
            total_loss = avg_loss

        # Save model
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        torch.save(self.model.state_dict(), output_path / "reward_model.pt")
        self.tokenizer.save_pretrained(output_path)

        self.is_trained = True
        logger.info(f"Reward model saved to {output_dir}")

        return {"final_loss": total_loss, "samples": len(prompts)}

    def load(self, model_dir: str):
        """Load a trained reward model."""
        model_path = Path(model_dir) / "reward_model.pt"
        self.model.load_state_dict(torch.load(model_path, map_location=self.device))
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)
        self.is_trained = True
        logger.info(f"Reward model loaded from {model_dir}")

    def get_reward(self, prompt: str, response: str) -> float:
        """
        Get reward score for a response.

        Args:
            prompt: The input prompt
            response: The model response

        Returns:
            Reward score (higher = better)
        """
        if not self.is_trained:
            logger.warning("Reward model not trained, returning 0")
            return 0.0

        text = f"{prompt}\n\nResponse: {response}"
        encoding = self.tokenizer(
            text,
            max_length=512,
            padding="max_length",
            truncation=True,
            return_tensors="pt"
        )

        self.model.eval()
        with torch.no_grad():
            reward = self.model(
                encoding["input_ids"].to(self.device),
                encoding["attention_mask"].to(self.device)
            )

        return reward.item()

    def compare(self, prompt: str, response_a: str, response_b: str) -> Tuple[str, float]:
        """
        Compare two responses and predict which is preferred.

        Args:
            prompt: The input prompt
            response_a: First response
            response_b: Second response

        Returns:
            Tuple of (preferred response 'A' or 'B', confidence)
        """
        reward_a = self.get_reward(prompt, response_a)
        reward_b = self.get_reward(prompt, response_b)

        diff = reward_a - reward_b
        confidence = abs(torch.sigmoid(torch.tensor(diff)).item() - 0.5) * 2

        preferred = 'A' if reward_a > reward_b else 'B'
        return preferred, confidence
