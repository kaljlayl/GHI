from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List
from pydantic import BaseModel
from datetime import datetime, timezone
from app.database import get_db, SessionLocal
from app.models.schema import Assessment, Signal, Escalation, User, AuditLog
from app.models.schemas_api import AssessmentResponse, AssessmentCreate, AssessmentUpdate
from app.auth import get_current_user, get_optional_current_user
from app.services import notification_service
from app.services.ai_client import AIClient

router = APIRouter()

@router.post("/", response_model=AssessmentResponse)
def create_assessment(
    assessment: AssessmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new assessment. Requires authentication (Senior Analyst, Director, Admin)."""
    # Check role permissions
    if current_user.role not in ["Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions. Required: Senior Analyst, Director, or Admin")

    # Verify signal exists
    signal = db.query(Signal).filter(Signal.id == assessment.signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")

    # Auto-populate assigned_to from current user if not provided
    assessment_data = assessment.model_dump()
    if not assessment_data.get('assigned_to'):
        assessment_data['assigned_to'] = current_user.id

    db_assessment = Assessment(**assessment_data)
    db.add(db_assessment)
    db.commit()
    db.refresh(db_assessment)
    return db_assessment

@router.get("/{assessment_id}", response_model=AssessmentResponse)
def get_assessment(assessment_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    assessment = db.query(Assessment).filter(Assessment.id == assessment_id).first()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return assessment

@router.patch("/{assessment_id}", response_model=AssessmentResponse)
def update_assessment(
    assessment_id: str,
    update: AssessmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Update an assessment. Requires authentication (Analyst, Senior Analyst, Director, Admin)."""
    # Check role permissions
    if current_user.role not in ["Analyst", "Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    db_assessment = db.query(Assessment).filter(Assessment.id == assessment_id).first()
    if not db_assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    update_data = update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_assessment, key, value)

    db.commit()
    db.refresh(db_assessment)
    return db_assessment

class CompleteAssessmentRequest(BaseModel):
    outcome: str  # 'archive' or 'escalate'
    justification: str

@router.post("/{assessment_id}/complete", response_model=AssessmentResponse)
async def complete_assessment(
    assessment_id: str,
    request: CompleteAssessmentRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Complete an assessment and optionally escalate to director. Requires authentication (Analyst, Senior Analyst, Director, Admin)."""
    # Check role permissions
    if current_user.role not in ["Analyst", "Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    # Get assessment
    db_assessment = db.query(Assessment).filter(Assessment.id == assessment_id).first()
    if not db_assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    # Get associated signal
    signal = db.query(Signal).filter(Signal.id == db_assessment.signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")

    # Update assessment status
    db_assessment.status = "Completed"
    db_assessment.outcome_decision = request.outcome
    db_assessment.outcome_justification = request.justification
    db_assessment.completed_at = datetime.now(timezone.utc)

    # Handle escalation
    if request.outcome == "escalate":
        # Determine priority based on signal priority score
        priority = "Medium"
        if signal.priority_score and signal.priority_score >= 85:
            priority = "Critical"
        elif signal.priority_score and signal.priority_score >= 70:
            priority = "High"

        # Create escalation
        escalation = Escalation(
            signal_id=signal.id,
            assessment_id=db_assessment.id,
            escalation_level="Director",
            priority=priority,
            escalation_reason=request.justification,
            recommended_actions=[],
            director_status="Pending Review",
            escalated_by=db_assessment.assigned_to,
            escalated_at=datetime.now(timezone.utc)
        )
        db.add(escalation)
        db.flush()  # Ensure escalation has an ID

        # Notify directors of new escalation
        notification_service.notify_escalation_created(escalation, db)

        # Update signal status
        signal.current_status = "Escalated"
    elif request.outcome == "archive":
        # Archive signal
        signal.current_status = "Archived"

    # Add audit log entry
    audit_entry = AuditLog(
        action_type="ASSESSMENT_COMPLETED",
        entity_type="Assessment",
        entity_id=db_assessment.id,
        user_id=current_user.id,
        description=f"Assessment completed with outcome: {request.outcome}",
        timestamp=datetime.now(timezone.utc)
    )
    db.add(audit_entry)

    # Queue AI feedback for training
    # Note: Background tasks run after the response is sent, so the request-scoped
    # db session will be closed. We need to create a new session inside the task.
    human_verdict = "verified" if request.outcome == "escalate" else "rejected"
    signal_id_for_feedback = signal.id
    justification_for_feedback = request.justification

    async def send_feedback():
        # Create new session for background task (request session will be closed)
        bg_db = SessionLocal()
        try:
            client = AIClient(bg_db)
            await client.train_on_feedback(
                signal_id=signal_id_for_feedback,
                human_verdict=human_verdict,
                notes=justification_for_feedback
            )
        finally:
            bg_db.close()

    background_tasks.add_task(send_feedback)

    db.commit()
    db.refresh(db_assessment)
    return db_assessment

@router.get("/archived/list", response_model=List[AssessmentResponse])
def get_archived_assessments(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    skip: int = 0,
    limit: int = 50
):
    """Get archived assessments. Requires authentication."""
    # Query archived assessments (where associated signal has status 'Archived')
    archived = db.query(Assessment).join(Signal).filter(
        Signal.current_status == "Archived"
    ).order_by(Assessment.completed_at.desc()).offset(skip).limit(limit).all()
    return archived

@router.post("/{assessment_id}/reopen", response_model=AssessmentResponse)
def reopen_archived_assessment(
    assessment_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Reopen an archived assessment for re-assessment. Requires authentication."""
    # Check role permissions
    if current_user.role not in ["Analyst", "Senior Analyst", "Director", "Admin"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    db_assessment = db.query(Assessment).filter(Assessment.id == assessment_id).first()
    if not db_assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    # Verify it's actually archived
    signal = db.query(Signal).filter(Signal.id == db_assessment.signal_id).first()
    if not signal or signal.current_status != "Archived":
        raise HTTPException(status_code=400, detail="Assessment is not archived")

    # Reset status to allow re-assessment
    db_assessment.status = "In Progress"
    db_assessment.outcome_decision = None
    db_assessment.outcome_justification = None
    db_assessment.completed_at = None

    # Reset signal status
    signal.current_status = "Pending Assessment"

    db.commit()
    db.refresh(db_assessment)
    return db_assessment
