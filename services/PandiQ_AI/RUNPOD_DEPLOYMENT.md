# RunPod Deployment Guide - Digital IHR Officer

## Prerequisites

1. **RunPod Account**: https://runpod.io
2. **HuggingFace Account** with access to:
   - `meta-llama/Llama-3.1-8B-Instruct` (requires license acceptance)
   - `deepseek-ai/DeepSeek-R1-Distill-Llama-8B`

## Model Downloads

### Option A: Download locally first, then upload

```bash
# Login to HuggingFace
huggingface-cli login

# Download Llama-3.1-8B-Instruct (requires license acceptance at huggingface.co)
huggingface-cli download meta-llama/Llama-3.1-8B-Instruct --local-dir ./models/Llama-3.1-8B-Instruct

# Download DeepSeek-R1-Distill-Llama-8B
huggingface-cli download deepseek-ai/DeepSeek-R1-Distill-Llama-8B --local-dir ./models/DeepSeek-R1-Distill-Llama-8B
```

### Option B: Download directly on RunPod

Models will be downloaded automatically on first run if not present.

## Deployment Options

### Option 1: GPU Pod (Recommended for Development)

1. Create a new GPU Pod:
   - **GPU**: A40 (48GB) or RTX 4090 (24GB)
   - **Template**: RunPod PyTorch 2.4.0
   - **Container Disk**: 50GB+
   - **Volume**: Create 100GB network volume for models

2. SSH into the pod and run:

```bash
# Clone your repository or upload files
cd /workspace

# Install dependencies
pip install -r services/pandemiq-service/requirements.txt
pip install runpod uvicorn fastapi

# Set environment variables
export STUDENT_MODEL_PATH=/workspace/models/Llama-3.1-8B-Instruct
export TEACHER_MODEL_PATH=/workspace/models/DeepSeek-R1-Distill-Llama-8B
export QUANTIZATION=4bit
export CUDA_MEMORY_FRACTION=0.7

# Start the server
python services/pandemiq-service/runpod_server.py
```

3. Access via RunPod proxy URL:
   - `https://<POD_ID>-8001.proxy.runpod.net/health`
   - `https://<POD_ID>-8001.proxy.runpod.net/docs` (Swagger UI)

### Option 2: Serverless Endpoint

1. Build and push Docker image:

```bash
cd services/pandemiq-service
docker build -f Dockerfile.runpod -t your-registry/ihr-officer:latest .
docker push your-registry/ihr-officer:latest
```

2. Create Serverless Endpoint on RunPod:
   - **Image**: `your-registry/ihr-officer:latest`
   - **GPU**: A40 or RTX 4090
   - **Min Workers**: 0
   - **Max Workers**: 3

3. Invoke via API:

```python
import runpod

runpod.api_key = "your-api-key"
endpoint = runpod.Endpoint("your-endpoint-id")

result = endpoint.run_sync({
    "input": {
        "endpoint": "pipeline",  # or "classify" or "reason"
        "text": "SIGNAL: Confirmed case of H5N1 avian influenza..."
    }
})
print(result)
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Health check with model status |
| `/classify` | POST | Classification using Llama |
| `/reason` | POST | Reasoning using DeepSeek |
| `/pipeline` | POST | Full pipeline (classify → reason) |

### Request Format

```json
{
    "text": "SIGNAL: Your health signal text here...",
    "context": {
        "source": "ProMED",
        "date": "2026-02-01"
    }
}
```

### Response Format (Pipeline)

```json
{
    "classification": {
        "priority_score": 85,
        "classification": "outbreak",
        "ihr_assessment": {...},
        "confidence": 0.92
    },
    "reasoning": {
        "reasoning": "Step-by-step analysis...",
        "conclusion": "This event requires immediate WHO notification.",
        "recommendations": ["Activate surveillance", "Issue travel advisory"]
    },
    "combined_summary": "Priority: 85/100 | Type: outbreak | Requires WHO notification"
}
```

## Training on RunPod

1. Launch A40 GPU pod
2. Upload `training_data/narratives.csv`
3. Open `training_data/runpod_ihr_training.ipynb`
4. Set `MODEL_TYPE = "student"` or `"teacher"`
5. Run all cells (15-20 hours for 299K samples)
6. Download the LoRA adapter
7. **STOP THE POD to avoid charges!**

## Cost Estimates

| Task | GPU | Time | Cost |
|------|-----|------|------|
| Training (299K samples) | A40 | 15-20 hrs | $6-8 |
| Inference (persistent) | A40 | Per hour | $0.40/hr |
| Inference (serverless) | Auto | Per request | ~$0.001/req |

## Troubleshooting

### "CUDA out of memory"
- Reduce `CUDA_MEMORY_FRACTION` to 0.5
- Use 8-bit quantization: `QUANTIZATION=8bit`
- Use a larger GPU (A100)

### "Model not found"
- Ensure you've accepted the Llama license on HuggingFace
- Login with `huggingface-cli login`
- Check model paths in environment variables

### "Slow inference"
- Ensure GPU is being used: check `/health` endpoint
- Use 4-bit quantization for faster inference
- Increase batch size if processing multiple signals
