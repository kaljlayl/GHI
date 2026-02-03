from sqlalchemy import Column, String, Integer, Numeric, Boolean, DateTime, Date, ForeignKey, Text, JSON, UUID, Index
from sqlalchemy.orm import relationship
import uuid
import datetime
from app.database import Base

class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        Index('idx_signals_coords', 'latitude', 'longitude'),
        Index('idx_signals_source', 'source'),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    beacon_event_id = Column(String(255), unique=True)
    source_url = Column(Text, nullable=False)
    raw_data = Column(JSON, nullable=False)

    # Multi-Source Tracking
    source = Column(String(50), nullable=False, default='WHO Beacon', index=True)

    disease = Column(String(255), nullable=False)
    country = Column(String(100), nullable=False)
    location = Column(String(255))
    
    date_reported = Column(Date, nullable=False)
    date_onset = Column(Date)
    cases = Column(Integer, default=0)
    deaths = Column(Integer, default=0)
    case_fatality_rate = Column(Numeric(5, 2))
    
    description = Column(Text)
    outbreak_status = Column(String(50))
    
    triage_status = Column(String(50), default="Pending Triage")
    triaged_by = Column(UUID(as_uuid=True))
    triaged_at = Column(DateTime(timezone=True))
    triage_notes = Column(Text)
    rejection_reason = Column(Text)
    
    priority_score = Column(Numeric(5, 2))
    gcc_relevant = Column(Boolean, default=False)
    saudi_risk_level = Column(String(20))
    
    current_status = Column(String(50), default="New")
    
    # Geocoding columns
    latitude = Column(Numeric(10, 7))
    longitude = Column(Numeric(10, 7))
    geocoded_at = Column(DateTime(timezone=True))
    geocode_source = Column(String(50))
    location_hash = Column(String(32), index=True)

    # AI Analysis Fields (PandIQ integration)
    ai_summary = Column(Text)  # AI-generated risk summary
    ai_risk_score = Column(Integer)  # 0-100 risk score
    ai_confidence = Column(Numeric(3, 2))  # 0.00-1.00 confidence level
    ai_classification = Column(String(50))  # "Critical", "High", "Medium", "Low"
    ai_suggested_actions = Column(JSON)  # ["action1", "action2", ...]
    ai_disease_progression = Column(JSON)  # {current_phase, expected_trend, timeline_estimate, peak_estimate}
    ai_recommendations = Column(JSON)  # {immediate_actions, short_term, monitoring_priorities, resource_needs}
    ai_risk_factors = Column(JSON)  # ["risk1", "risk2", ...]
    ai_last_processed_at = Column(DateTime(timezone=True))  # Last AI analysis timestamp
    ai_processing_error = Column(Text)  # Error message if AI analysis failed
    ai_analysis_status = Column(String(30), default="pending")  # pending, completed, needs_review, failed
    ai_review_notes = Column(Text)  # Analyst notes on AI analysis quality
    ai_model_version = Column(String(50))  # Version of the AI model used for analysis
    needs_human_review = Column(Boolean, default=False, index=True)  # Flag if signal requires human expert analysis

    created_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    last_beacon_sync = Column(DateTime(timezone=True))

    assessments = relationship("Assessment", back_populates="signal")
    escalations = relationship("Escalation", back_populates="signal")

    @property
    def ihr_critical(self) -> bool:
        """
        Check if signal meets IHR Annex 2 threshold (2+ Yes answers).

        Per WHO IHR Annex 2 decision instrument:
        - If 2+ questions answered "Yes" → Potential PHEIC
        - Must notify WHO and escalate to director

        Returns:
            True if signal has 2+ IHR questions answered Yes
        """
        if not self.ai_risk_factors:
            return False

        ihr = self.ai_risk_factors
        if not isinstance(ihr, dict):
            return False

        yes_count = sum([
            bool(ihr.get("question_1_serious_impact", {}).get("answer", False)),
            bool(ihr.get("question_2_unusual_unexpected", {}).get("answer", False)),
            bool(ihr.get("question_3_international_spread", {}).get("answer", False)),
            bool(ihr.get("question_4_travel_trade_restrictions", {}).get("answer", False))
        ])
        return yes_count >= 2

    @property
    def ihr_yes_count(self) -> int:
        """
        Count of IHR Annex 2 questions answered Yes.

        Returns:
            Number of Yes answers (0-4)
        """
        if not self.ai_risk_factors:
            return 0

        ihr = self.ai_risk_factors
        if not isinstance(ihr, dict):
            return 0

        return sum([
            bool(ihr.get("question_1_serious_impact", {}).get("answer", False)),
            bool(ihr.get("question_2_unusual_unexpected", {}).get("answer", False)),
            bool(ihr.get("question_3_international_spread", {}).get("answer", False)),
            bool(ihr.get("question_4_travel_trade_restrictions", {}).get("answer", False))
        ])

class Assessment(Base):
    __tablename__ = "assessments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    signal_id = Column(UUID(as_uuid=True), ForeignKey("signals.id", ondelete="CASCADE"), nullable=False)
    
    assessment_type = Column(String(50), nullable=False)
    
    # IHR Annex 2
    ihr_question_1 = Column(Boolean)
    ihr_question_1_notes = Column(Text)
    ihr_question_2 = Column(Boolean)
    ihr_question_2_notes = Column(Text)
    ihr_question_3 = Column(Boolean)
    ihr_question_3_notes = Column(Text)
    ihr_question_4 = Column(Boolean)
    ihr_question_4_notes = Column(Text)
    ihr_decision = Column(String(50))
    
    # RRA
    rra_hazard_assessment = Column(JSON)
    rra_exposure_assessment = Column(JSON)
    rra_context_assessment = Column(JSON)
    rra_overall_risk = Column(String(20))
    rra_confidence_level = Column(String(20))
    rra_key_uncertainties = Column(JSON)
    rra_recommendations = Column(JSON)
    
    status = Column(String(50), default="Draft")
    assigned_to = Column(UUID(as_uuid=True), nullable=False)
    reviewed_by = Column(UUID(as_uuid=True))
    
    outcome_decision = Column(String(50))
    outcome_justification = Column(Text)
    
    created_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    signal = relationship("Signal", back_populates="assessments")
    escalations = relationship("Escalation", back_populates="assessment")

class Escalation(Base):
    __tablename__ = "escalations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    signal_id = Column(UUID(as_uuid=True), ForeignKey("signals.id"), nullable=False)
    assessment_id = Column(UUID(as_uuid=True), ForeignKey("assessments.id"), nullable=False)
    
    escalation_level = Column(String(50), default="Director")
    priority = Column(String(20), nullable=False)
    escalation_reason = Column(Text, nullable=False)
    recommended_actions = Column(JSON)
    
    director_status = Column(String(50), default="Pending Review")
    director_decision = Column(Text)
    director_notes = Column(Text)
    actions_taken = Column(JSON)
    
    reviewed_by = Column(UUID(as_uuid=True))
    reviewed_at = Column(DateTime(timezone=True))
    
    escalated_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)
    escalated_by = Column(UUID(as_uuid=True), nullable=False)
    resolved_at = Column(DateTime(timezone=True))
    
    created_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    signal = relationship("Signal", back_populates="escalations")
    assessment = relationship("Assessment", back_populates="escalations")

class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String(100), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, index=True)  # Analyst, Senior Analyst, Director, Admin
    department = Column(String(100))
    position = Column(String(255))
    phone = Column(String(50))
    mobile = Column(String(50))
    password_hash = Column(String(255), nullable=False)
    mfa_enabled = Column(Boolean, default=False)
    last_login = Column(DateTime(timezone=True))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

class Notification(Base):
    __tablename__ = "notifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recipient_id = Column(UUID(as_uuid=True), nullable=False)
    notification_type = Column(String(100), nullable=False)
    title = Column(String(500), nullable=False)
    message = Column(Text, nullable=False)
    action_url = Column(Text)
    signal_id = Column(UUID(as_uuid=True), ForeignKey("signals.id"))
    assessment_id = Column(UUID(as_uuid=True), ForeignKey("assessments.id"))
    escalation_id = Column(UUID(as_uuid=True), ForeignKey("escalations.id"))
    read = Column(Boolean, default=False)
    read_at = Column(DateTime(timezone=True))
    priority = Column(String(20), default="Normal")
    created_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)

    __table_args__ = (
        Index('idx_notifications_recipient_read', 'recipient_id', 'read'),
        Index('idx_notifications_type', 'notification_type'),
    )

class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    action_type = Column(String(100), nullable=False)
    entity_type = Column(String(50))
    entity_id = Column(UUID(as_uuid=True))
    user_id = Column(UUID(as_uuid=True), index=True)
    user_role = Column(String(50))
    description = Column(Text)
    old_value = Column(JSON)
    new_value = Column(JSON)
    ip_address = Column(String)
    timestamp = Column(DateTime(timezone=True), default=datetime.datetime.utcnow, index=True)

    __table_args__ = (
        Index('idx_audit_entity', 'entity_type', 'entity_id'),
    )


class Preference(Base):
    """Preference pairs for reward model training (RLHF)."""
    __tablename__ = "preferences"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    signal_id = Column(UUID(as_uuid=True), ForeignKey("signals.id"), nullable=False)
    prompt = Column(Text, nullable=False)  # Signal context used for generation
    response_a = Column(Text, nullable=False)  # First AI response
    response_b = Column(Text, nullable=False)  # Second AI response
    preferred = Column(String(1), nullable=False)  # 'A', 'B', or 'E' (equal)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    notes = Column(Text)  # Optional analyst notes
    created_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)

    __table_args__ = (
        Index('idx_preferences_signal', 'signal_id'),
        Index('idx_preferences_user', 'user_id'),
    )


class ModelVersion(Base):
    """Tracks trained model versions and LoRA adapters."""
    __tablename__ = "model_versions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version = Column(String(50), nullable=False, unique=True)
    adapter_path = Column(String(255), nullable=False)  # Path to LoRA adapter
    base_model = Column(String(100), default="meta-llama/Llama-3.1-8B-Instruct")
    training_samples = Column(Integer, default=0)  # Number of preference pairs used
    reward_score = Column(Numeric(5, 4))  # Average reward on validation set
    is_active = Column(Boolean, default=False)  # Currently active model
    training_config = Column(JSON)  # Hyperparameters used
    created_at = Column(DateTime(timezone=True), default=datetime.datetime.utcnow)
    activated_at = Column(DateTime(timezone=True))

    __table_args__ = (
        Index('idx_model_versions_active', 'is_active'),
    )

