# Digital IHR Officer: AI Pipeline Technical Specification

**Version:** 2.0 (Feb 2026)
**Status:** Operational
**Location:** `services/pandemiq-service/training/`

---

## 1. Executive Summary

This document defines the technical architecture of the **Digital IHR Officer Training Pipeline**. This system automates the training of AI models to perform **International Health Regulations (IHR) Annex 2** assessments. It uses a **Teacher-Student Distillation** approach, combining reasoning traces from a large logic model (Teacher) with the speed of a production model (Student), validated against legal and epidemiological ground truth.

## 2. System Architecture

The pipeline implements a **Multi-Task Learning (MTL)** architecture with two primary heads:
1.  **Classification Head**: Evaluating the 4 Annex 2 criteria (Serious, Unusual, Spread, Restrictions).
2.  **Generation Head**: Drafting WHO-style Disease Outbreak News (DONs).

### 2.1 Component Diagram

```mermaid
graph TD
    subgraph Data Sources
        DS1[Ebola/Mpox CSV] -->|Linearization| L[Data Linearizer]
        DS2[Nigeria Weak Labels] -->|Labeling Funcs| L
        DS3[CORD-19 Abstracts] -->|Semantic Grounding| L
    end

    subgraph Teacher Layer
        TM[DeepSeek-R1-Distill-Llama-8B]
        L -->|Signal Text| TM
        TM -->|Chain-of-Thought| JSONL[Training Data]
        TM -->|IHR Assessment| JSONL
    end

    subgraph Student Layer
        SM[Llama-3.1-8B / PandemIQ-Llama]
        JSONL -->|SFT Training| SM
        SM -->|LoRA Adapter| AR[Artifact Registry]
    end

    subgraph Validation
        AR -->|Inference| EVAL[Evaluation Module]
        EVAL -->|F1 Score| M1[IHR Compliance]
        EVAL -->|NLI Check| M2[Factual Consistency]
    end
```

## 3. Core Modules

### 3.1 Pipeline Orchestrator (`ihr_officer_pipeline.py`)
The central engine that manages data ingestion, teacher generation, and student training.

-   **`process_ebola_dataset`**: Extracts "Serious" criterion labels based on CFR > 40%.
-   **`process_mpox_dataset`**: Extracts "Unusual" criterion labels based on non-endemic geolocation.
-   **`process_nigeria_dataset`**: **(New)** Implements **Weak Supervision** using heuristic functions (`lf_serious`, `lf_unusual`) to label unlabeled national cluster data.
-   **`process_cord19_dataset`**: **(New)** Ingests scientific abstracts to teach epidemiological lexicon ("R0", "incubation period") via semantic grounding.

### 3.2 Evaluation Module (`evaluation.py`)
A dedicated testing framework ensuring legal and factual integrity.

-   **IHR Compliance Score**: Calculates the F1-score for each of the 4 Annex 2 criteria against ground truth.
-   **Factual Consistency (NLI)**: Uses a Natural Language Inference model (`facebook/bart-large-mnli`) to verify that the generated report (Hypothesis) is entailed by the tabular data (Premise), blocking hallucinations.
-   **BERTScore**: Measures semantic similarity of the generated narrative to expert WHO reports.

### 3.3 Configuration System (`config.py`)
Manages model swappability and resource constraints.

-   **`TEACHER_MODELS`**:
    -   `deepseek-r1-distill`: Best for logic generation.
-   **`STUDENT_MODELS`**:
    -   `pandemiq-llama`: Specialized for disease entities.
    -   `llama-3.1-8b-instruct`: General instruction following.
    -   `meerkat-8b`: Clinical domain specialist.

## 4. Workflows

### 4.1 Data Generation Workflow
1.  **Ingestion**: CSVs are loaded and normalized.
2.  **Pre-Filtering**: `IHRPreFilter` checks for "Always Notifiable" pathogens (Smallpox, Polio, SARS).
3.  **Linearization**: Tabular rows are converted to narrative text (e.g., "On 2024-01-01, Nigeria reported...").
4.  **CoT Generation**: The **Teacher Model** generates a reasoning trace (`<think>...</think>`) explaining *why* the event meets specific IHR criteria.
5.  **Serialization**: Data is saved to JSONL format.

### 4.2 Training Workflow
1.  **LoRA Setup**: The student model is loaded in 4-bit quantization with LoRA adapters ($r=16, \alpha=32$).
2.  **SFT**: Supervised Fine-Tuning is performed on the JSONL data.
3.  **Optimization**: Uses gradient accumulation to simulate large batch sizes on limited VRAM.

## 5. Usage Guide

### 5.1 CLI Commands

**Generate Training Data (Full Suite):**
```bash
python services/pandemiq-service/training/ihr_officer_pipeline.py --mode generate \
    --ebola-csv data/ebola.csv \
    --mpox-csv data/mpox.csv \
    --nigeria-csv data/nigeria.csv \
    --cord19-csv data/cord19_metadata.csv \
    --train-data processing/ihr_training_data.jsonl
```

**Train Student Model:**
```bash
python services/pandemiq-service/training/ihr_officer_pipeline.py --mode train \
    --train-data processing/ihr_training_data.jsonl \
    --output-dir models/ihr_officer_v2 \
    --epochs 3
```

### 5.2 Environment Variables
| Variable | Description | Default |
|----------|-------------|---------|
| `IHR_TEACHER_MODEL` | HuggingFace ID for teacher | `deepseek-r1-distill-local` |
| `IHR_STUDENT_MODEL` | HuggingFace ID for student | `pandemiq-llama-local` |
| `CUDA_MEMORY_FRACTION` | VRAM limit (0.0 - 1.0) | `0.7` |

## 6. Implementation References

| Component | File Path |
|-----------|-----------|
| **Pipeline** | `services/pandemiq-service/training/ihr_officer_pipeline.py` |
| **Evaluation** | `services/pandemiq-service/training/evaluation.py` |
| **Config** | `services/pandemiq-service/training/config.py` |
| **Launcher** | `services/pandemiq-service/training/run_pipeline.py` |

## 7. Operational Status
-   **Active**: Yes
-   **Validation Framework**: Integrated
-   **Last Updated**: Feb 01, 2026

---
**Note**: This pipeline is designed to run on a single NVIDIA GPU (24GB VRAM recommended) or a cluster of smaller GPUs via `accelerate`.
