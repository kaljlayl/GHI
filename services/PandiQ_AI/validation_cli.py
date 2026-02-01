"""Command-line interface for the validation framework."""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# Add parent directory to path to import app modules
sys.path.append(str(Path(__file__).parent.parent))

from validation.dataset_loader import DatasetLoader
from validation.runner import ValidationRunner
from validation.reporter import ValidationReporter
from app.inference import PandemIQModel

from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

async def main():
    parser = argparse.ArgumentParser(description="PandemIQ Validation Framework")
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # Run validation command
    run_parser = subparsers.add_parser("run", help="Run validation")
    run_parser.add_argument("--source", choices=["csv", "json", "kaggle", "database"], required=True, help="Data source")
    run_parser.add_argument("--path", help="Path to file (for csv/json) or dataset ref (for kaggle)")
    run_parser.add_argument("--limit", type=int, default=100, help="Max samples")
    run_parser.add_argument("--task", default="triage", choices=["triage", "assessment", "ihr_triage"], help="Inference task")
    run_parser.add_argument("--endpoint", help="Remote inference endpoint url")
    
    # Args for CSV/JSON
    run_parser.add_argument("--text-col", default="text", help="Column/Field for text")
    run_parser.add_argument("--class-col", default="classification", help="Column/Field for classification")
    run_parser.add_argument("--score-col", default="priority_score", help="Column/Field for priority score")
    
    # Args for Kaggle
    run_parser.add_argument("--filename", required=False, help="Filename inside Kaggle dataset (optional, auto-detected if missing)")
    
    args = parser.parse_args()
    
    if args.command == "run":
        # 1. Load Data
        loader = DatasetLoader()
        samples = []
        
        try:
            if args.source == "csv":
                samples = loader.load_from_csv(
                    args.path, 
                    text_column=args.text_col,
                    classification_column=args.class_col,
                    priority_column=args.score_col
                )
            elif args.source == "json":
                samples = loader.load_from_json(
                    args.path,
                    text_field=args.text_col,
                    classification_field=args.class_col,
                    priority_field=args.score_col
                )
            elif args.source == "kaggle":
                samples = loader.load_from_kaggle(
                    args.path,
                    args.filename,
                    text_column=args.text_col, 
                    classification_column=args.class_col,
                    priority_column=args.score_col
                )
            elif args.source == "database":
                samples = loader.load_from_database(limit=args.limit)
                
            # Apply limit
            if args.limit and len(samples) > args.limit:
                samples = samples[:args.limit]
                
            logger.info(f"Loaded {len(samples)} samples")
            
            # 2. Setup Runner
            model = None
            if not args.endpoint:
                try:
                    logger.info("Initializing local model...")
                    model = PandemIQModel()
                except Exception as e:
                    logger.warning(f"Could not load local model: {e}")
            
            runner = ValidationRunner(model=model, inference_endpoint=args.endpoint)
            
            # 3. Run Validation
            def progress(curr, total):
                print(f"Progress: {curr}/{total}", end='\r')
                
            run_result = await runner.run_validation(
                samples, 
                task=args.task,
                progress_callback=progress
            )
            print() # Newline after progress
            
            # 4. Generate Reports
            reporter = ValidationReporter()
            json_path = reporter.generate_json_report(run_result)
            html_path = reporter.generate_html_report(run_result)
            
            logger.info(f"Validation complete. Reports:\nJSON: {json_path}\nHTML: {html_path}")
            
        except Exception as e:
            logger.error(f"Validation failed: {e}")
            sys.exit(1)
            
    else:
        parser.print_help()

if __name__ == "__main__":
    asyncio.run(main())
