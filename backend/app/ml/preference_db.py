"""
Preference Database for RLHF

Stores and manages human preference data for reward model training.
Handles preference pairs, feedback collection, and training data export.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any
from uuid import UUID, uuid4
from enum import Enum

from sqlalchemy import Column, String, DateTime, Text, Integer, Float, Enum as SQLEnum, ForeignKey
from sqlalchemy.dialects.postgresql import UUID as PGUUID, JSONB
from sqlalchemy.orm import Session, relationship

from app.database import Base

logger = logging.getLogger(__name__)


class PreferenceChoice(str, Enum):
    """Human preference choice."""
    A = "A"  # Response A is better
    B = "B"  # Response B is better
    EQUAL = "E"  # Both responses are equally good
    NEITHER = "N"  # Neither response is good


class PreferencePair(Base):
    """
    Stores a preference comparison between two AI responses.
    """
    __tablename__ = "preference_pairs"

    id = Column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)

    # The signal/context this preference is for
    signal_id = Column(PGUUID(as_uuid=True), ForeignKey("signals.id"), nullable=True)

    # The prompt/context shown to the user
    prompt = Column(Text, nullable=False)

    # Two competing responses
    response_a = Column(Text, nullable=False)
    response_b = Column(Text, nullable=False)

    # AI metadata for responses
    response_a_metadata = Column(JSONB, default=dict)  # model version, temperature, etc.
    response_b_metadata = Column(JSONB, default=dict)

    # Human preference
    preference = Column(SQLEnum(PreferenceChoice), nullable=True)

    # Human feedback details
    reviewer_id = Column(PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    reviewer_notes = Column(Text, nullable=True)
    confidence = Column(Float, nullable=True)  # 0-1 how confident the reviewer is

    # Timing
    created_at = Column(DateTime, default=datetime.utcnow)
    reviewed_at = Column(DateTime, nullable=True)

    # Training status
    used_in_training = Column(DateTime, nullable=True)  # When used to train reward model
    training_batch_id = Column(String(100), nullable=True)

    # Quality flags
    flagged_for_review = Column(DateTime, nullable=True)
    flag_reason = Column(String(255), nullable=True)


class FeedbackLog(Base):
    """
    Logs all human feedback for AI outputs (simpler than preference pairs).
    Used for collecting data that can later be converted to preference pairs.
    """
    __tablename__ = "feedback_logs"

    id = Column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)

    signal_id = Column(PGUUID(as_uuid=True), ForeignKey("signals.id"), nullable=False)

    # The AI output that was evaluated
    ai_output = Column(JSONB, nullable=False)  # Full AI response with all fields

    # Human verdict
    verdict = Column(String(50), nullable=False)  # "verified", "rejected", "partially_correct"

    # What the correct answer should have been (for rejected/partial)
    correction = Column(JSONB, nullable=True)

    # Details
    reviewer_id = Column(PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    notes = Column(Text, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)

    # Processing status
    converted_to_preference = Column(DateTime, nullable=True)
    preference_pair_id = Column(PGUUID(as_uuid=True), ForeignKey("preference_pairs.id"), nullable=True)


class PreferenceStore:
    """
    Manages preference data collection and retrieval for RLHF training.
    """

    def __init__(self, db: Session):
        self.db = db

    def create_preference_pair(
        self,
        prompt: str,
        response_a: str,
        response_b: str,
        signal_id: Optional[UUID] = None,
        response_a_metadata: Optional[Dict] = None,
        response_b_metadata: Optional[Dict] = None
    ) -> PreferencePair:
        """
        Create a new preference pair for human evaluation.

        Args:
            prompt: The context/prompt shown to the human
            response_a: First AI response
            response_b: Second AI response
            signal_id: Optional signal this relates to
            response_a_metadata: Metadata for response A
            response_b_metadata: Metadata for response B

        Returns:
            Created PreferencePair
        """
        pair = PreferencePair(
            prompt=prompt,
            response_a=response_a,
            response_b=response_b,
            signal_id=signal_id,
            response_a_metadata=response_a_metadata or {},
            response_b_metadata=response_b_metadata or {}
        )
        self.db.add(pair)
        self.db.flush()
        logger.info(f"Created preference pair {pair.id}")
        return pair

    def submit_preference(
        self,
        pair_id: UUID,
        preference: PreferenceChoice,
        reviewer_id: UUID,
        notes: Optional[str] = None,
        confidence: Optional[float] = None
    ) -> PreferencePair:
        """
        Submit a human preference for a pair.

        Args:
            pair_id: The preference pair ID
            preference: Human choice (A, B, E, or N)
            reviewer_id: Who made the choice
            notes: Optional notes explaining the choice
            confidence: How confident (0-1)

        Returns:
            Updated PreferencePair
        """
        pair = self.db.query(PreferencePair).filter(PreferencePair.id == pair_id).first()
        if not pair:
            raise ValueError(f"Preference pair {pair_id} not found")

        pair.preference = preference
        pair.reviewer_id = reviewer_id
        pair.reviewer_notes = notes
        pair.confidence = confidence
        pair.reviewed_at = datetime.utcnow()

        self.db.flush()
        logger.info(f"Preference submitted for pair {pair_id}: {preference}")
        return pair

    def get_pending_pairs(self, limit: int = 10) -> List[PreferencePair]:
        """Get preference pairs awaiting human review."""
        return (
            self.db.query(PreferencePair)
            .filter(PreferencePair.preference.is_(None))
            .order_by(PreferencePair.created_at)
            .limit(limit)
            .all()
        )

    def get_training_data(
        self,
        min_confidence: float = 0.0,
        exclude_used: bool = True
    ) -> List[Dict[str, Any]]:
        """
        Get preference data formatted for reward model training.

        Args:
            min_confidence: Minimum confidence threshold
            exclude_used: Exclude pairs already used in training

        Returns:
            List of training examples
        """
        query = (
            self.db.query(PreferencePair)
            .filter(PreferencePair.preference.isnot(None))
            .filter(PreferencePair.preference != PreferenceChoice.NEITHER)
        )

        if min_confidence > 0:
            query = query.filter(PreferencePair.confidence >= min_confidence)

        if exclude_used:
            query = query.filter(PreferencePair.used_in_training.is_(None))

        pairs = query.all()

        training_data = []
        for pair in pairs:
            training_data.append({
                "id": str(pair.id),
                "prompt": pair.prompt,
                "response_a": pair.response_a,
                "response_b": pair.response_b,
                "preference": pair.preference.value,
                "confidence": pair.confidence
            })

        return training_data

    def mark_as_trained(self, pair_ids: List[UUID], batch_id: str):
        """Mark preference pairs as used in training."""
        self.db.query(PreferencePair).filter(
            PreferencePair.id.in_(pair_ids)
        ).update(
            {
                PreferencePair.used_in_training: datetime.utcnow(),
                PreferencePair.training_batch_id: batch_id
            },
            synchronize_session=False
        )
        self.db.flush()
        logger.info(f"Marked {len(pair_ids)} pairs as trained in batch {batch_id}")

    def log_feedback(
        self,
        signal_id: UUID,
        ai_output: Dict[str, Any],
        verdict: str,
        reviewer_id: Optional[UUID] = None,
        correction: Optional[Dict] = None,
        notes: Optional[str] = None
    ) -> FeedbackLog:
        """
        Log human feedback for an AI output.

        Args:
            signal_id: The signal that was analyzed
            ai_output: The AI's full output
            verdict: Human verdict (verified, rejected, etc.)
            reviewer_id: Who provided feedback
            correction: What the correct output should be
            notes: Reviewer notes

        Returns:
            Created FeedbackLog
        """
        log = FeedbackLog(
            signal_id=signal_id,
            ai_output=ai_output,
            verdict=verdict,
            reviewer_id=reviewer_id,
            correction=correction,
            notes=notes
        )
        self.db.add(log)
        self.db.flush()
        logger.info(f"Logged feedback for signal {signal_id}: {verdict}")
        return log

    def convert_feedback_to_preferences(self) -> int:
        """
        Convert feedback logs into preference pairs.
        Groups by signal and creates A/B comparisons.

        Returns:
            Number of preference pairs created
        """
        # Get feedback not yet converted
        feedback = (
            self.db.query(FeedbackLog)
            .filter(FeedbackLog.converted_to_preference.is_(None))
            .filter(FeedbackLog.correction.isnot(None))
            .all()
        )

        created = 0
        for log in feedback:
            if log.verdict == "rejected" and log.correction:
                # Create a preference pair: correction > original
                pair = self.create_preference_pair(
                    prompt=f"Signal ID: {log.signal_id}",
                    response_a=json.dumps(log.correction),  # The correct answer
                    response_b=json.dumps(log.ai_output),  # The AI's wrong answer
                    signal_id=log.signal_id
                )
                # Auto-submit preference (A is better)
                self.submit_preference(
                    pair_id=pair.id,
                    preference=PreferenceChoice.A,
                    reviewer_id=log.reviewer_id,
                    notes=f"Auto-converted from feedback: {log.notes}",
                    confidence=1.0
                )
                log.converted_to_preference = datetime.utcnow()
                log.preference_pair_id = pair.id
                created += 1

        self.db.flush()
        logger.info(f"Converted {created} feedback logs to preference pairs")
        return created

    def get_statistics(self) -> Dict[str, Any]:
        """Get statistics about preference data."""
        total_pairs = self.db.query(PreferencePair).count()
        reviewed_pairs = self.db.query(PreferencePair).filter(
            PreferencePair.preference.isnot(None)
        ).count()
        pending_pairs = total_pairs - reviewed_pairs
        trained_pairs = self.db.query(PreferencePair).filter(
            PreferencePair.used_in_training.isnot(None)
        ).count()

        # Preference distribution
        pref_a = self.db.query(PreferencePair).filter(
            PreferencePair.preference == PreferenceChoice.A
        ).count()
        pref_b = self.db.query(PreferencePair).filter(
            PreferencePair.preference == PreferenceChoice.B
        ).count()
        pref_equal = self.db.query(PreferencePair).filter(
            PreferencePair.preference == PreferenceChoice.EQUAL
        ).count()

        total_feedback = self.db.query(FeedbackLog).count()

        return {
            "total_pairs": total_pairs,
            "reviewed_pairs": reviewed_pairs,
            "pending_pairs": pending_pairs,
            "trained_pairs": trained_pairs,
            "available_for_training": reviewed_pairs - trained_pairs,
            "preference_distribution": {
                "A": pref_a,
                "B": pref_b,
                "Equal": pref_equal
            },
            "total_feedback_logs": total_feedback
        }

    def export_training_data(self, output_path: str, format: str = "json") -> str:
        """
        Export training data to file.

        Args:
            output_path: Where to save
            format: "json" or "jsonl"

        Returns:
            Path to exported file
        """
        data = self.get_training_data(exclude_used=False)

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)

        if format == "jsonl":
            with open(output, "w") as f:
                for item in data:
                    f.write(json.dumps(item) + "\n")
        else:
            with open(output, "w") as f:
                json.dump(data, f, indent=2)

        logger.info(f"Exported {len(data)} preference pairs to {output}")
        return str(output)
