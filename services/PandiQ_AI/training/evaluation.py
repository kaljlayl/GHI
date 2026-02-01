import logging
import torch
import numpy as np
from typing import List, Dict, Any, Tuple
from sklearn.metrics import f1_score, precision_score, recall_score
from transformers import pipeline, AutoTokenizer, AutoModelForSequenceClassification

logger = logging.getLogger(__name__)

class IHREvaluator:
    """
    Evaluation framework for the Digital IHR Officer.
    
    Implements:
    - BERTScore for semantic similarity (semantic grounding)
    - NLI for factual consistency (hallucination detection)
    - IHR Compliance Score (F1 on Annex 2 criteria)
    """
    
    def __init__(
        self,
        nli_model: str = "facebook/bart-large-mnli",
        device: str = "cuda" if torch.cuda.is_available() else "cpu"
    ):
        self.device = device
        logger.info(f"Initializing Evaluator on {device}")
        
        # Initialize NLI pipeline for factual consistency
        try:
            self.nli_pipe = pipeline(
                "sentiment-analysis",
                model=nli_model,
                device=0 if device == "cuda" else -1
            )
            self.nli_labels = {"entailment": "ENTAILMENT", "neutral": "NEUTRAL", "contradiction": "CONTRADICTION"}
        except Exception as e:
            logger.error(f"Failed to load NLI model: {e}")
            self.nli_pipe = None

    def calculate_ihr_compliance(
        self,
        predictions: List[Dict[str, bool]],
        ground_truth: List[Dict[str, bool]]
    ) -> Dict[str, float]:
        """
        Calculate the IHR Compliance Score (F1-score across 4 criteria).
        
        Args:
            predictions: List of dicts with Annex 2 boolean answers
            ground_truth: List of reference dicts
            
        Returns:
            Dictionary with per-criteria and aggregate F1 scores
        """
        criteria = [
            "question_1_serious_impact",
            "question_2_unusual_unexpected",
            "question_3_international_spread",
            "question_4_travel_trade_restrictions"
        ]
        
        scores = {}
        all_y_true = []
        all_y_pred = []
        
        for criterion in criteria:
            y_true = [bool(gt[criterion]) for gt in ground_truth]
            y_pred = [bool(pred.get(criterion, False)) for pred in predictions]
            
            f1 = f1_score(y_true, y_pred, zero_division=0)
            scores[f criterion + "_f1"] = f1
            
            all_y_true.extend(y_true)
            all_y_pred.extend(y_pred)
            
        # Overall IHR Compliance Score (Macro F1)
        scores["ihr_compliance_score"] = f1_score(all_y_true, all_y_pred, average="macro", zero_division=0)
        
        return scores

    def check_factual_consistency(
        self,
        premise: str,
        hypothesis: str
    ) -> Dict[str, Any]:
        """
        Check factual consistency using NLI (Natural Language Inference).
        Checks if the generated report (hypothesis) is entailed by the source data (premise).
        """
        if not self.nli_pipe:
            return {"status": "error", "message": "NLI pipeline not available"}
        
        # NLI logic: entailment means hypothesis is supported by premise
        # We use a cross-encoder or MNLI model
        # For simplicity, we'll use a standard zero-shot approach or specialized NLI
        
        # Template for NLI
        result = self.nli_pipe(f"{premise} [SEP] {hypothesis}")
        
        # This part depends on the specific NLI model labels
        # Assuming typical MNLI labels: Contradiction, Neutral, Entailment
        
        return {
            "result": result,
            "consistent": result[0]['label'] != "CONTRADICTION"
        }

    def calculate_bertscore_simple(self, ref: str, cand: str):
        """
        Calculates simple semantic similarity if bert_score package is missing.
        Real implementation would use `bert_score` package.
        """
        # Placeholder for real BERTScore integration
        # In production: from bert_score import score; P, R, F1 = score([cand], [ref], lang="en")
        pass

def run_evaluation_sample():
    evaluator = IHREvaluator()
    
    gt = [{
        "question_1_serious_impact": True,
        "question_2_unusual_unexpected": True,
        "question_3_international_spread": False,
        "question_4_travel_trade_restrictions": False
    }]
    
    pred = [{
        "question_1_serious_impact": True,
        "question_2_unusual_unexpected": False,
        "question_3_international_spread": False,
        "question_4_travel_trade_restrictions": False
    }]
    
    scores = evaluator.calculate_ihr_compliance(pred, gt)
    print(f"IHR Scores: {scores}")

if __name__ == "__main__":
    run_evaluation_sample()
