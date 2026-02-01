# Digital IHR Officer Training Pipeline

This module implements the complete training pipeline for the **"Digital IHR Officer"** - an AI system that automates IHR Annex 2 assessment and generates WHO-style Disease Outbreak News reports.

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    TRAINING PIPELINE ARCHITECTURE                        │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   ┌──────────────────┐          ┌──────────────────┐                   │
│   │  KAGGLE DATASETS │          │  TEACHER MODEL   │                   │
│   │  (Ebola, Mpox)   │          │  DeepSeek-R1     │                   │
│   └────────┬─────────┘          └────────┬─────────┘                   │
│            │                             │                              │
│            ▼                             ▼                              │
│   ┌────────────────────────────────────────────────┐                   │
│   │           DATA LINEARIZATION                   │                   │
│   │  Tabular CSV → Narrative Text Prompts          │                   │
│   └────────────────────┬───────────────────────────┘                   │
│                        │                                                │
│                        ▼                                                │
│   ┌────────────────────────────────────────────────┐                   │
│   │    CHAIN-OF-THOUGHT GENERATION (TEACHER)       │                   │
│   │  "Is it serious? Yes, because CFR=41%..."      │                   │
│   └────────────────────┬───────────────────────────┘                   │
│                        │                                                │
│                        ▼                                                │
│   ┌────────────────────────────────────────────────┐                   │
│   │         TRAINING DATA (JSONL)                  │                   │
│   │  instruction + CoT reasoning + IHR labels      │                   │
│   └────────────────────┬───────────────────────────┘                   │
│                        │                                                │
│                        ▼                                                │
│   ┌────────────────────────────────────────────────┐                   │
│   │          STUDENT MODEL TRAINING                │                   │
│   │  PandemIQ-Llama / Llama-3.1 / Meerkat          │                   │
│   │  Fine-tuned with LoRA                          │                   │
│   └────────────────────┬───────────────────────────┘                   │
│                        │                                                │
│                        ▼                                                │
│   ┌────────────────────────────────────────────────┐                   │
│   │         IHR OFFICER LoRA ADAPTER               │                   │
│   │  Deployed to PandemIQ Service                  │                   │
│   └────────────────────────────────────────────────┘                   │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

## Quick Start

### 1. List Available Models

```bash
python training/run_pipeline.py --list-models
```

**Output:**
```
=== TEACHER MODELS (for Chain-of-Thought generation) ===
  deepseek-r1-distill:
    Name: DeepSeek-R1-Distill-Llama-8B
    Description: Best for logical reasoning and CoT generation

  deepseek-r1-distill-local:
    Name: DeepSeek-R1-Distill-Llama-8B (Local)
    Description: Local copy of DeepSeek-R1-Distill

=== STUDENT MODELS (for fine-tuning) ===
  pandemiq-llama-local:
    Name: PandemIQ-Llama (Local)
    Description: Specialized for pandemic intelligence, good NER for pathogens

  llama-3.1-8b-instruct:
    Name: Llama-3.1-8B-Instruct
    Description: Best baseline for general fine-tuning, stable ecosystem

  meerkat-8b:
    Name: Llama-3-Meerkat-8B
    Description: Medical domain specialist, excellent for clinical NER
```

### 2. Generate Training Data

```bash
python training/run_pipeline.py generate \
    --ebola-csv ../../training_data/ebola_2014.csv \
    --mpox-csv ../../training_data/mpox_2022.csv \
    --synthetic-negatives 500 \
    --output ihr_training_data.jsonl
```

### 3. Train the Student Model

```bash
# Train with PandemIQ-Llama (default)
python training/run_pipeline.py train \
    --train-data ihr_training_data.jsonl \
    --output-dir ../../models/ihr_officer_lora \
    --epochs 3

# Train with a different model (e.g., Meerkat for clinical NER)
python training/run_pipeline.py train \
    --train-data ihr_training_data.jsonl \
    --student-model meerkat-8b \
    --output-dir ../../models/ihr_officer_meerkat_lora
```

### 4. Full Pipeline (Generate + Train)

```bash
python training/run_pipeline.py full \
    --ebola-csv ../../training_data/ebola_2014.csv \
    --student-model pandemiq-llama-local \
    --epochs 3
```

## Configuration

### Using JSON Config File

Edit `training_config.json`:

```json
{
  "teacher_model_key": "deepseek-r1-distill-local",
  "student_model_key": "pandemiq-llama-local",
  "num_epochs": 3,
  "batch_size": 4,
  "learning_rate": 0.0002,
  "cuda_memory_fraction": 0.7
}
```

### Using Environment Variables

```bash
export IHR_TEACHER_MODEL=deepseek-r1-distill-local
export IHR_STUDENT_MODEL=llama-3.1-8b-instruct
export IHR_EPOCHS=3
export CUDA_MEMORY_FRACTION=0.7
```

### Adding a Custom Model

```python
from training.config import TrainingConfig

config = TrainingConfig()

# Add your custom model
config.add_custom_student_model(
    key="my-custom-model",
    name="My Custom Medical LLM",
    path="/path/to/my/model",
    description="Custom fine-tuned model",
    lora_r=32,
    lora_alpha=64
)

# Use it
from training import IHROfficerPipeline
pipeline = IHROfficerPipeline(config=config)
```

## Model Recommendations

| Use Case | Recommended Model | Why |
|----------|-------------------|-----|
| **IHR Annex 2 Logic** | `llama-3.1-8b-instruct` | Best logical reasoning for "2+ criteria" decision |
| **Clinical NER** | `meerkat-8b` | Best at extracting pathogen names, symptoms, locations |
| **Pandemic Intelligence** | `pandemiq-llama-local` | Pre-trained on pandemic datasets |
| **CoT Generation** | `deepseek-r1-distill` | Native Chain-of-Thought architecture |

## IHR Annex 2 Pre-Filter

The pipeline includes a **Neuro-Symbolic Pre-Filter** that ensures "Always Notifiable" pathogens bypass the neural network:

- **Smallpox** → Immediate notification
- **Wild Poliovirus** → Immediate notification
- **Novel Influenza** → Immediate notification
- **SARS/SARS-CoV-2** → Immediate notification

This prevents the AI from "reasoning away" a mandatory notification.

## Output Format

The trained model produces structured outputs:

```json
{
  "ihr_assessment": {
    "question_1_serious_impact": {"answer": true, "reasoning": "CFR=41%, VHF pathogen"},
    "question_2_unusual_unexpected": {"answer": false, "reasoning": "Endemic region"},
    "question_3_international_spread": {"answer": true, "reasoning": "Border district"},
    "question_4_travel_trade_restrictions": {"answer": true, "reasoning": "VHF triggers bans"}
  },
  "notification_level": "pheic_candidate",
  "priority_score": 95,
  "who_report_summary": "On 2014-08-29, Sierra Leone reported..."
}
```

## Requirements

```
torch>=2.0
transformers>=4.36
peft>=0.7
trl>=0.7
datasets
bitsandbytes
pandas
```

## Files

| File | Description |
|------|-------------|
| `ihr_officer_pipeline.py` | Main pipeline orchestrator |
| `config.py` | Model configuration and registry |
| `run_pipeline.py` | CLI entry point |
| `training_config.json` | JSON configuration file |
| `__init__.py` | Package exports |

## Integration with PandemIQ Service

After training, load the LoRA adapter in the PandemIQ service:

```python
# In server.py
from training import IHROfficerPipeline

# Load trained adapter
model.load_adapter("../../models/ihr_officer_lora")
```
