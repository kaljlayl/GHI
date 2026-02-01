"""Dataset loader for validation samples from multiple sources.

Supports loading from:
- Kaggle datasets (via kagglehub or kaggle API)
- Local CSV/JSON files
- PostgreSQL database (existing signals with analyst verdicts)
"""

import os
import json
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Literal
import csv

logger = logging.getLogger(__name__)


@dataclass
class ValidationSample:
    """A single validation sample with ground truth labels."""
    
    id: str
    text: str
    # Ground truth labels
    true_classification: Optional[str] = None
    true_priority_score: Optional[int] = None
    true_summary: Optional[str] = None
    
    # AI predictions (filled during validation)
    pred_classification: Optional[str] = None
    pred_priority_score: Optional[int] = None
    pred_summary: Optional[str] = None
    pred_confidence: Optional[float] = None
    pred_suggested_actions: Optional[List[str]] = None
    
    # Metadata
    source: str = "unknown"
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "text": self.text,
            "true_classification": self.true_classification,
            "true_priority_score": self.true_priority_score,
            "true_summary": self.true_summary,
            "pred_classification": self.pred_classification,
            "pred_priority_score": self.pred_priority_score,
            "pred_summary": self.pred_summary,
            "pred_confidence": self.pred_confidence,
            "pred_suggested_actions": self.pred_suggested_actions,
            "source": self.source,
            "metadata": self.metadata,
        }


class DatasetLoader:
    """Load validation datasets from multiple sources."""
    
    # Standard classification mappings for normalization
    CLASSIFICATION_ALIASES = {
        # Outbreak variants
        "outbreak": "outbreak",
        "disease_outbreak": "outbreak",
        "confirmed_outbreak": "outbreak",
        "active_outbreak": "outbreak",
        
        # Emerging pathogen variants
        "emerging_pathogen": "emerging_pathogen",
        "novel_pathogen": "emerging_pathogen",
        "new_disease": "emerging_pathogen",
        
        # Rumor variants
        "rumor": "rumor",
        "unverified": "rumor",
        "suspected": "rumor",
        
        # Misinformation variants
        "misinformation": "misinformation",
        "false": "misinformation",
        "fake": "misinformation",
        "hoax": "misinformation",
        
        # Public health event variants
        "public_health_event": "public_health_event",
        "health_event": "public_health_event",
        "phe": "public_health_event",
        
        # Non-actionable
        "non_actionable": "non_actionable",
        "noise": "non_actionable",
        "irrelevant": "non_actionable",
    }
    
    # Priority score mappings for categorical labels
    PRIORITY_MAPPINGS = {
        "critical": 95,
        "high": 80,
        "medium": 55,
        "low": 25,
        "very_low": 10,
    }
    
    def __init__(self, data_dir: Optional[str] = None):
        """Initialize the dataset loader.
        
        Args:
            data_dir: Directory for storing downloaded datasets.
                     Defaults to ./validation_data
        """
        self.data_dir = Path(data_dir or "./validation_data")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        
        # Check for Kaggle credentials
        self.kaggle_token = os.getenv("KAGGLE_API_TOKEN")
        if self.kaggle_token:
            logger.info("Kaggle API token found")
        else:
            logger.warning("KAGGLE_API_TOKEN not set - Kaggle downloads disabled")
    
    def normalize_classification(self, label: str) -> str:
        """Normalize classification labels to standard categories."""
        if not label:
            return "unknown"
        
        normalized = label.lower().strip().replace(" ", "_").replace("-", "_")
        return self.CLASSIFICATION_ALIASES.get(normalized, normalized)
    
    def normalize_priority(self, value: Any) -> Optional[int]:
        """Normalize priority scores to 0-100 integer range."""
        if value is None:
            return None
            
        # Handle string categorical labels
        if isinstance(value, str):
            normalized = value.lower().strip()
            if normalized in self.PRIORITY_MAPPINGS:
                return self.PRIORITY_MAPPINGS[normalized]
            # Try to parse as number
            try:
                value = float(value)
            except ValueError:
                return None
        
        # Handle numeric values
        if isinstance(value, (int, float)):
            score = int(value)
            # Clamp to valid range
            return max(0, min(100, score))
        
        return None
    
    def load_from_csv(
        self,
        filepath: str,
        text_column: str = "text",
        classification_column: Optional[str] = "classification",
        priority_column: Optional[str] = "priority",
        id_column: Optional[str] = "id",
        source_name: str = "csv"
    ) -> List[ValidationSample]:
        """Load validation samples from a CSV file.
        
        Args:
            filepath: Path to CSV file
            text_column: Column name containing the signal text
            classification_column: Column name for ground truth classification
            priority_column: Column name for ground truth priority score
            id_column: Column name for sample ID (auto-generated if not provided)
            source_name: Name to identify this data source
            
        Returns:
            List of ValidationSample objects
        """
        samples = []
        filepath = Path(filepath)
        
        if not filepath.exists():
            raise FileNotFoundError(f"CSV file not found: {filepath}")
        
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            
            for idx, row in enumerate(reader):
                # Get text (required)
                text = row.get(text_column, "").strip()
                if not text:
                    logger.warning(f"Skipping row {idx}: empty text")
                    continue
                
                # Get ID
                sample_id = row.get(id_column, f"{source_name}_{idx}")
                
                # Get ground truth labels
                true_class = None
                if classification_column and classification_column in row:
                    true_class = self.normalize_classification(row[classification_column])
                
                true_priority = None
                if priority_column and priority_column in row:
                    true_priority = self.normalize_priority(row[priority_column])
                
                # Create sample
                sample = ValidationSample(
                    id=str(sample_id),
                    text=text,
                    true_classification=true_class,
                    true_priority_score=true_priority,
                    source=source_name,
                    metadata={k: v for k, v in row.items() 
                             if k not in [text_column, classification_column, priority_column, id_column]}
                )
                samples.append(sample)
        
        logger.info(f"Loaded {len(samples)} samples from {filepath}")
        return samples
    
    def load_from_json(
        self,
        filepath: str,
        text_field: str = "text",
        classification_field: Optional[str] = "classification",
        priority_field: Optional[str] = "priority_score",
        id_field: Optional[str] = "id",
        source_name: str = "json"
    ) -> List[ValidationSample]:
        """Load validation samples from a JSON file.
        
        Supports both JSON array format and newline-delimited JSON (JSONL).
        
        Args:
            filepath: Path to JSON/JSONL file
            text_field: Field name containing the signal text
            classification_field: Field name for ground truth classification
            priority_field: Field name for ground truth priority score
            id_field: Field name for sample ID
            source_name: Name to identify this data source
            
        Returns:
            List of ValidationSample objects
        """
        samples = []
        filepath = Path(filepath)
        
        if not filepath.exists():
            raise FileNotFoundError(f"JSON file not found: {filepath}")
        
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read().strip()
            
            # Try JSON array first
            try:
                data = json.loads(content)
                if isinstance(data, list):
                    records = data
                elif isinstance(data, dict):
                    # Single record
                    records = [data]
                else:
                    raise ValueError("Unexpected JSON structure")
            except json.JSONDecodeError:
                # Try JSONL format
                records = []
                for line in content.split('\n'):
                    line = line.strip()
                    if line:
                        records.append(json.loads(line))
        
        for idx, record in enumerate(records):
            # Get text (required)
            text = record.get(text_field, "").strip()
            if not text:
                logger.warning(f"Skipping record {idx}: empty text")
                continue
            
            # Get ID
            sample_id = record.get(id_field, f"{source_name}_{idx}")
            
            # Get ground truth labels
            true_class = None
            if classification_field:
                raw_class = record.get(classification_field)
                if raw_class:
                    true_class = self.normalize_classification(raw_class)
            
            true_priority = None
            if priority_field:
                raw_priority = record.get(priority_field)
                true_priority = self.normalize_priority(raw_priority)
            
            # Create sample
            sample = ValidationSample(
                id=str(sample_id),
                text=text,
                true_classification=true_class,
                true_priority_score=true_priority,
                source=source_name,
                metadata={k: v for k, v in record.items()
                         if k not in [text_field, classification_field, priority_field, id_field]}
            )
            samples.append(sample)
        
        logger.info(f"Loaded {len(samples)} samples from {filepath}")
        return samples
    
    def load_from_kaggle(
        self,
        dataset_ref: str,
        filename: Optional[str] = None,
        text_column: str = "text",
        classification_column: Optional[str] = None,
        priority_column: Optional[str] = None,
        id_column: Optional[str] = None,
    ) -> List[ValidationSample]:
        """Load validation samples from a Kaggle dataset.
        
        Args:
            dataset_ref: Kaggle dataset reference (e.g., "username/dataset-name")
            filename: Name of the file to load. If None, auto-selects largest CSV/JSON.
            ...
        """
        if not self.kaggle_token:
            raise ValueError("KAGGLE_API_TOKEN not set. Cannot download from Kaggle.")
        
        try:
            import kagglehub
        except ImportError:
            logger.info("Installing kagglehub...")
            import subprocess
            subprocess.check_call(["pip", "install", "kagglehub"])
            import kagglehub
        
        # Set up authentication
        os.environ["KAGGLE_API_TOKEN"] = self.kaggle_token
        
        # Download dataset
        logger.info(f"Downloading dataset: {dataset_ref}")
        try:
            dataset_path = kagglehub.dataset_download(dataset_ref)
        except Exception as e:
            logger.error(f"Kaggle download failed: {e}")
            raise
        
        dataset_dir = Path(dataset_path)
        target_file = None
        
        if filename:
            target_file = dataset_dir / filename
            if not target_file.exists():
                # Search subdirectories
                for f in dataset_dir.rglob(filename):
                    target_file = f
                    break
        else:
            # Auto-discover: Find largest CSV or JSON file
            candidates = list(dataset_dir.rglob("*.csv")) + list(dataset_dir.rglob("*.json")) + list(dataset_dir.rglob("*.jsonl"))
            if not candidates:
                 raise FileNotFoundError(f"No CSV or JSON files found in {dataset_ref}")
            
            # Sort by size descending
            target_file = sorted(candidates, key=lambda x: x.stat().st_size, reverse=True)[0]
            logger.info(f"Auto-selected dataset file: {target_file.name}")
            
        if not target_file or not target_file.exists():
            available = list(dataset_dir.rglob("*"))
            raise FileNotFoundError(
                f"File '{filename}' not found in dataset. "
                f"Available files: {[str(f.relative_to(dataset_dir)) for f in available if f.is_file()]}"
            )
        
        # Load based on file extension
        source_name = f"kaggle:{dataset_ref}/{target_file.name}"
        if target_file.suffix.lower() == '.csv':
            return self.load_from_csv(
                str(target_file),
                text_column=text_column,
                classification_column=classification_column,
                priority_column=priority_column,
                id_column=id_column,
                source_name=source_name
            )
        elif target_file.suffix.lower() in ['.json', '.jsonl']:
            return self.load_from_json(
                str(target_file),
                text_field=text_column,
                classification_field=classification_column,
                priority_field=priority_column,
                id_field=id_column,
                source_name=source_name
            )
        else:
            raise ValueError(f"Unsupported file type: {target_file.suffix}")
    
    def load_from_database(
        self,
        connection_string: Optional[str] = None,
        query: Optional[str] = None,
        limit: int = 1000
    ) -> List[ValidationSample]:
        """Load validation samples from the GHI database.
        
        Loads signals that have been reviewed by analysts (ground truth).
        
        Args:
            connection_string: PostgreSQL connection string. 
                              Defaults to DATABASE_URL env var.
            query: Custom SQL query. Defaults to fetching reviewed signals.
            limit: Maximum number of samples to load.
            
        Returns:
            List of ValidationSample objects
        """
        import psycopg2
        from psycopg2.extras import RealDictCursor
        
        conn_str = connection_string or os.getenv("DATABASE_URL")
        if not conn_str:
            raise ValueError("No database connection string provided")
        
        # Default query: get signals with analyst verdicts (escalated or archived)
        if not query:
            query = f"""
                SELECT 
                    id,
                    description as text,
                    -- Ground truth from analyst actions
                    CASE 
                        WHEN triage_status != 'Pending Triage' THEN 
                            COALESCE(outbreak_status, ai_classification)
                        ELSE ai_classification
                    END as true_classification,
                    CASE
                        WHEN triage_status != 'Pending Triage' THEN
                            COALESCE(priority_score, ai_risk_score)
                        ELSE priority_score
                    END as true_priority_score,
                    -- AI predictions for comparison
                    ai_classification as pred_classification,
                    ai_risk_score as pred_priority_score,
                    ai_summary as pred_summary,
                    ai_confidence as pred_confidence,
                    -- Metadata
                    triage_status,
                    disease,
                    country,
                    created_at
                FROM signals
                WHERE triage_status != 'Pending Triage'
                AND description IS NOT NULL
                AND description != ''
                ORDER BY created_at DESC
                LIMIT {limit}
            """
        
        samples = []
        
        with psycopg2.connect(conn_str) as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query)
                rows = cur.fetchall()
                
                for row in rows:
                    sample = ValidationSample(
                        id=str(row.get('id', '')),
                        text=row.get('text', ''),
                        true_classification=self.normalize_classification(
                            row.get('true_classification')
                        ) if row.get('true_classification') else None,
                        true_priority_score=self.normalize_priority(
                            row.get('true_priority_score')
                        ),
                        pred_classification=row.get('pred_classification'),
                        pred_priority_score=row.get('pred_priority_score'),
                        pred_summary=row.get('pred_summary'),
                        pred_confidence=row.get('pred_confidence'),
                        source="database",
                        metadata={
                            k: str(v) for k, v in row.items()
                            if k not in ['id', 'text', 'true_classification', 
                                        'true_priority_score', 'pred_classification',
                                        'pred_priority_score', 'pred_summary', 'pred_confidence']
                            and v is not None
                        }
                    )
                    samples.append(sample)
        
        logger.info(f"Loaded {len(samples)} samples from database")
        return samples
    
    def merge_datasets(
        self,
        *datasets: List[ValidationSample],
        deduplicate: bool = True
    ) -> List[ValidationSample]:
        """Merge multiple datasets into one.
        
        Args:
            *datasets: Variable number of dataset lists to merge
            deduplicate: If True, remove samples with duplicate IDs
            
        Returns:
            Merged list of ValidationSample objects
        """
        merged = []
        seen_ids = set()
        
        for dataset in datasets:
            for sample in dataset:
                if deduplicate:
                    if sample.id in seen_ids:
                        logger.debug(f"Skipping duplicate ID: {sample.id}")
                        continue
                    seen_ids.add(sample.id)
                merged.append(sample)
        
        logger.info(f"Merged {len(merged)} samples from {len(datasets)} datasets")
        return merged
    
    def save_samples(
        self,
        samples: List[ValidationSample],
        filepath: str,
        format: Literal["json", "csv"] = "json"
    ) -> None:
        """Save validation samples to a file.
        
        Args:
            samples: List of validation samples
            filepath: Output file path
            format: Output format (json or csv)
        """
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        if format == "json":
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump([s.to_dict() for s in samples], f, indent=2, default=str)
        elif format == "csv":
            if not samples:
                return
            
            # Get all fields
            fieldnames = list(samples[0].to_dict().keys())
            
            with open(filepath, 'w', encoding='utf-8', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for sample in samples:
                    row = sample.to_dict()
                    # Serialize complex fields
                    row['pred_suggested_actions'] = json.dumps(row.get('pred_suggested_actions'))
                    row['metadata'] = json.dumps(row.get('metadata'))
                    writer.writerow(row)
        
        logger.info(f"Saved {len(samples)} samples to {filepath}")
