"""Model loading and inference logic."""

import json
import os
import re
import logging
from typing import Optional, Dict
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

from .config import config
from .models import AnalysisResponse
from .prompts import get_prompt

logger = logging.getLogger(__name__)


class PandIQModel:
    """PandIQ model wrapper for inference."""

    def __init__(self):
        """Initialize the model and tokenizer."""
        self._limit_gpu_memory()
        self.device = self._get_device()
        self.model = None
        self.tokenizer = None
        self._load_model()

    def _limit_gpu_memory(self):
        """Limit GPU memory allocation based on CUDA_MEMORY_FRACTION env var (default 50%)."""
        if torch.cuda.is_available():
            fraction = float(os.getenv("CUDA_MEMORY_FRACTION", "0.5"))
            logger.info(f"Limiting GPU memory to {fraction*100:.0f}% of available VRAM")
            torch.cuda.set_per_process_memory_fraction(fraction)
            # Enable memory-efficient settings
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.allow_tf32 = True

    def _get_device(self) -> str:
        """Determine the device to use."""
        if config.DEVICE == "auto":
            if torch.cuda.is_available():
                device = "cuda"
            else:
                device = "cpu"
        else:
            device = config.DEVICE

        logger.info(f"Using device: {device}")
        return device

    def _load_model(self):
        """Load the model and tokenizer with optional quantization."""
        try:
            model_path = config.get_model_path()
            logger.info(f"Loading model from: {model_path}")

            # Configure quantization if enabled and CUDA is available
            quantization_config = None
            if config.USE_QUANTIZATION and torch.cuda.is_available():
                logger.info(f"Enabling {config.QUANTIZATION_BITS}-bit quantization")
                quantization_config = BitsAndBytesConfig(
                    load_in_8bit=(config.QUANTIZATION_BITS == 8),
                    load_in_4bit=(config.QUANTIZATION_BITS == 4),
                    bnb_4bit_compute_dtype=torch.float16 if config.QUANTIZATION_BITS == 4 else None,
                )

            # Load model
            model_kwargs = {
                "cache_dir": config.CACHE_DIR,
                "torch_dtype": torch.float16 if torch.cuda.is_available() else torch.float32,
            }

            if quantization_config:
                model_kwargs["quantization_config"] = quantization_config
                model_kwargs["device_map"] = "auto"
            else:
                model_kwargs["device_map"] = self.device if self.device != "cpu" else None

            self.model = AutoModelForCausalLM.from_pretrained(
                model_path,
                **model_kwargs
            )

            # Move to device if not using device_map
            if not quantization_config and self.device == "cpu":
                self.model = self.model.to(self.device)

            # Load tokenizer (retry with force_download if cache is corrupted)
            try:
                self.tokenizer = AutoTokenizer.from_pretrained(
                    model_path,
                    cache_dir=config.CACHE_DIR,
                    use_fast=False,
                    trust_remote_code=True
                )
            except Exception as e:
                logger.warning(f"Tokenizer load failed, retrying with force_download: {e}")
                self.tokenizer = AutoTokenizer.from_pretrained(
                    model_path,
                    cache_dir=config.CACHE_DIR,
                    use_fast=False,
                    trust_remote_code=True,
                    force_download=True
                )

            # Set pad token if not present
            if self.tokenizer.pad_token is None:
                self.tokenizer.pad_token = self.tokenizer.eos_token

            logger.info("Model and tokenizer loaded successfully")

        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            raise

    def _generate_text(self, prompt: str) -> str:
        """Generate text using the model.

        Args:
            prompt: Input prompt

        Returns:
            Generated text
        """
        try:
            # Tokenize input
            inputs = self.tokenizer(
                prompt,
                return_tensors="pt",
                truncation=True,
                max_length=3584  # Leave room for generation
            )

            # Move to device
            if self.device == "cuda":
                inputs = {k: v.to(self.device) for k, v in inputs.items()}

            # Generate
            with torch.no_grad():
                outputs = self.model.generate(
                    **inputs,
                    max_new_tokens=config.MAX_NEW_TOKENS,
                    temperature=config.TEMPERATURE,
                    top_p=config.TOP_P,
                    do_sample=True,
                    pad_token_id=self.tokenizer.pad_token_id,
                    eos_token_id=self.tokenizer.eos_token_id,
                )

            # Decode output
            generated_text = self.tokenizer.decode(
                outputs[0][inputs['input_ids'].shape[1]:],
                skip_special_tokens=True
            )

            return generated_text.strip()

        except Exception as e:
            logger.error(f"Generation failed: {e}")
            raise

    def _extract_json(self, text: str) -> dict:
        """Extract JSON from model output.

        Args:
            text: Generated text that may contain JSON

        Returns:
            Parsed JSON dictionary
        """
        logger.debug(f"Raw model output for parsing: {text[:500]}...")
        
        # Skip template placeholders (model echoed the prompt)
        if "<integer" in text or "<category>" in text or "<float" in text:
            logger.warning("Model output contains template placeholders, attempting regex extraction")
            return self._extract_fields_via_regex(text)
        
        # Try to find first complete JSON object with priority_score (our expected output)
        # Use non-greedy matching to get the first JSON
        json_patterns = [
            r'```json\s*(\{[^}]*"priority_score"[^}]*\})',  # Code block with priority_score
            r'(\{"priority_score"[^}]*\})',  # Raw JSON starting with priority_score
            r'```json\s*(\{.*?\})\s*```',  # Any code block JSON (non-greedy)
        ]
        
        for pattern in json_patterns:
            json_match = re.search(pattern, text, re.DOTALL)
            if json_match:
                json_str = json_match.group(1)
                try:
                    # Try parsing this match
                    result = json.loads(json_str)
                    if "priority_score" in result:
                        logger.debug(f"Successfully extracted JSON with priority_score={result.get('priority_score')}")
                        return result
                except json.JSONDecodeError:
                    continue  # Try next pattern
        
        # Fallback: Try to find balanced braces JSON
        brace_count = 0
        start_idx = None
        for i, char in enumerate(text):
            if char == '{':
                if brace_count == 0:
                    start_idx = i
                brace_count += 1
            elif char == '}':
                brace_count -= 1
                if brace_count == 0 and start_idx is not None:
                    json_str = text[start_idx:i+1]
                    try:
                        result = json.loads(json_str)
                        if "priority_score" in result:
                            logger.debug(f"Extracted JSON via brace matching: priority_score={result.get('priority_score')}")
                            return result
                    except json.JSONDecodeError:
                        start_idx = None  # Reset and keep looking
                        continue
        
        # Final fallback: Try regex field extraction
        logger.warning("Standard JSON parsing failed, attempting regex field extraction")
        return self._extract_fields_via_regex(text)

    def _extract_fields_via_regex(self, text: str) -> dict:
        """Extract individual fields via regex when JSON parsing fails.
        
        Args:
            text: Raw model output
            
        Returns:
            Dictionary with extracted fields
        """
        result = {}
        
        # Extract priority_score (integer 0-100)
        score_match = re.search(r'"priority_score"\s*:\s*(\d+)', text)
        if score_match:
            result["priority_score"] = min(100, max(0, int(score_match.group(1))))
        else:
            # Look for any standalone number that could be a score
            numbers = re.findall(r'\b(\d{1,3})\b', text)
            for num in numbers:
                n = int(num)
                if 0 <= n <= 100:
                    result["priority_score"] = n
                    break
        
        # Extract classification
        class_match = re.search(r'"classification"\s*:\s*"([^"]+)"', text)
        if class_match:
            result["classification"] = class_match.group(1)
        else:
            # Look for known classification keywords
            known_classes = ["outbreak", "emerging_pathogen", "rumor", "misinformation", "public_health_event", "non_actionable", "critical", "high", "medium", "low"]
            text_lower = text.lower()
            for cls in known_classes:
                if cls in text_lower:
                    result["classification"] = cls
                    break
        
        # Normalize severity labels to proper classification types
        # If model outputs severity (low/medium/high/critical), map to outbreak types
        severity_to_type = {
            "critical": "outbreak",
            "high": "outbreak", 
            "medium": "public_health_event",
            "low": "rumor"
        }
        if result.get("classification") in severity_to_type:
            original = result["classification"]
            result["classification"] = severity_to_type[original]
            logger.info(f"Normalized classification: {original} -> {result['classification']}")
        
        # Extract summary
        summary_match = re.search(r'"summary"\s*:\s*"([^"]+)"', text)
        if summary_match:
            result["summary"] = summary_match.group(1)
            
        # Extract IHR Assessment (Regex fallback)
        # Look for patterns like "question_1_serious_impact": { "answer": true }
        ihr = {}
        q1_match = re.search(r'"question_1[^"]*"\s*:\s*\{\s*"answer"\s*:\s*(true|false)', text, re.IGNORECASE)
        if q1_match: ihr["question_1_serious_impact"] = {"answer": q1_match.group(1).lower() == "true"}
        
        q2_match = re.search(r'"question_2[^"]*"\s*:\s*\{\s*"answer"\s*:\s*(true|false)', text, re.IGNORECASE)
        if q2_match: ihr["question_2_unusual_unexpected"] = {"answer": q2_match.group(1).lower() == "true"}
        
        q3_match = re.search(r'"question_3[^"]*"\s*:\s*\{\s*"answer"\s*:\s*(true|false)', text, re.IGNORECASE)
        if q3_match: ihr["question_3_international_spread"] = {"answer": q3_match.group(1).lower() == "true"}
        
        q4_match = re.search(r'"question_4[^"]*"\s*:\s*\{\s*"answer"\s*:\s*(true|false)', text, re.IGNORECASE)
        if q4_match: ihr["question_4_travel_trade_restrictions"] = {"answer": q4_match.group(1).lower() == "true"}
        
        if ihr:
            result["ihr_assessment"] = ihr
        
        # Extract confidence
        conf_match = re.search(r'"confidence"\s*:\s*([0-9.]+)', text)
        if conf_match:
            result["confidence"] = min(1.0, max(0.0, float(conf_match.group(1))))
        
        # Validate we have minimum required fields

        if "priority_score" not in result:
            result["priority_score"] = 50  # Default medium
            logger.warning("Could not extract priority_score, defaulting to 50")
        
        if "classification" not in result:
            result["classification"] = "pending_review"
            logger.warning("Could not extract classification, defaulting to pending_review")
        
        if "summary" not in result:
            result["summary"] = "[Auto-extracted from partial model output]"
        
        if "confidence" not in result:
            result["confidence"] = 0.3  # Low confidence for regex-extracted
        
        result["suggested_actions"] = ["Manual review recommended - response was partially parsed"]
        
        logger.info(f"Regex extraction result: priority={result.get('priority_score')}, class={result.get('classification')}")
        return result


    def _create_fallback_response(self, text: str, task: str) -> dict:
        """Create a fallback response when JSON parsing fails.

        Args:
            text: Original signal text
            task: Task type

        Returns:
            Fallback response dictionary
        """
        logger.warning("Creating fallback response due to parsing failure")

        # NOTE: confidence is 0.0 to clearly indicate this is a fallback
        # priority_score is 50 (medium) as a safe default pending manual review
        response = {
            "priority_score": 50,
            "classification": "pending_review",
            "summary": f"[PARSING FAILED - Manual review required] {text[:200]}...",
            "suggested_actions": ["Manual review required - AI output could not be parsed", "Verify signal source and data"],
            "confidence": 0.0  # Zero confidence = fallback/failed parsing
        }

        if task == "assessment":
            response["rra_data"] = {
                "hazard_assessment": {
                    "pathogen_type": "unknown",
                    "transmissibility": "unknown",
                    "severity": "unknown",
                    "treatment_availability": "unknown"
                },
                "exposure_assessment": {
                    "geographic_extent": "unknown",
                    "population_at_risk": "unknown",
                    "exposure_routes": ["unknown"],
                    "vulnerable_populations": ["unknown"]
                },
                "context_assessment": {
                    "healthcare_capacity": "unknown",
                    "surveillance_quality": "unknown",
                    "public_health_measures": ["unknown"],
                    "social_factors": "unknown"
                },
                "risk_level": "unknown",
                "key_uncertainties": ["Model output parsing failed", "Manual review required"]
            }

        return response

    def analyze(
        self,
        text: str,
        task: str = "triage",
        context: Optional[Dict] = None
    ) -> AnalysisResponse:
        """Analyze a signal using the model.

        Args:
            text: Signal text to analyze
            task: Task type ('triage' or 'assessment')
            context: Optional context information

        Returns:
            AnalysisResponse object
        """
        try:
            # Build prompt
            prompt = get_prompt(task, text, context)

            # Generate response
            logger.info(f"Analyzing signal with task: {task}")
            generated_text = self._generate_text(prompt)
            logger.debug(f"Generated text: {generated_text}")

            # Parse JSON
            try:
                result = self._extract_json(generated_text)
            except (ValueError, json.JSONDecodeError) as e:
                logger.error(f"Failed to parse model output: {e}")
                result = self._create_fallback_response(text, task)

            # Validate and return
            return AnalysisResponse(**result)

        except Exception as e:
            logger.error(f"Analysis failed: {e}")
            # Return a safe fallback response
            fallback = self._create_fallback_response(text, task)
            return AnalysisResponse(**fallback)
