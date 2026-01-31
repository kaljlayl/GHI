"""FastAPI server for PandemIQ AI Service."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.inference import PandemIQModel
from app.models import AnalysisRequest, AnalysisResponse
from app.rlhf_trainer import RLHFTrainer, PreferencePair, TrainingStatus

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="PandemIQ AI Service",
    description="AI-powered pandemic intelligence with RLHF training support",
    version="2.0.0"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global instances
model = None
rlhf_trainer = None

# Thread pool for CPU-bound model inference (prevents blocking event loop)
inference_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="inference")


# === Request/Response Models ===

class RewardModelTrainRequest(BaseModel):
    preferences: List[PreferencePair]
    epochs: int = 3
    batch_size: int = 4
    learning_rate: float = 2e-5


class PPOTrainRequest(BaseModel):
    prompts: List[str]
    reward_model_path: Optional[str] = None
    epochs: int = 1
    batch_size: int = 4
    learning_rate: float = 1e-5


class ComparisonRequest(BaseModel):
    prompt: str
    adapter_name: Optional[str] = None


class ComparisonResponse(BaseModel):
    prompt: str
    response_a: str
    response_b: str


class AdapterLoadRequest(BaseModel):
    adapter_name: str


# === Lifecycle Events ===

@app.on_event("startup")
async def load_model():
    """Load the PandemIQ model on startup."""
    global model, rlhf_trainer
    try:
        logger.info("Starting model loading...")
        model = PandemIQModel()
        rlhf_trainer = RLHFTrainer(model.model, model.tokenizer)
        logger.info("Model and RLHF trainer loaded successfully!")
    except Exception as e:
        logger.error(f"Failed to load model: {e}")
        raise


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    logger.info("Shutting down PandemIQ service...")


# === Health & Info Endpoints ===

@app.get("/")
def root():
    """Root endpoint."""
    return {
        "service": "PandemIQ AI Service",
        "status": "running",
        "version": "2.0.0",
        "features": ["inference", "rlhf_training"]
    }


@app.get("/health")
def health_check():
    """Health check endpoint."""
    training_status = rlhf_trainer.get_status() if rlhf_trainer else None
    return {
        "status": "healthy",
        "model_loaded": model is not None,
        "device": model.device if model else None,
        "training_active": rlhf_trainer.is_training() if rlhf_trainer else False,
        "current_training": training_status.dict() if training_status else None
    }


@app.get("/model/info")
def model_info():
    """Get information about the loaded model."""
    if model is None:
        raise HTTPException(status_code=503, detail="Model not loaded")

    return {
        "device": model.device,
        "model_name": model.model.__class__.__name__ if model.model else None,
        "tokenizer_name": model.tokenizer.__class__.__name__ if model.tokenizer else None,
        "available_adapters": rlhf_trainer.list_adapters() if rlhf_trainer else [],
        "available_reward_models": rlhf_trainer.list_reward_models() if rlhf_trainer else []
    }


# === Inference Endpoints ===

@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_signal(request: AnalysisRequest):
    """Analyze a signal for pandemic intelligence.

    Runs CPU-bound model inference in a thread pool to prevent blocking
    the event loop and allowing concurrent request handling.
    """
    if model is None:
        logger.error("Analysis requested but model not loaded")
        raise HTTPException(
            status_code=503,
            detail="Model not loaded. Service may still be initializing."
        )

    try:
        logger.info(f"Received analysis request - Task: {request.task}")
        logger.debug(f"Request text: {request.text[:100]}...")

        # Run CPU-bound inference in thread pool to prevent blocking event loop
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            inference_executor,
            model.analyze,
            request.text,
            request.task,
            request.context
        )

        logger.info(f"Analysis complete - Priority: {result.priority_score}, "
                   f"Classification: {result.classification}")

        return result

    except Exception as e:
        logger.error(f"Analysis failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {str(e)}"
        )


# === RLHF Training Endpoints ===

@app.post("/rlhf/generate-comparison", response_model=ComparisonResponse)
async def generate_comparison(request: ComparisonRequest):
    """Generate two responses for A/B comparison."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")

    try:
        result = rlhf_trainer.generate_comparison(
            prompt=request.prompt,
            adapter_name=request.adapter_name
        )
        return ComparisonResponse(**result)
    except Exception as e:
        logger.error(f"Comparison generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/rlhf/train/reward-model", response_model=TrainingStatus)
async def train_reward_model(request: RewardModelTrainRequest):
    """Start reward model training."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")

    if rlhf_trainer.is_training():
        raise HTTPException(status_code=409, detail="Training already in progress")

    try:
        status = rlhf_trainer.start_reward_model_training(
            preferences=request.preferences,
            epochs=request.epochs,
            batch_size=request.batch_size,
            learning_rate=request.learning_rate
        )
        return status
    except Exception as e:
        logger.error(f"Failed to start reward model training: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/rlhf/train/ppo", response_model=TrainingStatus)
async def train_ppo(request: PPOTrainRequest):
    """Start PPO training."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")

    if rlhf_trainer.is_training():
        raise HTTPException(status_code=409, detail="Training already in progress")

    try:
        status = rlhf_trainer.start_ppo_training(
            prompts=request.prompts,
            reward_model_path=request.reward_model_path,
            epochs=request.epochs,
            batch_size=request.batch_size,
            learning_rate=request.learning_rate
        )
        return status
    except Exception as e:
        logger.error(f"Failed to start PPO training: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/rlhf/training/status", response_model=Optional[TrainingStatus])
async def get_training_status():
    """Get current training status."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")
    
    return rlhf_trainer.get_status()


@app.post("/rlhf/training/cancel")
async def cancel_training():
    """Cancel current training."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")

    if not rlhf_trainer.is_training():
        raise HTTPException(status_code=400, detail="No training in progress")

    success = rlhf_trainer.cancel_training()
    return {"success": success}


@app.get("/rlhf/adapters")
async def list_adapters():
    """List available LoRA adapters."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")
    
    return {"adapters": rlhf_trainer.list_adapters()}


@app.get("/rlhf/reward-models")
async def list_reward_models():
    """List available reward models."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")
    
    return {"reward_models": rlhf_trainer.list_reward_models()}


@app.post("/rlhf/adapters/load")
async def load_adapter(request: AdapterLoadRequest):
    """Load a LoRA adapter onto the model."""
    if rlhf_trainer is None:
        raise HTTPException(status_code=503, detail="RLHF trainer not initialized")

    success = rlhf_trainer.load_adapter(request.adapter_name)
    if not success:
        raise HTTPException(status_code=404, detail="Adapter not found or failed to load")

    return {"success": True, "adapter": request.adapter_name}


# === Feedback Endpoint ===

@app.post("/feedback")
async def log_feedback(
    signal_id: str,
    human_verdict: str,
    notes: Optional[str] = None
):
    """Log human feedback for training (called by GHI backend)."""
    logger.info(f"Feedback logged for signal {signal_id}: {human_verdict}")
    # Store feedback for later conversion to preference pairs
    return {"status": "logged", "signal_id": signal_id, "verdict": human_verdict}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=8001,
        reload=False,
        log_level="info"
    )

