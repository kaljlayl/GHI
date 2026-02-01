"""
RunPod Inference Server for PandIQ AI Pipeline

Dual-Model Architecture:
- Teacher (DeepSeek-R1-Distill-Llama-8B): Chain-of-Thought reasoning
- Student (Llama-3.1-8B-Instruct): Classification

Endpoints:
- POST /classify - Classification using Llama
- POST /reason - Reasoning using DeepSeek
- POST /pipeline - Full pipeline (classify -> reason)
- GET /health - Health check
"""

import os
import json
import logging
import torch
from typing import Optional, Dict, Any
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# =============================================================================
# Configuration
# =============================================================================

class ModelConfig:
    """Model configuration from environment variables."""

    # Student model (Classification)
    STUDENT_MODEL_PATH: str = os.getenv(
        "STUDENT_MODEL_PATH",
        str(Path(__file__).parent.parent.parent / "models" / "Llama-3.1-8B-Instruct")
    )
    STUDENT_MODEL_NAME: str = os.getenv("STUDENT_MODEL_NAME", "meta-llama/Llama-3.1-8B-Instruct")

    # Teacher model (Reasoning)
    TEACHER_MODEL_PATH: str = os.getenv(
        "TEACHER_MODEL_PATH",
        str(Path(__file__).parent.parent.parent / "models" / "DeepSeek-R1-Distill-Llama-8B")
    )
    TEACHER_MODEL_NAME: str = os.getenv("TEACHER_MODEL_NAME", "deepseek-ai/DeepSeek-R1-Distill-Llama-8B")

    # Quantization
    QUANTIZATION: str = os.getenv("QUANTIZATION", "4bit")  # 4bit or 8bit

    # Generation
    MAX_NEW_TOKENS: int = int(os.getenv("MAX_NEW_TOKENS", "512"))
    TEMPERATURE: float = float(os.getenv("TEMPERATURE", "0.7"))
    TOP_P: float = float(os.getenv("TOP_P", "0.9"))

    # Memory
    CUDA_MEMORY_FRACTION: float = float(os.getenv("CUDA_MEMORY_FRACTION", "0.7"))

config = ModelConfig()

# =============================================================================
# Request/Response Models
# =============================================================================

class SignalInput(BaseModel):
    """Input signal for analysis."""
    text: str = Field(..., description="Signal text to analyze")
    context: Optional[Dict[str, Any]] = Field(default=None, description="Additional context")

class ClassificationResponse(BaseModel):
    """Classification model response."""
    priority_score: int = Field(..., ge=0, le=100, description="Priority score 0-100")
    classification: str = Field(..., description="Signal classification")
    ihr_assessment: Optional[Dict[str, Any]] = Field(default=None, description="IHR Annex 2 assessment")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Model confidence")

class ReasoningResponse(BaseModel):
    """Reasoning model response."""
    reasoning: str = Field(..., description="Chain-of-thought reasoning")
    conclusion: str = Field(..., description="Final conclusion")
    recommendations: list[str] = Field(default_factory=list, description="Action recommendations")

class PipelineResponse(BaseModel):
    """Full pipeline response."""
    classification: ClassificationResponse
    reasoning: ReasoningResponse
    combined_summary: str

class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    student_model_loaded: bool
    teacher_model_loaded: bool
    gpu_available: bool
    gpu_memory_used_gb: Optional[float] = None

# =============================================================================
# Model Manager
# =============================================================================

class DualModelManager:
    """Manages both Teacher and Student models."""

    def __init__(self):
        self.student_model = None
        self.student_tokenizer = None
        self.teacher_model = None
        self.teacher_tokenizer = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        if self.device == "cuda":
            self._setup_cuda()

    def _setup_cuda(self):
        """Configure CUDA memory settings."""
        torch.cuda.set_per_process_memory_fraction(config.CUDA_MEMORY_FRACTION)
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        logger.info(f"CUDA configured with {config.CUDA_MEMORY_FRACTION*100:.0f}% memory fraction")

    def _get_quantization_config(self) -> Optional[BitsAndBytesConfig]:
        """Get quantization config based on settings."""
        if self.device != "cuda":
            return None

        if config.QUANTIZATION == "4bit":
            return BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.bfloat16,
                bnb_4bit_use_double_quant=True
            )
        elif config.QUANTIZATION == "8bit":
            return BitsAndBytesConfig(load_in_8bit=True)
        return None

    def _load_model(self, model_path: str, model_name: str):
        """Load a model with quantization."""
        # Try local path first, fall back to HuggingFace
        path = model_path if Path(model_path).exists() else model_name
        logger.info(f"Loading model from: {path}")

        quant_config = self._get_quantization_config()

        model = AutoModelForCausalLM.from_pretrained(
            path,
            quantization_config=quant_config,
            device_map="auto" if quant_config else None,
            torch_dtype=torch.bfloat16 if self.device == "cuda" else torch.float32,
            trust_remote_code=True
        )

        tokenizer = AutoTokenizer.from_pretrained(path, trust_remote_code=True)
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token

        return model, tokenizer

    def load_student_model(self):
        """Load the student (classification) model."""
        logger.info("Loading Student model (Llama-3.1-8B-Instruct)...")
        self.student_model, self.student_tokenizer = self._load_model(
            config.STUDENT_MODEL_PATH,
            config.STUDENT_MODEL_NAME
        )
        logger.info("Student model loaded successfully")

    def load_teacher_model(self):
        """Load the teacher (reasoning) model."""
        logger.info("Loading Teacher model (DeepSeek-R1-Distill)...")
        self.teacher_model, self.teacher_tokenizer = self._load_model(
            config.TEACHER_MODEL_PATH,
            config.TEACHER_MODEL_NAME
        )
        logger.info("Teacher model loaded successfully")

    def _generate(self, model, tokenizer, prompt: str, max_tokens: int = None) -> str:
        """Generate text using a model."""
        inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=3584)

        if self.device == "cuda":
            inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = model.generate(
                **inputs,
                max_new_tokens=max_tokens or config.MAX_NEW_TOKENS,
                temperature=config.TEMPERATURE,
                top_p=config.TOP_P,
                do_sample=True,
                pad_token_id=tokenizer.pad_token_id,
                eos_token_id=tokenizer.eos_token_id
            )

        return tokenizer.decode(outputs[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True)

    def classify(self, text: str, context: Optional[Dict] = None) -> Dict:
        """Run classification using the student model."""
        if not self.student_model:
            raise RuntimeError("Student model not loaded")

        prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are a Digital IHR Officer. Analyze the signal and provide a JSON response with:
- priority_score (0-100)
- classification (outbreak, emerging_pathogen, rumor, public_health_event, non_actionable)
- ihr_assessment (evaluate 4 IHR Annex 2 questions)
- confidence (0.0-1.0)
<|eot_id|><|start_header_id|>user<|end_header_id|>
SIGNAL: {text}

{f"CONTEXT: {json.dumps(context)}" if context else ""}

Respond with JSON only.
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""

        response = self._generate(self.student_model, self.student_tokenizer, prompt)
        return self._parse_classification(response)

    def reason(self, text: str, classification: Optional[Dict] = None) -> Dict:
        """Run reasoning using the teacher model."""
        if not self.teacher_model:
            raise RuntimeError("Teacher model not loaded")

        context = f"\nClassification result: {json.dumps(classification)}" if classification else ""

        prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an expert epidemiologist. Analyze this health signal using chain-of-thought reasoning.
Think step by step about:
1. What is the nature of this event?
2. What are the public health implications?
3. What actions should be taken?
<|eot_id|><|start_header_id|>user<|end_header_id|>
SIGNAL: {text}
{context}

Provide detailed reasoning followed by recommendations.
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
<think>
"""

        response = self._generate(self.teacher_model, self.teacher_tokenizer, prompt, max_tokens=1024)
        return self._parse_reasoning(response)

    def _parse_classification(self, response: str) -> Dict:
        """Parse classification response."""
        import re

        # Try JSON extraction
        json_match = re.search(r'\{[^{}]*"priority_score"[^{}]*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        # Fallback extraction
        result = {
            "priority_score": 50,
            "classification": "pending_review",
            "confidence": 0.5
        }

        score_match = re.search(r'"priority_score"\s*:\s*(\d+)', response)
        if score_match:
            result["priority_score"] = int(score_match.group(1))

        class_match = re.search(r'"classification"\s*:\s*"([^"]+)"', response)
        if class_match:
            result["classification"] = class_match.group(1)

        return result

    def _parse_reasoning(self, response: str) -> Dict:
        """Parse reasoning response."""
        # Extract thinking section
        think_end = response.find("</think>")
        if think_end > 0:
            reasoning = response[:think_end].strip()
            conclusion = response[think_end + 8:].strip()
        else:
            reasoning = response
            conclusion = "See reasoning above."

        # Extract recommendations
        recommendations = []
        for line in response.split('\n'):
            if line.strip().startswith(('-', '•', '*', '1.', '2.', '3.')):
                recommendations.append(line.strip().lstrip('-•* 0123456789.'))

        return {
            "reasoning": reasoning[:2000],  # Limit length
            "conclusion": conclusion[:500],
            "recommendations": recommendations[:5]
        }

    def get_status(self) -> Dict:
        """Get model status."""
        gpu_mem = None
        if torch.cuda.is_available():
            gpu_mem = torch.cuda.memory_allocated() / 1e9

        return {
            "student_loaded": self.student_model is not None,
            "teacher_loaded": self.teacher_model is not None,
            "gpu_available": torch.cuda.is_available(),
            "gpu_memory_gb": gpu_mem
        }

# =============================================================================
# FastAPI Application
# =============================================================================

model_manager = DualModelManager()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load models on startup."""
    logger.info("Starting RunPod IHR Officer Server...")

    # Load both models
    try:
        model_manager.load_student_model()
        model_manager.load_teacher_model()
    except Exception as e:
        logger.error(f"Failed to load models: {e}")
        # Continue anyway - individual endpoints will report errors

    yield

    logger.info("Shutting down...")

app = FastAPI(
    title="PandIQ AI - RunPod Server",
    description="Dual-model inference pipeline for IHR Annex 2 assessment",
    version="2.0",
    lifespan=lifespan
)

@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    status = model_manager.get_status()
    return HealthResponse(
        status="healthy" if status["student_loaded"] or status["teacher_loaded"] else "degraded",
        student_model_loaded=status["student_loaded"],
        teacher_model_loaded=status["teacher_loaded"],
        gpu_available=status["gpu_available"],
        gpu_memory_used_gb=status["gpu_memory_gb"]
    )

@app.post("/classify", response_model=ClassificationResponse)
async def classify_signal(request: SignalInput):
    """Classify a signal using the student model (Llama)."""
    try:
        result = model_manager.classify(request.text, request.context)
        return ClassificationResponse(
            priority_score=result.get("priority_score", 50),
            classification=result.get("classification", "pending_review"),
            ihr_assessment=result.get("ihr_assessment"),
            confidence=result.get("confidence", 0.5)
        )
    except Exception as e:
        logger.error(f"Classification failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/reason", response_model=ReasoningResponse)
async def reason_signal(request: SignalInput):
    """Generate reasoning for a signal using the teacher model (DeepSeek)."""
    try:
        result = model_manager.reason(request.text)
        return ReasoningResponse(
            reasoning=result.get("reasoning", ""),
            conclusion=result.get("conclusion", ""),
            recommendations=result.get("recommendations", [])
        )
    except Exception as e:
        logger.error(f"Reasoning failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/pipeline", response_model=PipelineResponse)
async def full_pipeline(request: SignalInput):
    """Run full pipeline: Classification -> Reasoning."""
    try:
        # Step 1: Classification
        classification = model_manager.classify(request.text, request.context)

        # Step 2: Reasoning (with classification context)
        reasoning = model_manager.reason(request.text, classification)

        # Combine results
        summary = f"Priority: {classification.get('priority_score', 'N/A')}/100 | " \
                  f"Type: {classification.get('classification', 'unknown')} | " \
                  f"{reasoning.get('conclusion', '')}"

        return PipelineResponse(
            classification=ClassificationResponse(
                priority_score=classification.get("priority_score", 50),
                classification=classification.get("classification", "pending_review"),
                ihr_assessment=classification.get("ihr_assessment"),
                confidence=classification.get("confidence", 0.5)
            ),
            reasoning=ReasoningResponse(
                reasoning=reasoning.get("reasoning", ""),
                conclusion=reasoning.get("conclusion", ""),
                recommendations=reasoning.get("recommendations", [])
            ),
            combined_summary=summary
        )
    except Exception as e:
        logger.error(f"Pipeline failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# =============================================================================
# RunPod Handler (for serverless deployment)
# =============================================================================

def handler(event):
    """RunPod serverless handler."""
    import runpod

    input_data = event.get("input", {})
    endpoint = input_data.get("endpoint", "pipeline")
    text = input_data.get("text", "")
    context = input_data.get("context")

    if not text:
        return {"error": "No text provided"}

    try:
        if endpoint == "classify":
            result = model_manager.classify(text, context)
        elif endpoint == "reason":
            result = model_manager.reason(text)
        elif endpoint == "pipeline":
            classification = model_manager.classify(text, context)
            reasoning = model_manager.reason(text, classification)
            result = {
                "classification": classification,
                "reasoning": reasoning
            }
        else:
            return {"error": f"Unknown endpoint: {endpoint}"}

        return {"output": result}

    except Exception as e:
        return {"error": str(e)}

# =============================================================================
# Main Entry Point
# =============================================================================

if __name__ == "__main__":
    import uvicorn

    # Check if running on RunPod serverless
    if os.getenv("RUNPOD_POD_ID"):
        import runpod
        runpod.serverless.start({"handler": handler})
    else:
        # Run as FastAPI server
        uvicorn.run(app, host="0.0.0.0", port=8001)
