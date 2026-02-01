#!/usr/bin/env python
"""Batch re-analyze all signals with the updated AI prompts."""
import asyncio
import sys
sys.path.insert(0, '/app')

from app.database import SessionLocal
from app.models.schema import Signal
from app.services.ai_client import AIClient
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def batch_reanalyze():
    """Re-analyze all signals with the new AI prompts."""
    db = SessionLocal()
    
    try:
        # Get all signals that need analysis
        signals = db.query(Signal).order_by(Signal.created_at.desc()).limit(50).all()
        
        logger.info(f"Found {len(signals)} signals to re-analyze")
        
        client = AIClient(db)
        
        # Check if AI service is available
        if not AIClient.is_available():
            logger.error("AI service is not available!")
            return
        
        success_count = 0
        error_count = 0
        
        for i, signal in enumerate(signals):
            try:
                logger.info(f"[{i+1}/{len(signals)}] Analyzing: {signal.disease} - {signal.location}")
                
                # Analyze with triage task
                result = await client.analyze_signal(signal, task="triage")
                
                if result:
                    signal.ai_analysis_status = "completed"
                    db.commit()
                    success_count += 1
                    logger.info(f"  ✓ Success: confidence={result.get('confidence')}, score={result.get('priority_score')}")
                else:
                    error_count += 1
                    logger.warning(f"  ✗ No result returned")
                    
            except Exception as e:
                error_count += 1
                logger.error(f"  ✗ Error: {e}")
                db.rollback()
            
            # Small delay to avoid overwhelming the AI service
            await asyncio.sleep(0.5)
        
        logger.info(f"\n=== Batch Analysis Complete ===")
        logger.info(f"Success: {success_count}")
        logger.info(f"Errors: {error_count}")
        logger.info(f"Total: {len(signals)}")
        
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(batch_reanalyze())
