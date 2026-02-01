#!/usr/bin/env python3
"""
CLI Runner for the Digital IHR Officer Training Pipeline.

This script provides a user-friendly interface for:
1. Listing available models
2. Generating training data from Kaggle datasets
3. Training the student model with LoRA

Usage:
    # List available models
    python run_pipeline.py --list-models
    
    # Generate training data (uses DeepSeek as teacher)
    python run_pipeline.py generate --ebola-csv data/ebola.csv --mpox-csv data/mpox.csv
    
    # Train with default PandemIQ-Llama
    python run_pipeline.py train --train-data ihr_training_data.jsonl
    
    # Train with a different base model
    python run_pipeline.py train --student-model llama-3.1-8b-instruct
    
    # Full pipeline
    python run_pipeline.py full --ebola-csv data/ebola.csv --student-model meerkat-8b
"""

import argparse
import logging
import sys
from pathlib import Path

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from training.config import (
    TrainingConfig,
    TEACHER_MODELS,
    STUDENT_MODELS,
    list_available_models,
)
from training.ihr_officer_pipeline import IHROfficerPipeline

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def cmd_list_models(args):
    """List all available pre-configured models."""
    list_available_models()


def cmd_generate(args):
    """Generate training data from source datasets."""
    config = TrainingConfig(
        teacher_model_key=args.teacher_model,
        training_data_dir=str(Path(args.output).parent),
    )
    
    logger.info(f"Using Teacher Model: {config.teacher_config.name}")
    logger.info(f"Teacher Path: {config.teacher_config.path}")
    
    pipeline = IHROfficerPipeline(
        teacher_model_path=config.teacher_config.path,
        student_model_path=config.student_config.path
    )
    
    output_path = pipeline.generate_training_data(
        ebola_csv=args.ebola_csv,
        mpox_csv=args.mpox_csv,
        synthetic_negatives=args.synthetic_negatives,
        output_path=args.output
    )
    
    logger.info(f"Training data saved to: {output_path}")


def cmd_train(args):
    """Train the student model."""
    config = TrainingConfig(
        student_model_key=args.student_model,
        output_dir=args.output_dir,
        num_epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.learning_rate,
    )
    
    logger.info(f"Using Student Model: {config.student_config.name}")
    logger.info(f"Student Path: {config.student_config.path}")
    logger.info(f"LoRA Config: r={config.student_config.lora_r}, alpha={config.student_config.lora_alpha}")
    
    pipeline = IHROfficerPipeline(
        student_model_path=config.student_config.path
    )
    
    pipeline.train_student_model(
        train_data_path=args.train_data,
        output_dir=args.output_dir,
        num_epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.learning_rate
    )
    
    logger.info(f"Model trained and saved to: {args.output_dir}")


def cmd_full(args):
    """Run the full pipeline: generate data + train model."""
    config = TrainingConfig(
        teacher_model_key=args.teacher_model,
        student_model_key=args.student_model,
        output_dir=args.output_dir,
        num_epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.learning_rate,
    )
    
    logger.info("=" * 60)
    logger.info("DIGITAL IHR OFFICER TRAINING PIPELINE")
    logger.info("=" * 60)
    logger.info(f"Teacher Model: {config.teacher_config.name}")
    logger.info(f"Student Model: {config.student_config.name}")
    logger.info("=" * 60)
    
    pipeline = IHROfficerPipeline(
        teacher_model_path=config.teacher_config.path,
        student_model_path=config.student_config.path
    )
    
    # Step 1: Generate training data
    logger.info("\n[STEP 1/2] Generating Training Data...")
    train_data_path = pipeline.generate_training_data(
        ebola_csv=args.ebola_csv,
        mpox_csv=args.mpox_csv,
        synthetic_negatives=args.synthetic_negatives,
        output_path=args.train_data
    )
    
    # Step 2: Train student model
    logger.info("\n[STEP 2/2] Training Student Model...")
    pipeline.train_student_model(
        train_data_path=train_data_path,
        output_dir=args.output_dir,
        num_epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.learning_rate
    )
    
    logger.info("\n" + "=" * 60)
    logger.info("PIPELINE COMPLETE")
    logger.info(f"Trained adapter saved to: {args.output_dir}")
    logger.info("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description="Digital IHR Officer Training Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all available models
  python run_pipeline.py --list-models
  
  # Generate training data using DeepSeek as teacher
  python run_pipeline.py generate --ebola-csv data/ebola.csv
  
  # Train with PandemIQ-Llama (default)
  python run_pipeline.py train --train-data ihr_training_data.jsonl
  
  # Train with Llama-3.1 instead
  python run_pipeline.py train --student-model llama-3.1-8b-instruct
  
  # Run full pipeline with Meerkat
  python run_pipeline.py full --ebola-csv data/ebola.csv --student-model meerkat-8b
        """
    )
    
    parser.add_argument(
        "--list-models", 
        action="store_true",
        help="List all available pre-configured models"
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Pipeline commands")
    
    # Generate subcommand
    gen_parser = subparsers.add_parser("generate", help="Generate training data")
    gen_parser.add_argument("--ebola-csv", type=str, help="Path to Ebola dataset CSV")
    gen_parser.add_argument("--mpox-csv", type=str, help="Path to Mpox dataset CSV")
    gen_parser.add_argument("--synthetic-negatives", type=int, default=500,
                           help="Number of synthetic negative examples (default: 500)")
    gen_parser.add_argument("--output", type=str, default="ihr_training_data.jsonl",
                           help="Output JSONL path")
    gen_parser.add_argument("--teacher-model", type=str, default="deepseek-r1-distill-local",
                           choices=list(TEACHER_MODELS.keys()),
                           help="Teacher model for CoT generation")
    gen_parser.set_defaults(func=cmd_generate)
    
    # Train subcommand
    train_parser = subparsers.add_parser("train", help="Train the student model")
    train_parser.add_argument("--train-data", type=str, default="ihr_training_data.jsonl",
                             help="Path to training data JSONL")
    train_parser.add_argument("--student-model", type=str, default="pandemiq-llama-local",
                             choices=list(STUDENT_MODELS.keys()),
                             help="Student model to fine-tune")
    train_parser.add_argument("--output-dir", type=str, default="./ihr_officer_lora",
                             help="Output directory for LoRA adapter")
    train_parser.add_argument("--epochs", type=int, default=3, help="Training epochs")
    train_parser.add_argument("--batch-size", type=int, default=4, help="Batch size")
    train_parser.add_argument("--learning-rate", type=float, default=2e-4, help="Learning rate")
    train_parser.set_defaults(func=cmd_train)
    
    # Full pipeline subcommand
    full_parser = subparsers.add_parser("full", help="Run full pipeline (generate + train)")
    full_parser.add_argument("--ebola-csv", type=str, help="Path to Ebola dataset CSV")
    full_parser.add_argument("--mpox-csv", type=str, help="Path to Mpox dataset CSV")
    full_parser.add_argument("--synthetic-negatives", type=int, default=500,
                            help="Number of synthetic negative examples")
    full_parser.add_argument("--train-data", type=str, default="ihr_training_data.jsonl",
                            help="Intermediate training data path")
    full_parser.add_argument("--teacher-model", type=str, default="deepseek-r1-distill-local",
                            choices=list(TEACHER_MODELS.keys()),
                            help="Teacher model for CoT generation")
    full_parser.add_argument("--student-model", type=str, default="pandemiq-llama-local",
                            choices=list(STUDENT_MODELS.keys()),
                            help="Student model to fine-tune")
    full_parser.add_argument("--output-dir", type=str, default="./ihr_officer_lora",
                            help="Output directory for LoRA adapter")
    full_parser.add_argument("--epochs", type=int, default=3, help="Training epochs")
    full_parser.add_argument("--batch-size", type=int, default=4, help="Batch size")
    full_parser.add_argument("--learning-rate", type=float, default=2e-4, help="Learning rate")
    full_parser.set_defaults(func=cmd_full)
    
    args = parser.parse_args()
    
    if args.list_models:
        cmd_list_models(args)
        return
    
    if not args.command:
        parser.print_help()
        return
    
    args.func(args)


if __name__ == "__main__":
    main()
