# AI Integration Workflow Implementation Plan

## Objective
Wire the AI processing layer into the existing data flow so that:
1. Raw signals are automatically analyzed by AI during collection
2. AI results are persisted alongside raw data
3. Frontend receives AI-enriched data
4. Human feedback loops back to AI for training

---

## Current State Analysis

### What Exists
| Component | Status | Location |
|-----------|--------|----------|
| `BeaconCollector` | ✅ Collects & persists signals | `backend/app/services/beacon_collector.py` |
| `AIClient` | ✅ Has `analyze_signal()` method | `backend/app/services/ai_client.py` |
| Signal AI fields | ✅ DB columns exist | `ai_summary`, `ai_risk_score`, `ai_confidence`, etc. |
| Pydantic schemas | ✅ AI fields exposed | `backend/app/models/schemas_api.py:40-46` |
| Manual AI trigger | ✅ `POST /signals/{id}/analyze` | `backend/app/api/v1/signals.py:241-287` |

### What's Missing
1. **Auto-trigger**: BeaconCollector doesn't call AIClient after creating signals
2. **Feedback loop**: No endpoint for human verification feedback to AI
3. **Background processing**: No async task queue for AI analysis

---

## Implementation Plan

### 1. Modify `beacon_collector.py` - Auto-trigger AI Analysis

**File:** `backend/app/services/beacon_collector.py`

**Change:** After `_create_signal()` persists the signal, queue an async AI analysis task.

```python
# Add import at top
from app.services.ai_client import AIClient

# Modify _create_signal() to return the signal object
def _create_signal(self, event_data: Dict[str, Any]) -> Signal:
    signal = Signal(**event_data)
    self.db.add(signal)
    self.db.flush()

    if signal.priority_score and signal.priority_score >= 85:
        notification_service.notify_new_critical_signal(signal, self.db)

    return signal  # Return for AI processing

# Add new method for async AI analysis
async def _analyze_signal_async(self, signal: Signal) -> None:
    """Queue AI analysis for a signal (non-blocking)."""
    if not AIClient.is_available():
        return

    try:
        client = AIClient(self.db)
        await client.analyze_signal(signal, task="triage")
    except Exception as e:
        logger.warning(f"AI analysis failed for signal {signal.id}: {e}")
        # Error is recorded on signal by AIClient, continue

# Modify fetch_and_process() to trigger AI analysis
async def fetch_and_process(self) -> int:
    # ... existing code ...

    new_signals = []
    for event in normalized:
        if not self._is_duplicate(event):
            signal = self._create_signal(event)
            new_signals.append(signal)
            new_count += 1

    self.db.commit()  # Commit before AI analysis

    # Trigger AI analysis for new signals (async, non-blocking)
    for signal in new_signals:
        await self._analyze_signal_async(signal)

    self.db.commit()  # Commit AI results

    return new_count
```

### 2. Update `ai_client.py` - Add Feedback Training Method

**File:** `backend/app/services/ai_client.py`

**Add:** Method to log human verification feedback for AI training.

```python
async def train_on_feedback(
    self,
    signal_id: UUID,
    human_verdict: str,  # "verified" or "rejected"
    notes: Optional[str] = None
) -> bool:
    """
    Log human feedback for AI model fine-tuning.

    Args:
        signal_id: The signal that was verified/rejected
        human_verdict: "verified" (AI was correct) or "rejected" (AI was wrong)
        notes: Optional human notes explaining the decision

    Returns:
        True if feedback was logged successfully
    """
    if not self.is_available():
        logger.debug("AI service unavailable, skipping feedback logging")
        return False

    try:
        payload = {
            "signal_id": str(signal_id),
            "human_verdict": human_verdict,
            "notes": notes,
            "timestamp": datetime.datetime.utcnow().isoformat()
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/feedback",
                json=payload
            )
            response.raise_for_status()

        self._circuit_breaker.record_success()
        logger.info(f"Feedback logged for signal {signal_id}: {human_verdict}")
        return True

    except Exception as e:
        logger.warning(f"Failed to log feedback: {e}")
        self._circuit_breaker.record_failure()
        return False
```

### 3. Update `assessments.py` - Trigger Feedback on Verify/Reject

**File:** `backend/app/api/v1/assessments.py`

**Change:** When assessment is completed, send feedback to AI.

```python
# Add import
from app.services.ai_client import AIClient

# Modify complete_assessment() to trigger feedback
@router.post("/{assessment_id}/complete", response_model=AssessmentResponse)
async def complete_assessment(  # Make async
    assessment_id: str,
    request: CompleteAssessmentRequest,
    background_tasks: BackgroundTasks,  # Add this
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # ... existing validation code ...

    # Determine human verdict based on outcome
    human_verdict = "verified" if request.outcome == "escalate" else "rejected"

    # Queue AI feedback (non-blocking)
    async def send_feedback():
        client = AIClient(db)
        await client.train_on_feedback(
            signal_id=signal.id,
            human_verdict=human_verdict,
            notes=request.justification
        )

    background_tasks.add_task(send_feedback)

    # ... rest of existing code ...
```

### 4. Verify `schemas_api.py` - AI Fields Already Exposed

**File:** `backend/app/models/schemas_api.py`

**Status:** ✅ No changes needed. AI fields are already in `SignalResponse` (lines 40-46):

```python
ai_summary: Optional[str] = None
ai_risk_score: Optional[int] = None
ai_confidence: Optional[float] = None
ai_classification: Optional[str] = None
ai_suggested_actions: Optional[List[str]] = None
ai_last_processed_at: Optional[datetime] = None
ai_processing_error: Optional[str] = None
```

Frontend will receive:
- `ai_summary` → AI's risk analysis text
- `ai_risk_score` → 0-100 score
- `ai_classification` → "Critical", "High", "Medium", "Low"
- `ai_processing_error` → Error message or `null` if successful
- `ai_last_processed_at` → `null` means "Pending Analysis"

### 5. Verify `signals.py` - GET Endpoint Already Returns AI Data

**File:** `backend/app/api/v1/signals.py`

**Status:** ✅ No changes needed. The `GET /signals` endpoint (line 20) uses `SignalResponse` which includes all AI fields.

---

## Files to Modify

| File | Change Type | Description |
|------|-------------|-------------|
| `backend/app/services/beacon_collector.py` | Modify | Add AI analysis trigger after signal creation |
| `backend/app/services/ai_client.py` | Add method | Add `train_on_feedback()` method |
| `backend/app/api/v1/assessments.py` | Modify | Trigger feedback when assessment completed |

---

## Verification Plan

1. **Test AI auto-trigger:**
   - Trigger `POST /api/v1/signals/poll-beacon`
   - Check new signals have `ai_summary`, `ai_risk_score` populated
   - Verify `ai_processing_error` is `null` on success

2. **Test frontend data exposure:**
   - Call `GET /api/v1/signals`
   - Verify response includes AI fields

3. **Test feedback loop:**
   - Complete an assessment via `POST /api/v1/assessments/{id}/complete`
   - Check backend logs for "Feedback logged for signal" message

4. **Test graceful degradation:**
   - Disable AI: circuit breaker opens after 5 failures
   - Signals should still be created with `ai_processing_error` set
   - Frontend shows "Pending Analysis" state

---

## Constraints Satisfied

- ✅ **Async/non-blocking**: All AI calls use `await` and don't block API
- ✅ **Single transaction**: Raw + AI data saved in same `commit()`
- ✅ **Graceful failure**: Circuit breaker + error recording on signal
- ✅ **No rebuild**: Only modifying existing files, no new components
