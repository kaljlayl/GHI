#!/usr/bin/env python
"""Backfill cases and deaths from signal descriptions."""
import re
from app.database import SessionLocal
from app.models.schema import Signal
from sqlalchemy import or_


def extract_cases_deaths(text):
    """Extract case and death counts from text."""
    if not text:
        return None, None
    
    text_lower = text.lower()
    cases = None
    deaths = None
    
    # Cases patterns
    case_patterns = [
        r'(\d[\d,]*)\s*(?:confirmed\s+)?cases',
        r'cases[:\s]+(\d[\d,]*)',
        r'(\d[\d,]*)\s+infections',
    ]
    
    for pattern in case_patterns:
        match = re.search(pattern, text_lower)
        if match:
            cases = int(match.group(1).replace(',', ''))
            break
    
    # Deaths patterns
    death_patterns = [
        r'(\d[\d,]*)\s*deaths?',
        r'deaths?[:\s]+(\d[\d,]*)',
        r'(\d[\d,]*)\s+died',
    ]
    
    for pattern in death_patterns:
        match = re.search(pattern, text_lower)
        if match:
            deaths = int(match.group(1).replace(',', ''))
            break
    
    return cases, deaths


def main():
    db = SessionLocal()
    try:
        signals = db.query(Signal).filter(
            Signal.description.isnot(None),
            or_(
                Signal.cases.is_(None),
                Signal.cases == 0,
                Signal.deaths.is_(None),
                Signal.deaths == 0
            )
        ).all()
        
        print(f"Found {len(signals)} signals to check")
        
        updated = 0
        for s in signals:
            cases, deaths = extract_cases_deaths(s.description)
            changed = False
            
            if cases and (not s.cases or s.cases == 0):
                s.cases = cases
                changed = True
            
            if deaths and (not s.deaths or s.deaths == 0):
                s.deaths = deaths
                changed = True
            
            if changed:
                db.add(s)
                updated += 1
                print(f"Updated: {s.disease} - cases={cases}, deaths={deaths}")
        
        db.commit()
        print(f"\nDone! Updated {updated} signals")
        
    finally:
        db.close()


if __name__ == "__main__":
    main()
