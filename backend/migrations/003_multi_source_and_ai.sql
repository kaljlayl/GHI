-- Migration: Multi-Source + AI Fields
-- Created: 2026-01-30
-- Description: Add source tracking and AI analysis fields to signals table

BEGIN;

-- 1. Add Multi-Source Tracking Fields
ALTER TABLE signals
    ADD COLUMN IF NOT EXISTS source VARCHAR(50) NOT NULL DEFAULT 'WHO Beacon',
    ADD COLUMN IF NOT EXISTS location_hash VARCHAR(64);

-- 2. Add AI Analysis Fields
ALTER TABLE signals
    ADD COLUMN IF NOT EXISTS ai_summary TEXT,
    ADD COLUMN IF NOT EXISTS ai_risk_score INTEGER CHECK (ai_risk_score >= 0 AND ai_risk_score <= 100),
    ADD COLUMN IF NOT EXISTS ai_confidence NUMERIC(3,2) CHECK (ai_confidence >= 0.00 AND ai_confidence <= 1.00),
    ADD COLUMN IF NOT EXISTS ai_classification VARCHAR(50),
    ADD COLUMN IF NOT EXISTS ai_suggested_actions JSON,
    ADD COLUMN IF NOT EXISTS ai_last_processed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS ai_processing_error TEXT;

-- 3. Create Indexes for performance
CREATE INDEX IF NOT EXISTS idx_signals_source ON signals(source);
CREATE INDEX IF NOT EXISTS idx_signals_ai_risk_score ON signals(ai_risk_score) WHERE ai_risk_score IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_signals_location_hash ON signals(location_hash);

-- 4. Backfill existing signals with default source
UPDATE signals SET source = 'WHO Beacon' WHERE source IS NULL OR source = '';

-- 5. Add comments for documentation
COMMENT ON TABLE signals IS 'Disease outbreak signals from multiple sources with AI analysis';
COMMENT ON COLUMN signals.source IS 'Data source identifier: WHO Beacon, WHO DON, ReliefWeb, ProMED, Outbreak.info, CDC NNDSS';
COMMENT ON COLUMN signals.location_hash IS 'SHA-256 hash for deduplication across sources';
COMMENT ON COLUMN signals.ai_summary IS 'AI-generated summary of the signal';
COMMENT ON COLUMN signals.ai_risk_score IS 'AI-generated risk score 0-100 from PandemIQ analysis';
COMMENT ON COLUMN signals.ai_confidence IS 'AI model confidence 0.00-1.00';
COMMENT ON COLUMN signals.ai_classification IS 'AI risk classification: Critical, High, Medium, Low';
COMMENT ON COLUMN signals.ai_suggested_actions IS 'JSON array of AI-recommended actions';
COMMENT ON COLUMN signals.ai_last_processed_at IS 'Timestamp of last AI processing';
COMMENT ON COLUMN signals.ai_processing_error IS 'Error message if AI processing failed';

COMMIT;
