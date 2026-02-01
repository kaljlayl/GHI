"""Validation metrics calculator.

Computes comprehensive metrics for evaluating AI model performance:
- Classification metrics (accuracy, precision, recall, F1, confusion matrix)
- Priority score metrics (MAE, RMSE, correlation)
- Summary quality metrics (optional BLEU/ROUGE)
- Confidence calibration
"""

import logging
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple, Any
from collections import Counter
import math

from .dataset_loader import ValidationSample

logger = logging.getLogger(__name__)


@dataclass
class ClassificationMetrics:
    """Metrics for classification evaluation."""
    
    accuracy: float
    precision_macro: float
    recall_macro: float
    f1_macro: float
    
    # Per-class metrics
    per_class_precision: Dict[str, float] = field(default_factory=dict)
    per_class_recall: Dict[str, float] = field(default_factory=dict)
    per_class_f1: Dict[str, float] = field(default_factory=dict)
    
    # Confusion matrix: {true_label: {pred_label: count}}
    confusion_matrix: Dict[str, Dict[str, int]] = field(default_factory=dict)
    
    # Class distribution
    class_distribution_true: Dict[str, int] = field(default_factory=dict)
    class_distribution_pred: Dict[str, int] = field(default_factory=dict)
    
    n_samples: int = 0
    labels: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "accuracy": round(self.accuracy, 4),
            "precision_macro": round(self.precision_macro, 4),
            "recall_macro": round(self.recall_macro, 4),
            "f1_macro": round(self.f1_macro, 4),
            "per_class_precision": {k: round(v, 4) for k, v in self.per_class_precision.items()},
            "per_class_recall": {k: round(v, 4) for k, v in self.per_class_recall.items()},
            "per_class_f1": {k: round(v, 4) for k, v in self.per_class_f1.items()},
            "confusion_matrix": self.confusion_matrix,
            "class_distribution_true": self.class_distribution_true,
            "class_distribution_pred": self.class_distribution_pred,
            "n_samples": self.n_samples,
            "labels": self.labels,
        }


@dataclass
class ScoreMetrics:
    """Metrics for priority score evaluation."""
    
    mae: float  # Mean Absolute Error
    rmse: float  # Root Mean Square Error
    mape: Optional[float]  # Mean Absolute Percentage Error
    correlation: float  # Pearson correlation
    
    # Score distribution analysis
    mean_true: float
    mean_pred: float
    std_true: float
    std_pred: float
    
    # Criticality alignment (matches in high-priority bucket)
    critical_precision: float  # Pred critical when true critical
    critical_recall: float  # True critical detected as critical
    
    n_samples: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "mae": round(self.mae, 2),
            "rmse": round(self.rmse, 2),
            "mape": round(self.mape, 4) if self.mape else None,
            "correlation": round(self.correlation, 4),
            "mean_true": round(self.mean_true, 2),
            "mean_pred": round(self.mean_pred, 2),
            "std_true": round(self.std_true, 2),
            "std_pred": round(self.std_pred, 2),
            "critical_precision": round(self.critical_precision, 4),
            "critical_recall": round(self.critical_recall, 4),
            "n_samples": self.n_samples,
        }


@dataclass
class ConfidenceMetrics:
    """Metrics for evaluating model confidence calibration."""
    
    mean_confidence: float
    confidence_accuracy_correlation: float  # Higher confidence = correct?
    
    # Binned calibration
    calibration_bins: Dict[str, Dict[str, float]] = field(default_factory=dict)
    
    # Confidence on correct vs incorrect predictions
    mean_confidence_correct: float = 0.0
    mean_confidence_incorrect: float = 0.0
    
    n_samples: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "mean_confidence": round(self.mean_confidence, 4),
            "confidence_accuracy_correlation": round(self.confidence_accuracy_correlation, 4),
            "mean_confidence_correct": round(self.mean_confidence_correct, 4),
            "mean_confidence_incorrect": round(self.mean_confidence_incorrect, 4),
            "calibration_bins": self.calibration_bins,
            "n_samples": self.n_samples,
        }


@dataclass
class ValidationMetrics:
    """Complete validation metrics report."""
    
    classification: Optional[ClassificationMetrics] = None
    scores: Optional[ScoreMetrics] = None
    confidence: Optional[ConfidenceMetrics] = None
    
    # Summary statistics
    total_samples: int = 0
    samples_with_classification: int = 0
    samples_with_scores: int = 0
    samples_with_predictions: int = 0
    
    # Error analysis
    high_confidence_errors: List[Dict] = field(default_factory=list)
    systematic_confusions: List[Tuple[str, str, int]] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "classification": self.classification.to_dict() if self.classification else None,
            "scores": self.scores.to_dict() if self.scores else None,
            "confidence": self.confidence.to_dict() if self.confidence else None,
            "total_samples": self.total_samples,
            "samples_with_classification": self.samples_with_classification,
            "samples_with_scores": self.samples_with_scores,
            "samples_with_predictions": self.samples_with_predictions,
            "high_confidence_errors": self.high_confidence_errors[:10],  # Top 10
            "systematic_confusions": self.systematic_confusions[:10],
        }


class MetricsCalculator:
    """Calculate validation metrics from prediction results."""
    
    # Criticality thresholds (matching PandemIQ Intelligence Standards)
    CRITICAL_THRESHOLD = 90
    HIGH_THRESHOLD = 70
    MEDIUM_THRESHOLD = 50
    
    def __init__(self):
        """Initialize the metrics calculator."""
        pass
    
    def compute_all(
        self, 
        samples: List[ValidationSample]
    ) -> ValidationMetrics:
        """Compute all validation metrics.
        
        Args:
            samples: List of validation samples with predictions
            
        Returns:
            Complete ValidationMetrics object
        """
        metrics = ValidationMetrics()
        metrics.total_samples = len(samples)
        
        # Filter samples by what data is available
        classification_samples = [
            s for s in samples 
            if s.true_classification and s.pred_classification
        ]
        score_samples = [
            s for s in samples
            if s.true_priority_score is not None and s.pred_priority_score is not None
        ]
        confidence_samples = [
            s for s in samples
            if s.pred_confidence is not None and s.true_classification and s.pred_classification
        ]
        
        metrics.samples_with_classification = len(classification_samples)
        metrics.samples_with_scores = len(score_samples)
        metrics.samples_with_predictions = len([s for s in samples if s.pred_classification])
        
        # Compute classification metrics
        if classification_samples:
            metrics.classification = self._compute_classification_metrics(classification_samples)
        
        # Compute score metrics
        if score_samples:
            metrics.scores = self._compute_score_metrics(score_samples)
        
        # Compute confidence calibration
        if confidence_samples:
            metrics.confidence = self._compute_confidence_metrics(confidence_samples)
        
        # Error analysis
        metrics.high_confidence_errors = self._find_high_confidence_errors(samples)
        metrics.systematic_confusions = self._find_systematic_confusions(
            metrics.classification.confusion_matrix if metrics.classification else {}
        )
        
        return metrics
    
    def _compute_classification_metrics(
        self, 
        samples: List[ValidationSample]
    ) -> ClassificationMetrics:
        """Compute classification precision, recall, F1, and confusion matrix."""
        
        # Build confusion matrix
        true_labels = [s.true_classification for s in samples]
        pred_labels = [s.pred_classification for s in samples]
        
        all_labels = sorted(set(true_labels) | set(pred_labels))
        
        # Initialize confusion matrix
        confusion = {label: {l: 0 for l in all_labels} for label in all_labels}
        
        correct = 0
        for true, pred in zip(true_labels, pred_labels):
            confusion[true][pred] += 1
            if true == pred:
                correct += 1
        
        # Calculate accuracy
        accuracy = correct / len(samples) if samples else 0
        
        # Calculate per-class metrics
        per_class_precision = {}
        per_class_recall = {}
        per_class_f1 = {}
        
        for label in all_labels:
            # True positives
            tp = confusion[label][label]
            
            # False positives (others predicted as this label)
            fp = sum(confusion[other][label] for other in all_labels if other != label)
            
            # False negatives (this label predicted as others)
            fn = sum(confusion[label][other] for other in all_labels if other != label)
            
            # Precision
            precision = tp / (tp + fp) if (tp + fp) > 0 else 0
            per_class_precision[label] = precision
            
            # Recall
            recall = tp / (tp + fn) if (tp + fn) > 0 else 0
            per_class_recall[label] = recall
            
            # F1
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0
            per_class_f1[label] = f1
        
        # Macro averages
        n_classes = len(all_labels) if all_labels else 1
        precision_macro = sum(per_class_precision.values()) / n_classes
        recall_macro = sum(per_class_recall.values()) / n_classes
        f1_macro = sum(per_class_f1.values()) / n_classes
        
        return ClassificationMetrics(
            accuracy=accuracy,
            precision_macro=precision_macro,
            recall_macro=recall_macro,
            f1_macro=f1_macro,
            per_class_precision=per_class_precision,
            per_class_recall=per_class_recall,
            per_class_f1=per_class_f1,
            confusion_matrix=confusion,
            class_distribution_true=dict(Counter(true_labels)),
            class_distribution_pred=dict(Counter(pred_labels)),
            n_samples=len(samples),
            labels=all_labels,
        )
    
    def _compute_score_metrics(
        self, 
        samples: List[ValidationSample]
    ) -> ScoreMetrics:
        """Compute priority score MAE, RMSE, and correlation."""
        
        true_scores = [s.true_priority_score for s in samples]
        pred_scores = [s.pred_priority_score for s in samples]
        
        n = len(samples)
        
        # MAE
        mae = sum(abs(t - p) for t, p in zip(true_scores, pred_scores)) / n
        
        # RMSE
        mse = sum((t - p) ** 2 for t, p in zip(true_scores, pred_scores)) / n
        rmse = math.sqrt(mse)
        
        # MAPE (avoid division by zero)
        mape = None
        non_zero = [(t, p) for t, p in zip(true_scores, pred_scores) if t > 0]
        if non_zero:
            mape = sum(abs(t - p) / t for t, p in non_zero) / len(non_zero)
        
        # Pearson correlation
        mean_true = sum(true_scores) / n
        mean_pred = sum(pred_scores) / n
        
        numerator = sum((t - mean_true) * (p - mean_pred) for t, p in zip(true_scores, pred_scores))
        
        sum_sq_true = sum((t - mean_true) ** 2 for t in true_scores)
        sum_sq_pred = sum((p - mean_pred) ** 2 for p in pred_scores)
        
        denominator = math.sqrt(sum_sq_true * sum_sq_pred) if sum_sq_true * sum_sq_pred > 0 else 1
        correlation = numerator / denominator
        
        # Standard deviation
        std_true = math.sqrt(sum_sq_true / n) if n > 0 else 0
        std_pred = math.sqrt(sum_sq_pred / n) if n > 0 else 0
        
        # Criticality alignment
        true_critical = [s for s in samples if s.true_priority_score >= self.CRITICAL_THRESHOLD]
        pred_critical = [s for s in samples if s.pred_priority_score >= self.CRITICAL_THRESHOLD]
        
        true_critical_ids = {s.id for s in true_critical}
        pred_critical_ids = {s.id for s in pred_critical}
        
        true_positives = len(true_critical_ids & pred_critical_ids)
        
        critical_precision = true_positives / len(pred_critical) if pred_critical else 0
        critical_recall = true_positives / len(true_critical) if true_critical else 0
        
        return ScoreMetrics(
            mae=mae,
            rmse=rmse,
            mape=mape,
            correlation=correlation,
            mean_true=mean_true,
            mean_pred=mean_pred,
            std_true=std_true,
            std_pred=std_pred,
            critical_precision=critical_precision,
            critical_recall=critical_recall,
            n_samples=n,
        )
    
    def _compute_confidence_metrics(
        self, 
        samples: List[ValidationSample]
    ) -> ConfidenceMetrics:
        """Compute confidence calibration metrics."""
        
        confidences = [s.pred_confidence for s in samples]
        correct = [1 if s.true_classification == s.pred_classification else 0 for s in samples]
        
        n = len(samples)
        mean_confidence = sum(confidences) / n
        
        # Correlation between confidence and correctness
        mean_correct = sum(correct) / n
        
        numerator = sum(
            (c - mean_confidence) * (corr - mean_correct) 
            for c, corr in zip(confidences, correct)
        )
        
        sum_sq_conf = sum((c - mean_confidence) ** 2 for c in confidences)
        sum_sq_corr = sum((corr - mean_correct) ** 2 for corr in correct)
        
        denominator = math.sqrt(sum_sq_conf * sum_sq_corr) if sum_sq_conf * sum_sq_corr > 0 else 1
        correlation = numerator / denominator
        
        # Mean confidence by correctness
        correct_samples = [s.pred_confidence for s, c in zip(samples, correct) if c == 1]
        incorrect_samples = [s.pred_confidence for s, c in zip(samples, correct) if c == 0]
        
        mean_conf_correct = sum(correct_samples) / len(correct_samples) if correct_samples else 0
        mean_conf_incorrect = sum(incorrect_samples) / len(incorrect_samples) if incorrect_samples else 0
        
        # Binned calibration (0.0-0.2, 0.2-0.4, etc.)
        bins = {}
        for lower in [0.0, 0.2, 0.4, 0.6, 0.8]:
            upper = lower + 0.2
            bin_name = f"{lower:.1f}-{upper:.1f}"
            
            bin_samples = [
                (s.pred_confidence, 1 if s.true_classification == s.pred_classification else 0)
                for s in samples
                if lower <= s.pred_confidence < upper
            ]
            
            if bin_samples:
                avg_conf = sum(c for c, _ in bin_samples) / len(bin_samples)
                avg_acc = sum(a for _, a in bin_samples) / len(bin_samples)
                bins[bin_name] = {
                    "avg_confidence": round(avg_conf, 4),
                    "avg_accuracy": round(avg_acc, 4),
                    "n_samples": len(bin_samples),
                    "calibration_error": round(abs(avg_conf - avg_acc), 4),
                }
        
        return ConfidenceMetrics(
            mean_confidence=mean_confidence,
            confidence_accuracy_correlation=correlation,
            calibration_bins=bins,
            mean_confidence_correct=mean_conf_correct,
            mean_confidence_incorrect=mean_conf_incorrect,
            n_samples=n,
        )
    
    def _find_high_confidence_errors(
        self, 
        samples: List[ValidationSample],
        confidence_threshold: float = 0.8
    ) -> List[Dict]:
        """Find samples with high confidence but wrong predictions."""
        
        errors = []
        for s in samples:
            if (s.pred_confidence is not None and 
                s.pred_confidence >= confidence_threshold and
                s.true_classification and s.pred_classification and
                s.true_classification != s.pred_classification):
                
                errors.append({
                    "id": s.id,
                    "text_preview": s.text[:200] + "..." if len(s.text) > 200 else s.text,
                    "true_classification": s.true_classification,
                    "pred_classification": s.pred_classification,
                    "confidence": s.pred_confidence,
                    "source": s.source,
                })
        
        # Sort by confidence (highest first)
        errors.sort(key=lambda x: x["confidence"], reverse=True)
        return errors
    
    def _find_systematic_confusions(
        self, 
        confusion_matrix: Dict[str, Dict[str, int]]
    ) -> List[Tuple[str, str, int]]:
        """Find pairs of labels that are frequently confused."""
        
        confusions = []
        for true_label, predictions in confusion_matrix.items():
            for pred_label, count in predictions.items():
                if true_label != pred_label and count > 0:
                    confusions.append((true_label, pred_label, count))
        
        # Sort by frequency (highest first)
        confusions.sort(key=lambda x: x[2], reverse=True)
        return confusions
