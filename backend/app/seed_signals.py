"""
Seed script for creating demo signals in the GHI-PHA system.
Run this script to create initial signals with pre-geocoded coordinates for map visualization.

Usage:
    python -m app.seed_signals
"""

import uuid
import sys
from datetime import date, datetime
from sqlalchemy.orm import Session
from app.database import SessionLocal, engine
from app.models.schema import Base, Signal
from app.services.geocoding_service import calculate_location_hash


# Pre-geocoded seed signals with diverse global coverage
SEED_SIGNALS = [
    {
        "beacon_event_id": "SEED-2026-001",
        "disease": "Ebola Hemorrhagic Fever",
        "country": "Uganda",
        "location": "Kampala",
        "latitude": 0.3476,
        "longitude": 32.5825,
        "date_reported": date(2026, 1, 28),
        "cases": 47,
        "deaths": 23,
        "case_fatality_rate": 48.94,
        "priority_score": 9.2,
        "description": "New Ebola outbreak confirmed in Kampala district with high transmission rates. Healthcare workers have been exposed.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-001",
        "raw_data": {"event_id": "SEED-2026-001", "type": "outbreak", "severity": "critical"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-002",
        "disease": "COVID-19 Variant XBB.1.5",
        "country": "United States",
        "location": "New York",
        "latitude": 40.7128,
        "longitude": -74.0060,
        "date_reported": date(2026, 1, 25),
        "cases": 1247,
        "deaths": 12,
        "case_fatality_rate": 0.96,
        "priority_score": 8.5,
        "description": "New COVID-19 variant surge in New York metropolitan area with increased transmissibility.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-002",
        "raw_data": {"event_id": "SEED-2026-002", "type": "outbreak", "severity": "high"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-003",
        "disease": "MERS-CoV",
        "country": "Saudi Arabia",
        "location": "Riyadh",
        "latitude": 24.7136,
        "longitude": 46.6753,
        "date_reported": date(2026, 1, 27),
        "cases": 34,
        "deaths": 11,
        "case_fatality_rate": 32.35,
        "priority_score": 8.1,
        "gcc_relevant": True,
        "saudi_risk_level": "High",
        "description": "MERS-CoV cluster detected in healthcare facility in Riyadh with nosocomial transmission.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-003",
        "raw_data": {"event_id": "SEED-2026-003", "type": "outbreak", "severity": "high"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-004",
        "disease": "Cholera",
        "country": "Haiti",
        "location": "Port-au-Prince",
        "latitude": 18.5944,
        "longitude": -72.3074,
        "date_reported": date(2026, 1, 20),
        "cases": 892,
        "deaths": 67,
        "case_fatality_rate": 7.51,
        "priority_score": 7.8,
        "description": "Major cholera outbreak in Port-au-Prince following infrastructure damage and water contamination.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-004",
        "raw_data": {"event_id": "SEED-2026-004", "type": "outbreak", "severity": "high"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-005",
        "disease": "Mpox (Monkeypox)",
        "country": "Nigeria",
        "location": "Lagos",
        "latitude": 6.5244,
        "longitude": 3.3792,
        "date_reported": date(2026, 1, 22),
        "cases": 156,
        "deaths": 8,
        "case_fatality_rate": 5.13,
        "priority_score": 6.9,
        "description": "Mpox cases increasing in Lagos with community transmission pattern.",
        "source": "ProMED",
        "source_url": "https://promedmail.org/demo/seed-005",
        "raw_data": {"event_id": "SEED-2026-005", "type": "outbreak", "severity": "medium-high"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-006",
        "disease": "Measles",
        "country": "Philippines",
        "location": "Manila",
        "latitude": 14.5995,
        "longitude": 120.9842,
        "date_reported": date(2026, 1, 15),
        "cases": 2341,
        "deaths": 12,
        "case_fatality_rate": 0.51,
        "priority_score": 5.4,
        "description": "Measles outbreak in Manila metro area, primarily affecting unvaccinated children.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-006",
        "raw_data": {"event_id": "SEED-2026-006", "type": "outbreak", "severity": "medium"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-007",
        "disease": "Dengue Fever",
        "country": "Brazil",
        "location": "São Paulo",
        "latitude": -23.5505,
        "longitude": -46.6333,
        "date_reported": date(2025, 12, 15),
        "cases": 3284,
        "deaths": 8,
        "case_fatality_rate": 0.24,
        "priority_score": 4.7,
        "description": "Seasonal dengue surge in São Paulo metropolitan area during rainy season.",
        "source": "ProMED",
        "source_url": "https://promedmail.org/demo/seed-007",
        "raw_data": {"event_id": "SEED-2026-007", "type": "outbreak", "severity": "medium"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-008",
        "disease": "Malaria (P. falciparum)",
        "country": "Kenya",
        "location": "Nairobi",
        "latitude": -1.2864,
        "longitude": 36.8172,
        "date_reported": date(2026, 1, 10),
        "cases": 1547,
        "deaths": 23,
        "case_fatality_rate": 1.49,
        "priority_score": 4.2,
        "description": "Increased malaria cases in Nairobi suburbs with drug-resistant strain concerns.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-008",
        "raw_data": {"event_id": "SEED-2026-008", "type": "outbreak", "severity": "medium"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-009",
        "disease": "Yellow Fever",
        "country": "Peru",
        "location": "Lima",
        "latitude": -12.0464,
        "longitude": -77.0428,
        "date_reported": date(2025, 12, 28),
        "cases": 87,
        "deaths": 9,
        "case_fatality_rate": 10.34,
        "priority_score": 3.8,
        "description": "Yellow fever cases reported in Lima region, vector control measures underway.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-009",
        "raw_data": {"event_id": "SEED-2026-009", "type": "outbreak", "severity": "medium-low"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-010",
        "disease": "Tuberculosis (Multi-Drug Resistant)",
        "country": "India",
        "location": "Mumbai",
        "latitude": 19.0760,
        "longitude": 72.8777,
        "date_reported": date(2025, 12, 20),
        "cases": 5247,
        "deaths": 142,
        "case_fatality_rate": 2.71,
        "priority_score": 3.5,
        "description": "MDR-TB cluster identified in Mumbai healthcare facilities requiring enhanced treatment protocols.",
        "source": "ProMED",
        "source_url": "https://promedmail.org/demo/seed-010",
        "raw_data": {"event_id": "SEED-2026-010", "type": "outbreak", "severity": "medium-low"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-011",
        "disease": "Zika Virus",
        "country": "Colombia",
        "location": "Bogotá",
        "latitude": 4.7110,
        "longitude": -74.0721,
        "date_reported": date(2026, 1, 5),
        "cases": 423,
        "deaths": 2,
        "case_fatality_rate": 0.47,
        "priority_score": 2.9,
        "description": "Zika virus cases reported in Bogotá with concerns about congenital syndrome.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-011",
        "raw_data": {"event_id": "SEED-2026-011", "type": "outbreak", "severity": "low"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-012",
        "disease": "Influenza A(H1N1)",
        "country": "Norway",
        "location": None,
        "latitude": 60.4720,
        "longitude": 8.4689,
        "date_reported": date(2026, 1, 10),
        "cases": 142,
        "deaths": 0,
        "case_fatality_rate": 0.00,
        "priority_score": 2.1,
        "description": "Routine seasonal influenza monitoring showing H1N1 circulation in Norway.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-012",
        "raw_data": {"event_id": "SEED-2026-012", "type": "surveillance", "severity": "low"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-013",
        "disease": "Hepatitis A",
        "country": "Spain",
        "location": "Barcelona",
        "latitude": 41.3874,
        "longitude": 2.1686,
        "date_reported": date(2025, 12, 5),
        "cases": 78,
        "deaths": 0,
        "case_fatality_rate": 0.00,
        "priority_score": 1.8,
        "description": "Hepatitis A outbreak linked to contaminated food product in Barcelona region.",
        "source": "ECDC",
        "source_url": "https://ecdc.europa.eu/demo/seed-013",
        "raw_data": {"event_id": "SEED-2026-013", "type": "outbreak", "severity": "low"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-014",
        "disease": "Typhoid Fever",
        "country": "Pakistan",
        "location": "Karachi",
        "latitude": 24.8607,
        "longitude": 67.0011,
        "date_reported": date(2025, 12, 1),
        "cases": 234,
        "deaths": 3,
        "case_fatality_rate": 1.28,
        "priority_score": 1.5,
        "description": "Typhoid cases in Karachi linked to water supply contamination.",
        "source": "ProMED",
        "source_url": "https://promedmail.org/demo/seed-014",
        "raw_data": {"event_id": "SEED-2026-014", "type": "outbreak", "severity": "low"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-015",
        "disease": "Lassa Fever",
        "country": "Ghana",
        "location": "Accra",
        "latitude": 5.6037,
        "longitude": -0.1870,
        "date_reported": date(2026, 1, 18),
        "cases": 56,
        "deaths": 7,
        "case_fatality_rate": 12.50,
        "priority_score": 4.1,
        "description": "Lassa fever cases detected in Accra region with ongoing epidemiological investigation.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-015",
        "raw_data": {"event_id": "SEED-2026-015", "type": "outbreak", "severity": "medium"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-016",
        "disease": "Avian Influenza A(H5N1)",
        "country": "China",
        "location": "Shanghai",
        "latitude": 31.2304,
        "longitude": 121.4737,
        "date_reported": date(2026, 1, 24),
        "cases": 12,
        "deaths": 4,
        "case_fatality_rate": 33.33,
        "priority_score": 7.2,
        "description": "Human cases of H5N1 avian influenza reported in Shanghai with poultry exposure history.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-016",
        "raw_data": {"event_id": "SEED-2026-016", "type": "outbreak", "severity": "high"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-017",
        "disease": "Chikungunya",
        "country": "Thailand",
        "location": "Bangkok",
        "latitude": 13.7563,
        "longitude": 100.5018,
        "date_reported": date(2026, 1, 12),
        "cases": 687,
        "deaths": 1,
        "case_fatality_rate": 0.15,
        "priority_score": 3.2,
        "description": "Chikungunya outbreak in Bangkok metropolitan area during monsoon season.",
        "source": "ProMED",
        "source_url": "https://promedmail.org/demo/seed-017",
        "raw_data": {"event_id": "SEED-2026-017", "type": "outbreak", "severity": "medium-low"},
        "geocode_source": "seed",
    },
    {
        "beacon_event_id": "SEED-2026-018",
        "disease": "Meningococcal Meningitis",
        "country": "Niger",
        "location": "Niamey",
        "latitude": 13.5127,
        "longitude": 2.1126,
        "date_reported": date(2026, 1, 8),
        "cases": 178,
        "deaths": 19,
        "case_fatality_rate": 10.67,
        "priority_score": 5.1,
        "description": "Meningitis outbreak in Niamey during meningitis belt season, vaccination campaign ongoing.",
        "source": "WHO Beacon",
        "source_url": "https://who.int/beacon/demo/seed-018",
        "raw_data": {"event_id": "SEED-2026-018", "type": "outbreak", "severity": "medium"},
        "geocode_source": "seed",
    },
]


def create_seed_signals(db: Session):
    """Create seed signals for map visualization."""

    print("\n=== Seeding Demo Signals ===")

    # Check for existing signals by beacon_event_id
    existing_ids = {
        s.beacon_event_id for s in db.query(Signal.beacon_event_id).all()
    }

    # Filter out signals that already exist
    signals_to_create = [
        signal for signal in SEED_SIGNALS
        if signal["beacon_event_id"] not in existing_ids
    ]

    if not signals_to_create:
        print(f"All {len(SEED_SIGNALS)} seed signals already exist. Skipping seed.")
        return

    if len(signals_to_create) < len(SEED_SIGNALS):
        print(f"Found {len(SEED_SIGNALS) - len(signals_to_create)} existing signals. Creating {len(signals_to_create)} new signals...")
    else:
        print(f"Creating {len(signals_to_create)} seed signals...")

    # Create signals with geocoding metadata
    created_count = 0
    for signal_data in signals_to_create:
        # Calculate location_hash for caching
        location_hash = calculate_location_hash(
            signal_data['country'],
            signal_data.get('location')
        )

        # Create signal object
        signal = Signal(
            id=uuid.uuid4(),
            **signal_data,
            geocoded_at=datetime.utcnow(),
            location_hash=location_hash,
            triage_status="Pending Triage",
            current_status="New"
        )

        db.add(signal)
        created_count += 1

        # Log creation with priority indicator
        priority = signal_data['priority_score']
        priority_label = "🔴 CRITICAL" if priority >= 8 else "🟡 HIGH" if priority >= 5 else "🟢 MEDIUM" if priority >= 3 else "⚪ LOW"
        print(f"  {priority_label} - {signal_data['disease']} in {signal_data['country']} (Priority: {priority})")

    db.commit()
    print(f"\n✅ Seeded {created_count} signals successfully")
    print(f"\n📊 Coverage Summary:")
    print(f"  - Countries: {len(set(s['country'] for s in SEED_SIGNALS))}")
    print(f"  - Disease Types: {len(set(s['disease'] for s in SEED_SIGNALS))}")
    print(f"  - Date Range: {min(s['date_reported'] for s in SEED_SIGNALS)} to {max(s['date_reported'] for s in SEED_SIGNALS)}")
    print(f"  - Priority Range: {min(s['priority_score'] for s in SEED_SIGNALS):.1f} to {max(s['priority_score'] for s in SEED_SIGNALS):.1f}")


def main():
    """Main function to run the seed script."""
    print("=" * 60)
    print("GHI-PHA Signal Seeding Script")
    print("=" * 60)

    # Create tables if they don't exist
    Base.metadata.create_all(bind=engine)

    # Create database session
    db = SessionLocal()

    try:
        create_seed_signals(db)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        db.rollback()
        raise
    finally:
        db.close()

    print("=" * 60)
    print("\n💡 Next Steps:")
    print("  1. Verify signals in database: SELECT COUNT(*) FROM signals WHERE geocode_source='seed';")
    print("  2. Check map API: curl http://localhost:8000/api/v1/signals/map-data")
    print("  3. View in browser: http://localhost")
    print("=" * 60)


if __name__ == "__main__":
    main()
