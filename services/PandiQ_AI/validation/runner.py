"""Validation runner for executing AI inference on test datasets.

Orchestrates the validation process:
1. Load model
2. Run inference on validation samples
3. Collect predictions
4. Compute metrics
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import List, Optional, Dict, Any, Callable
from pathlib import Path

from .dataset_loader import DatasetLoader, ValidationSample
from .metrics import MetricsCalculator, ValidationMetrics

logger = logging.getLogger(__name__)


@dataclass
class ValidationRun:
    """Results from a validation run."""
    
    run_id: str
    timestamp: str
    samples: List[ValidationSample]
    metrics: ValidationMetrics
    
    # Run metadata
    model_version: Optional[str] = None
    duration_seconds: float = 0.0
    samples_per_second: float = 0.0
    
    # Errors encountered during inference
    inference_errors: List[Dict[str, Any]] = None
    
    def __post_init__(self):
        if self.inference_errors is None:
            self.inference_errors = []
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "run_id": self.run_id,
            "timestamp": self.timestamp,
            "model_version": self.model_version,
            "duration_seconds": round(self.duration_seconds, 2),
            "samples_per_second": round(self.samples_per_second, 2),
            "total_samples": len(self.samples),
            "inference_errors": len(self.inference_errors),
            "metrics": self.metrics.to_dict(),
        }


class ValidationRunner:
    """Run validation on AI model with test datasets."""
    
    def __init__(
        self,
        model: Optional[Any] = None,
        inference_endpoint: Optional[str] = None,
    ):
        """Initialize the validation runner.
        
        Args:
            model: Direct model instance (PandemIQModel) for local inference
            inference_endpoint: HTTP endpoint for remote inference (e.g., http://localhost:8001/analyze)
        """
        self.model = model
        self.inference_endpoint = inference_endpoint
        self.metrics_calculator = MetricsCalculator()
        
        if not model and not inference_endpoint:
            logger.warning("No model or endpoint provided - will attempt remote inference")
            self.inference_endpoint = "http://localhost:8001/analyze"
    
    def _generate_run_id(self) -> str:
        """Generate a unique run ID."""
        import uuid
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        short_uuid = str(uuid.uuid4())[:8]
        return f"val_{timestamp}_{short_uuid}"
    
    def _get_timestamp(self) -> str:
        """Get current timestamp in ISO format."""
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()
    
    async def _infer_sample_local(
        self, 
        sample: ValidationSample,
        task: str = "triage"
    ) -> ValidationSample:
        """Run inference on a single sample using local model."""
        try:
            result = self.model.analyze(
                text=sample.text,
                task=task,
                context=sample.metadata
            )
            
            # Update sample with predictions
            sample.pred_classification = result.classification
            sample.pred_priority_score = result.priority_score
            sample.pred_summary = result.summary
            sample.pred_confidence = result.confidence
            sample.pred_suggested_actions = result.suggested_actions
            
        except Exception as e:
            logger.error(f"Inference error for sample {sample.id}: {e}")
            sample.metadata["inference_error"] = str(e)
        
        return sample
    
    async def _infer_sample_remote(
        self, 
        sample: ValidationSample,
        task: str = "triage",
        session: Any = None
    ) -> ValidationSample:
        """Run inference on a single sample using remote endpoint."""
        try:
            import aiohttp
            
            payload = {
                "text": sample.text,
                "task": task,
                "context": sample.metadata
            }
            
            async with session.post(self.inference_endpoint, json=payload) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    
                    sample.pred_classification = result.get("classification")
                    sample.pred_priority_score = result.get("priority_score")
                    sample.pred_summary = result.get("summary")
                    sample.pred_confidence = result.get("confidence")
                    sample.pred_suggested_actions = result.get("suggested_actions")
                else:
                    error_text = await resp.text()
                    logger.error(f"Inference API error for {sample.id}: {resp.status} - {error_text}")
                    sample.metadata["inference_error"] = f"HTTP {resp.status}: {error_text}"
                    
        except Exception as e:
            logger.error(f"Inference error for sample {sample.id}: {e}")
            sample.metadata["inference_error"] = str(e)
        
        return sample
    
    async def run_validation(
        self,
        samples: List[ValidationSample],
        task: str = "triage",
        batch_size: int = 10,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        skip_inference: bool = False,
    ) -> ValidationRun:
        """Run validation on a list of samples.
        
        Args:
            samples: List of validation samples
            task: Inference task type ('triage' or 'assessment')
            batch_size: Number of concurrent inference requests
            progress_callback: Optional callback(completed, total) for progress
            skip_inference: If True, skip inference and only compute metrics
                           (useful when samples already have predictions)
        
        Returns:
            ValidationRun with samples and computed metrics
        """
        run_id = self._generate_run_id()
        timestamp = self._get_timestamp()
        
        logger.info(f"Starting validation run {run_id} with {len(samples)} samples")
        start_time = time.time()
        
        inference_errors = []
        
        if not skip_inference:
            # Run inference on samples
            if self.model:
                # Local inference
                for i, sample in enumerate(samples):
                    await self._infer_sample_local(sample, task)
                    
                    if sample.metadata.get("inference_error"):
                        inference_errors.append({
                            "sample_id": sample.id,
                            "error": sample.metadata["inference_error"]
                        })
                    
                    if progress_callback:
                        progress_callback(i + 1, len(samples))
            else:
                # Remote inference with batching
                import aiohttp
                
                connector = aiohttp.TCPConnector(limit=batch_size)
                timeout = aiohttp.ClientTimeout(total=60)
                
                async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
                    for i in range(0, len(samples), batch_size):
                        batch = samples[i:i + batch_size]
                        
                        tasks = [
                            self._infer_sample_remote(sample, task, session)
                            for sample in batch
                        ]
                        
                        await asyncio.gather(*tasks)
                        
                        # Collect errors
                        for sample in batch:
                            if sample.metadata.get("inference_error"):
                                inference_errors.append({
                                    "sample_id": sample.id,
                                    "error": sample.metadata["inference_error"]
                                })
                        
                        if progress_callback:
                            progress_callback(min(i + batch_size, len(samples)), len(samples))
        
        # Compute metrics
        logger.info("Computing validation metrics...")
        metrics = self.metrics_calculator.compute_all(samples)
        
        # Calculate timing
        duration = time.time() - start_time
        samples_per_second = len(samples) / duration if duration > 0 else 0
        
        # Get model version if available
        model_version = None
        if self.model and hasattr(self.model, 'model') and hasattr(self.model.model, 'name_or_path'):
            model_version = self.model.model.name_or_path
        
        run = ValidationRun(
            run_id=run_id,
            timestamp=timestamp,
            samples=samples,
            metrics=metrics,
            model_version=model_version,
            duration_seconds=duration,
            samples_per_second=samples_per_second,
            inference_errors=inference_errors,
        )
        
        logger.info(
            f"Validation run {run_id} complete: "
            f"{len(samples)} samples in {duration:.1f}s ({samples_per_second:.1f} samples/sec)"
        )
        
        return run
    
    def run_validation_sync(
        self,
        samples: List[ValidationSample],
        task: str = "triage",
        batch_size: int = 10,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        skip_inference: bool = False,
    ) -> ValidationRun:
        """Synchronous wrapper for run_validation."""
        return asyncio.run(
            self.run_validation(
                samples=samples,
                task=task,
                batch_size=batch_size,
                progress_callback=progress_callback,
                skip_inference=skip_inference,
            )
        )
    
    def compare_runs(
        self,
        baseline: ValidationRun,
        current: ValidationRun
    ) -> Dict[str, Any]:
        """Compare two validation runs to detect regression.
        
        Args:
            baseline: Previous/baseline validation run
            current: Current validation run to compare
            
        Returns:
            Comparison report with deltas and regression flags
        """
        comparison = {
            "baseline_run_id": baseline.run_id,
            "current_run_id": current.run_id,
            "baseline_timestamp": baseline.timestamp,
            "current_timestamp": current.timestamp,
            "classification": {},
            "scores": {},
            "confidence": {},
            "regressions": [],
            "improvements": [],
        }
        
        # Compare classification metrics
        if baseline.metrics.classification and current.metrics.classification:
            base_cls = baseline.metrics.classification
            curr_cls = current.metrics.classification
            
            comparison["classification"] = {
                "accuracy_delta": curr_cls.accuracy - base_cls.accuracy,
                "f1_delta": curr_cls.f1_macro - base_cls.f1_macro,
                "accuracy_baseline": base_cls.accuracy,
                "accuracy_current": curr_cls.accuracy,
                "f1_baseline": base_cls.f1_macro,
                "f1_current": curr_cls.f1_macro,
            }
            
            # Check for regression
            if curr_cls.accuracy < base_cls.accuracy - 0.02:
                comparison["regressions"].append({
                    "metric": "accuracy",
                    "baseline": base_cls.accuracy,
                    "current": curr_cls.accuracy,
                    "delta": curr_cls.accuracy - base_cls.accuracy,
                })
            elif curr_cls.accuracy > base_cls.accuracy + 0.02:
                comparison["improvements"].append({
                    "metric": "accuracy",
                    "baseline": base_cls.accuracy,
                    "current": curr_cls.accuracy,
                    "delta": curr_cls.accuracy - base_cls.accuracy,
                })
        
        # Compare score metrics
        if baseline.metrics.scores and current.metrics.scores:
            base_scores = baseline.metrics.scores
            curr_scores = current.metrics.scores
            
            comparison["scores"] = {
                "mae_delta": curr_scores.mae - base_scores.mae,
                "correlation_delta": curr_scores.correlation - base_scores.correlation,
                "mae_baseline": base_scores.mae,
                "mae_current": curr_scores.mae,
                "correlation_baseline": base_scores.correlation,
                "correlation_current": curr_scores.correlation,
            }
            
            # Check for regression (higher MAE is worse)
            if curr_scores.mae > base_scores.mae + 5:
                comparison["regressions"].append({
                    "metric": "mae",
                    "baseline": base_scores.mae,
                    "current": curr_scores.mae,
                    "delta": curr_scores.mae - base_scores.mae,
                })
            elif curr_scores.mae < base_scores.mae - 5:
                comparison["improvements"].append({
                    "metric": "mae",
                    "baseline": base_scores.mae,
                    "current": curr_scores.mae,
                    "delta": curr_scores.mae - base_scores.mae,
                })
        
        # Compare confidence calibration
        if baseline.metrics.confidence and current.metrics.confidence:
            base_conf = baseline.metrics.confidence
            curr_conf = current.metrics.confidence
            
            comparison["confidence"] = {
                "correlation_delta": (
                    curr_conf.confidence_accuracy_correlation - 
                    base_conf.confidence_accuracy_correlation
                ),
                "mean_confidence_delta": curr_conf.mean_confidence - base_conf.mean_confidence,
            }
        
        comparison["has_regressions"] = len(comparison["regressions"]) > 0
        comparison["has_improvements"] = len(comparison["improvements"]) > 0
        
        return comparison
