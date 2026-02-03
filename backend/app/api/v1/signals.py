from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from typing import List
from uuid import UUID
from app.database import get_db, SessionLocal
from app.models.schema import Signal, User
from app.models.schemas_api import (
    SignalResponse, SignalUpdate, FilterOptionsResponse,
    MapDataResponse, MapMarker, HeatmapPoint, ScraperStatusResponse,
    AIAnalysisRequest, AIAnalysisResponse, AIHealthResponse
)
from app.services.epidemic_signal_harvester import EpidemicSignalHarvester
from app.services.ai_client import AIClient
from app.auth import get_current_user
from app.main import get_all_collector_statuses, poll_single_source, poll_all_sources

router = APIRouter()

@router.get("/", response_model=List[SignalResponse])
def get_signals(
    status: str = None,
    disease: str = None,
    location: str = None,
    needs_human_review: bool = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(Signal)
    if status:
        query = query.filter(Signal.triage_status == status)
    if disease:
        query = query.filter(Signal.disease == disease)
    if location:
        # Match either country or location field
        query = query.filter(
            (Signal.country == location) | (Signal.location == location)
        )
    if needs_human_review is not None:
        query = query.filter(Signal.needs_human_review == needs_human_review)
    return query.order_by(Signal.priority_score.desc()).all()

@router.get("/filters", response_model=FilterOptionsResponse)
def get_filter_options(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Get distinct values for disease and location filters"""

    # Get distinct diseases
    diseases = db.query(Signal.disease)\
        .distinct()\
        .order_by(Signal.disease)\
        .all()

    # Get distinct countries and locations, combine them
    countries = db.query(Signal.country).distinct().all()
    locations = db.query(Signal.location)\
        .filter(Signal.location.isnot(None))\
        .distinct()\
        .all()

    all_locations = list(set(
        [c[0] for c in countries] + [l[0] for l in locations]
    ))
    all_locations.sort()

    return {
        "diseases": [d[0] for d in diseases],
        "locations": all_locations
    }

@router.get("/map-data", response_model=MapDataResponse)
def get_map_data(
    status: str = None,
    min_priority: float = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get optimized map data for visualization.

    Returns signals with coordinates as markers and heatmap points.
    Only returns signals that have been successfully geocoded.

    Args:
        status: Optional filter by triage_status
        min_priority: Optional minimum priority score
        db: Database session

    Returns:
        MapDataResponse with markers and heatmap_points arrays
    """
    # Query signals with coordinates
    query = db.query(Signal).filter(
        Signal.latitude.isnot(None),
        Signal.longitude.isnot(None)
    )

    # Apply filters
    if status:
        query = query.filter(Signal.triage_status == status)
    if min_priority is not None:
        query = query.filter(Signal.priority_score >= min_priority)

    signals = query.all()

    # Build markers
    markers = [
        MapMarker(
            id=str(signal.id),
            latitude=float(signal.latitude),
            longitude=float(signal.longitude),
            priority_score=float(signal.priority_score) if signal.priority_score else 0.0,
            disease=signal.disease,
            country=signal.country,
            location=signal.location,
            cases=signal.cases,
            deaths=signal.deaths,
            triage_status=signal.triage_status,
            date_reported=signal.date_reported,
            source=signal.source or "WHO Beacon"
        )
        for signal in signals
    ]

    # Build heatmap points (normalized intensity 0-1)
    heatmap_points = [
        HeatmapPoint(
            latitude=float(signal.latitude),
            longitude=float(signal.longitude),
            intensity=min(1.0, float(signal.priority_score or 0.0) / 100.0)
        )
        for signal in signals
    ]

    return MapDataResponse(
        markers=markers,
        heatmap_points=heatmap_points,
        total_signals=len(signals)
    )

@router.get("/scraper-status", response_model=ScraperStatusResponse)
def get_scraper_status(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Get current scraper status for WHO Beacon (backward compatibility)"""
    collector = EpidemicSignalHarvester(db)
    status = collector.get_status()

    return ScraperStatusResponse(
        is_active=status['is_active'],
        last_sync_at=status.get('last_sync_at'),
        last_sync_error=status.get('last_sync_error'),
        last_sync_count=status.get('last_sync_count', 0),
        next_allowed_sync_at=status.get('next_allowed_sync_at'),
        can_sync_now=status.get('can_sync_now', False)
    )


@router.get("/collectors/status")
def get_all_scrapers_status(current_user: User = Depends(get_current_user)):
    """
    Get status for all registered data collectors.

    Returns status for WHO Beacon, ProMED, WHO DON, ECDC, and CDC NNDSS collectors.
    """
    return {
        "collectors": get_all_collector_statuses()
    }


async def _run_beacon_poll_background():
    """Background task with its own DB session to avoid session lifecycle issues."""
    db = SessionLocal()
    try:
        collector = EpidemicSignalHarvester(db)
        # force=True bypasses rate limit for manual polling
        await collector.fetch_and_process(force=True)
    finally:
        db.close()


@router.post("/poll-beacon")
async def poll_beacon(background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Manually trigger a Beacon poll in the background (backward compatibility)"""
    # Use request session only for status check
    collector = EpidemicSignalHarvester(db)
    status = collector.get_status()

    if status['is_active']:
        raise HTTPException(status_code=409, detail="Sync already in progress")

    # Background task uses its own session
    background_tasks.add_task(_run_beacon_poll_background)
    return {
        "message": "Beacon sync started in background",
        "status": "started"
    }


@router.post("/collectors/poll/{source_name}")
async def poll_source(source_name: str, current_user: User = Depends(get_current_user)):
    """
    Manually trigger a poll for a specific data source.

    Args:
        source_name: The source to poll (e.g., "WHO Beacon", "ProMED-mail", "WHO DON", "ECDC", "CDC NNDSS")
    """
    result = await poll_single_source(source_name)

    if "error" in result:
        if "already in progress" in result["error"]:
            raise HTTPException(status_code=409, detail=result["error"])
        elif "Unknown source" in result["error"]:
            raise HTTPException(status_code=404, detail=result["error"])
        else:
            raise HTTPException(status_code=500, detail=result["error"])

    return result


@router.post("/collectors/poll-all")
async def poll_all(current_user: User = Depends(get_current_user)):
    """
    Manually trigger a poll for all enabled data sources.

    Returns results for each collector.
    """
    results = await poll_all_sources()
    return {
        "message": "Poll completed for all enabled sources",
        "results": results
    }

@router.get("/{signal_id}", response_model=SignalResponse)
def get_signal(signal_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    signal = db.query(Signal).filter(Signal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    return signal

@router.post("/{signal_id}/triage")
def triage_signal(signal_id: UUID, update: SignalUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    signal = db.query(Signal).filter(Signal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")

    if update.triage_status:
        signal.triage_status = update.triage_status
    if update.triage_notes:
        signal.triage_notes = update.triage_notes
    if update.rejection_reason:
        signal.rejection_reason = update.rejection_reason
    if update.current_status:
        signal.current_status = update.current_status

    db.commit()
    return {"message": f"Signal {signal_id} triaged successfully"}

@router.post("/{signal_id}/analyze", response_model=AIAnalysisResponse)
async def analyze_signal(
    signal_id: UUID,
    request: AIAnalysisRequest = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Trigger AI analysis for a signal.

    Args:
        signal_id: The signal to analyze
        request: Optional analysis parameters (defaults to triage)
    """
    signal = db.query(Signal).filter(Signal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")

    if not AIClient.is_available():
        raise HTTPException(
            status_code=503,
            detail="AI service temporarily unavailable"
        )

    task = request.task if request else "triage"
    client = AIClient(db)
    result = await client.analyze_signal(signal, task=task)

    # Always commit to persist any error state recorded on the signal
    db.commit()

    if result is None:
        raise HTTPException(
            status_code=500,
            detail=f"AI analysis failed: {signal.ai_processing_error or 'Unknown error'}"
        )

    return AIAnalysisResponse(
        signal_id=signal.id,
        priority_score=result.get("priority_score"),
        classification=result.get("classification"),
        summary=result.get("summary"),
        suggested_actions=result.get("suggested_actions"),
        confidence=result.get("confidence"),
        rra_data=result.get("rra_data"),
        processed_at=signal.ai_last_processed_at
    )

@router.get("/ai/health", response_model=AIHealthResponse)
async def ai_health_check(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Check AI service health status."""
    client = AIClient(db)
    health = await client.health_check()
    return AIHealthResponse(**health)


@router.post("/ai/batch-analyze")
async def batch_analyze_signals(
    background_tasks: BackgroundTasks,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Trigger AI analysis for all unanalyzed signals.
    Runs in background to avoid timeout.

    Args:
        limit: Maximum number of signals to analyze (default 50)

    Returns:
        Count of signals queued for analysis
    """
    if current_user.role not in ["Admin", "Director"]:
        raise HTTPException(status_code=403, detail="Admin or Director only")

    if not AIClient.is_available():
        raise HTTPException(
            status_code=503,
            detail="AI service temporarily unavailable"
        )

    # Find signals without AI analysis
    unanalyzed = db.query(Signal).filter(
        Signal.ai_last_processed_at.is_(None),
        Signal.ai_processing_error.is_(None)
    ).limit(limit).all()

    signal_ids = [s.id for s in unanalyzed]

    async def analyze_batch():
        batch_db = SessionLocal()
        try:
            client = AIClient(batch_db)
            for signal_id in signal_ids:
                signal = batch_db.query(Signal).filter(Signal.id == signal_id).first()
                if signal:
                    await client.analyze_signal(signal, task="triage")
                    # Mark as completed
                    signal.ai_analysis_status = "completed"
                    batch_db.commit()
        finally:
            batch_db.close()

    background_tasks.add_task(analyze_batch)

    return {
        "message": f"Queued {len(signal_ids)} signals for AI analysis",
        "signal_count": len(signal_ids)
    }


# ============ AI Review Endpoints ============

@router.get("/ai/recent-results")
def get_recent_ai_results(
    limit: int = 10,
    status: str = None,
    criticality: str = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get the most recent AI analysis results for review.
    
    Args:
        limit: Number of results to return (default 10)
        status: Filter by ai_analysis_status (completed, needs_review, pending, failed)
        criticality: Filter by risk score range (critical, high, medium, low)
    
    Returns:
        List of signals with AI analysis data
    """
    from sqlalchemy import and_
    
    query = db.query(Signal).filter(Signal.ai_last_processed_at.isnot(None))
    
    if status:
        query = query.filter(Signal.ai_analysis_status == status)
    
    # Filter by criticality (risk score ranges)
    if criticality == "critical":
        query = query.filter(and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score >= 90))
    elif criticality == "high":
        query = query.filter(and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score >= 70, Signal.ai_risk_score < 90))
    elif criticality == "medium":
        query = query.filter(and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score >= 50, Signal.ai_risk_score < 70))
    elif criticality == "low":
        query = query.filter(and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score < 50))
    
    signals = query.order_by(Signal.ai_last_processed_at.desc()).limit(limit).all()
    
    results = []
    for s in signals:
        results.append({
            "id": str(s.id),
            "disease": s.disease,
            "country": s.country,
            "location": s.location,
            "cases": s.cases,
            "deaths": s.deaths,
            "description": s.description,  # Original signal text
            "ai_summary": s.ai_summary,
            "ai_risk_score": s.ai_risk_score,
            "ai_confidence": float(s.ai_confidence) if s.ai_confidence else None,
            "ai_classification": s.ai_classification,
            "ai_suggested_actions": s.ai_suggested_actions,
            "ai_disease_progression": s.ai_disease_progression,
            "ai_recommendations": s.ai_recommendations,
            "ai_risk_factors": s.ai_risk_factors,
            "ai_analysis_status": s.ai_analysis_status or "pending",
            "ai_review_notes": s.ai_review_notes,
            "ai_last_processed_at": s.ai_last_processed_at.isoformat() if s.ai_last_processed_at else None,
            "ai_processing_error": s.ai_processing_error,
            "priority_score": float(s.priority_score) if s.priority_score else None,
            "date_reported": s.date_reported.isoformat() if s.date_reported else None,
            # IHR Annex 2 threshold flags
            "ihr_critical": s.ihr_critical,
            "ihr_yes_count": s.ihr_yes_count,
        })

    return {
        "count": len(results),
        "results": results
    }


@router.post("/ai/review/{signal_id}")
def review_ai_analysis(
    signal_id: UUID,
    status: str,
    notes: str = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Update the review status of an AI analysis.
    
    Args:
        signal_id: Signal to review
        status: New status - 'completed', 'needs_review', 'pending', 'failed'
        notes: Optional review notes
    
    Returns:
        Updated signal info
    """
    valid_statuses = ['completed', 'needs_review', 'pending', 'failed']
    if status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {valid_statuses}")
    
    signal = db.query(Signal).filter(Signal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    
    signal.ai_analysis_status = status
    if notes:
        signal.ai_review_notes = notes
    
    db.commit()
    
    return {
        "message": f"AI analysis status updated to '{status}'",
        "signal_id": str(signal_id),
        "ai_analysis_status": status,
        "ai_review_notes": notes
    }


@router.post("/ai/send-to-triage/{signal_id}")
def send_to_triage(
    signal_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Flag a signal for human expert review.
    This moves the signal from AI Review to the Expert Queue (Triage).
    
    Args:
        signal_id: Signal to send to triage
    
    Returns:
        Updated signal info
    """
    signal = db.query(Signal).filter(Signal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    
    # Set the flag for human review
    signal.needs_human_review = True
    signal.ai_analysis_status = "needs_review"  # Also update analysis status
    
    db.commit()
    
    return {
        "message": "Signal sent to Expert Queue for human review",
        "signal_id": str(signal_id),
        "needs_human_review": True,
        "ai_analysis_status": "needs_review"
    }


@router.post("/ai/reanalyze/{signal_id}")
async def reanalyze_signal(
    signal_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Trigger re-analysis of a signal by the AI.
    Useful when the analyst marks a signal as 'needs_review'.
    
    Args:
        signal_id: Signal to re-analyze
    
    Returns:
        New AI analysis result
    """
    signal = db.query(Signal).filter(Signal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    
    if not AIClient.is_available():
        raise HTTPException(status_code=503, detail="AI service temporarily unavailable")
    
    # Clear previous analysis
    signal.ai_analysis_status = "pending"
    signal.ai_processing_error = None
    db.commit()
    
    # Run new analysis
    client = AIClient(db)
    result = await client.analyze_signal(signal, task="triage")
    
    if result:
        signal.ai_analysis_status = "completed"
    else:
        signal.ai_analysis_status = "failed"
    
    db.commit()
    
    return {
        "message": "Re-analysis completed",
        "signal_id": str(signal_id),
        "ai_analysis_status": signal.ai_analysis_status,
        "ai_summary": signal.ai_summary,
        "ai_risk_score": signal.ai_risk_score,
        "ai_classification": signal.ai_classification,
        "ai_confidence": float(signal.ai_confidence) if signal.ai_confidence else None,
        "ai_suggested_actions": signal.ai_suggested_actions,
        "ai_processing_error": signal.ai_processing_error
    }


@router.get("/ai/stats")
def get_ai_analysis_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get statistics about AI analysis status across all signals.
    Includes criticality breakdown by priority score and classification.
    """
    from sqlalchemy import func, and_
    
    total = db.query(Signal).count()
    processed = db.query(Signal).filter(Signal.ai_last_processed_at.isnot(None)).count()
    pending = db.query(Signal).filter(Signal.ai_analysis_status == "pending").count()
    completed = db.query(Signal).filter(Signal.ai_analysis_status == "completed").count()
    needs_review = db.query(Signal).filter(Signal.ai_analysis_status == "needs_review").count()
    failed = db.query(Signal).filter(Signal.ai_analysis_status == "failed").count()
    
    # Average confidence for completed analyses
    avg_confidence = db.query(func.avg(Signal.ai_confidence)).filter(
        Signal.ai_confidence.isnot(None)
    ).scalar()
    
    # Criticality breakdown by priority score ranges
    # Critical: 90-100, High: 70-89, Medium: 50-69, Low: 0-49
    critical = db.query(Signal).filter(
        and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score >= 90)
    ).count()
    high = db.query(Signal).filter(
        and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score >= 70, Signal.ai_risk_score < 90)
    ).count()
    medium = db.query(Signal).filter(
        and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score >= 50, Signal.ai_risk_score < 70)
    ).count()
    low = db.query(Signal).filter(
        and_(Signal.ai_risk_score.isnot(None), Signal.ai_risk_score < 50)
    ).count()
    
    # Breakdown by classification category
    classification_counts = {}
    for row in db.query(Signal.ai_classification, func.count(Signal.id)).filter(
        Signal.ai_classification.isnot(None)
    ).group_by(Signal.ai_classification).all():
        classification_counts[row[0] or "unknown"] = row[1]

    # Count IHR critical signals (2+ Yes answers in ai_risk_factors)
    # Since ihr_critical is a computed property, we need to check in Python
    ihr_critical_count = 0
    signals_with_ihr = db.query(Signal).filter(Signal.ai_risk_factors.isnot(None)).all()
    for s in signals_with_ihr:
        if s.ihr_critical:
            ihr_critical_count += 1

    return {
        "total_signals": total,
        "ai_processed": processed,
        "unprocessed": total - processed,
        "by_status": {
            "pending": pending,
            "completed": completed,
            "needs_review": needs_review,
            "failed": failed
        },
        "by_criticality": {
            "critical": critical,  # 90-100
            "high": high,          # 70-89
            "medium": medium,      # 50-69
            "low": low             # 0-49
        },
        "by_classification": classification_counts,
        "average_confidence": round(float(avg_confidence), 2) if avg_confidence else None,
        "ihr_critical_count": ihr_critical_count  # IHR Annex 2 threshold met (2+ Yes)
    }


@router.post("/ai/backfill-cases-deaths")
def backfill_cases_deaths(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Backfill missing cases/deaths data by extracting from signal descriptions.
    This uses regex patterns to extract numbers from text descriptions.
    """
    from app.services.ai_client import extract_cases_deaths_from_text
    from sqlalchemy import or_
    
    # Find signals with descriptions but missing cases or deaths
    signals = db.query(Signal).filter(
        Signal.description.isnot(None),
        Signal.description != "",
        or_(
            Signal.cases.is_(None),
            Signal.cases == 0,
            Signal.deaths.is_(None),
            Signal.deaths == 0
        )
    ).all()
    
    updated_count = 0
    results = []
    
    for signal in signals:
        cases, deaths = extract_cases_deaths_from_text(signal.description)
        updated = False
        
        if cases and (not signal.cases or signal.cases == 0):
            signal.cases = cases
            updated = True
        
        if deaths and (not signal.deaths or signal.deaths == 0):
            signal.deaths = deaths
            updated = True
        
        if updated:
            db.add(signal)
            updated_count += 1
            results.append({
                "signal_id": str(signal.id),
                "disease": signal.disease,
                "cases": cases,
                "deaths": deaths
            })
    
    db.commit()
    
    return {
        "message": f"Backfilled {updated_count} signals with extracted cases/deaths",
        "updated_count": updated_count,
        "total_checked": len(signals),
        "results": results[:20]  # Return first 20 for review
    }
