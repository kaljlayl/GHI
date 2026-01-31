# RLHF Pipeline Implementation Plan

## Overview

This document describes the full RLHF (Reinforcement Learning from Human Feedback) implementation for the GHI Beacon project, enabling fine-tuning of PandemIQ-Llama based on analyst feedback.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         Frontend (React)                            │
│  ┌─────────────────┐  ┌──────────────────┐  ┌───────────────────┐  │
│  │ Signal Selector │  │ A/B Comparison   │  │ Training Panel    │  │
│  │                 │  │ (PreferenceView) │  │ (Jobs & Status)   │  │
│  └─────────────────┘  └──────────────────┘  └───────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      GHI Backend (FastAPI)                          │
│  ┌─────────────────┐  ┌──────────────────┐  ┌───────────────────┐  │
│  │ /preferences/*  │  │ /rlhf/*          │  │ /signals/*        │  │
│  │ Store prefs     │  │ Proxy to PandemIQ│  │ Trigger feedback  │  │
│  └─────────────────┘  └──────────────────┘  └───────────────────┘  │
│                                                                     │
│  Database: preferences, model_versions, training_jobs, feedback_logs│
└─────────────────────────────────────────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────────┐
│                   PandemIQ Service (GPU) 🎮                         │
│  ┌─────────────────┐  ┌──────────────────┐  ┌───────────────────┐  │
│  │ /analyze        │  │ /rlhf/train/*    │  │ /rlhf/adapters/*  │  │
│  │ Inference       │  │ Reward + PPO     │  │ LoRA management   │  │
│  └─────────────────┘  └──────────────────┘  └───────────────────┘  │
│                                                                     │
│  Model: PandemIQ-Llama (Llama-3.1-8B, 4-bit quantized)             │
│  Training: TRL + PEFT (LoRA)                                        │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Components

### 1. Frontend (`frontend/src/views/PreferenceView.tsx`)
- Signal selector for choosing which signal to generate comparisons for
- A/B comparison card showing two AI responses side-by-side
- Preference submission (A, B, or Equal)
- Training panel with job status and metrics
- Recent preferences list

### 2. Backend (`backend/app/`)

#### ML Module (`backend/app/ml/`)
| File | Purpose |
|------|---------|
| `__init__.py` | Module exports |
| `model_loader.py` | Base model loading (placeholder, actual loading in pandemiq) |
| `reward_model.py` | Reward model training logic |
| `ppo_trainer.py` | PPO training wrapper |
| `preference_db.py` | Preference data storage and management |
| `training_queue.py` | Training job queue and status tracking |

#### API Endpoints
| Endpoint | Purpose |
|----------|---------|
| `POST /api/v1/preferences/` | Submit a preference |
| `GET /api/v1/preferences/` | List preferences |
| `GET /api/v1/preferences/stats` | Preference statistics |
| `POST /api/v1/preferences/generate-comparison` | Generate A/B responses |
| `POST /api/v1/rlhf/training/reward-model/start` | Start reward model training |
| `POST /api/v1/rlhf/training/ppo/start` | Start PPO training |
| `GET /api/v1/rlhf/training/status` | Get training status |

#### Database Tables
| Table | Purpose |
|-------|---------|
| `preferences` | A/B preference pairs from analysts |
| `preference_pairs` | Extended preference data with metadata |
| `feedback_logs` | Raw feedback for conversion to preferences |
| `model_versions` | Trained LoRA adapters registry |
| `training_jobs` | Training job queue and history |

### 3. PandemIQ Service (`services/pandemiq-service/`)

#### Files
| File | Purpose |
|------|---------|
| `server.py` | FastAPI server with RLHF endpoints |
| `app/inference.py` | Model inference logic |
| `app/rlhf_trainer.py` | RLHF training implementation |

#### RLHF Endpoints
| Endpoint | Purpose |
|----------|---------|
| `POST /rlhf/generate-comparison` | Generate two responses for A/B comparison |
| `POST /rlhf/train/reward-model` | Start reward model training |
| `POST /rlhf/train/ppo` | Start PPO fine-tuning |
| `GET /rlhf/training/status` | Check training progress |
| `POST /rlhf/training/cancel` | Cancel current training |
| `GET /rlhf/adapters` | List available LoRA adapters |
| `GET /rlhf/reward-models` | List available reward models |
| `POST /rlhf/adapters/load` | Load a specific adapter |

---

## Training Flow

### Phase 1: Collect Preferences
1. Analyst selects a signal
2. Backend calls PandemIQ `/rlhf/generate-comparison`
3. Two AI responses displayed side-by-side
4. Analyst picks preferred response (A, B, or Equal)
5. Preference stored in database

### Phase 2: Train Reward Model
1. Admin triggers reward model training
2. Backend fetches all preferences
3. Sends to PandemIQ `/rlhf/train/reward-model`
4. PandemIQ trains on GPU using Bradley-Terry loss
5. Reward model saved to `/app/models/reward/`

### Phase 3: PPO Fine-tuning
1. Admin triggers PPO training
2. Backend sends prompts to PandemIQ `/rlhf/train/ppo`
3. PandemIQ:
   - Generates responses using current model
   - Scores with reward model
   - Updates model with PPO
   - Saves LoRA adapter to `/app/models/adapters/`

### Phase 4: Deploy New Model
1. Admin activates new adapter via `/rlhf/adapters/load`
2. All subsequent inference uses fine-tuned model

---

## Docker Volumes

```yaml
volumes:
  pandemiq_models:     # Base model cache
  pandemiq_cache:      # Huggingface cache
  pandemiq_adapters:   # Trained LoRA adapters (NEW)
  pandemiq_reward:     # Trained reward models (NEW)
  training_data:       # Exported preference data (NEW)
```

---

## Environment Variables

### PandemIQ Service
```env
# Existing
MODEL_NAME=Paschalidis-NOC-Lab/PandemIQ-Llama
QUANTIZATION=4bit
DEVICE=cuda

# New for RLHF
ADAPTERS_DIR=/app/models/adapters
REWARD_MODELS_DIR=/app/models/reward
TRAINING_DATA_DIR=/app/data/training
```

### Backend
```env
PANDEMIQ_SERVICE_URL=http://pandemiq:8001
ENABLE_AI_ANALYSIS=1
```

---

## Hardware Requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| GPU VRAM | 8GB | 24GB+ |
| System RAM | 16GB | 32GB+ |
| Storage | 50GB | 100GB+ |

Training times (estimated):
- Reward model (1000 preferences, 3 epochs): ~30-60 min
- PPO (1000 prompts, 1 epoch): ~2-4 hours

---

## Files Modified/Created

### New Files
- `services/pandemiq-service/app/rlhf_trainer.py`
- `backend/app/ml/preference_db.py`
- `backend/app/ml/training_queue.py`
- `backend/app/api/v1/preferences.py`
- `backend/app/api/v1/rlhf.py`
- `frontend/src/views/PreferenceView.tsx`

### Modified Files
- `services/pandemiq-service/server.py` - Added RLHF endpoints
- `services/pandemiq-service/requirements.txt` - Added trl, peft, datasets
- `backend/app/main.py` - Added preferences and rlhf routers
- `backend/app/models/schema.py` - Added Preference, ModelVersion tables
- `frontend/src/api/ghi.ts` - Added RLHF API functions

---

## Next Steps

1. **Rebuild Docker images**: `docker-compose build`
2. **Run database migrations** for new tables
3. **Test the flow**:
   - Generate comparison for a signal
   - Submit 10+ preferences
   - Train reward model
   - Train PPO
   - Verify improved responses
