"""Synthesize text signals from tabular data for validation, aligned with IHR Annex 2."""

import csv
import json
import random
from pathlib import Path
from typing import List, Dict, Any

# Pathogen Config for IHR Assessment logic
PATHOGEN_CONFIG = {
    'nipah': {'serious': True, 'unusual': True, 'spread': False, 'trade': False},
    'ebola': {'serious': True, 'unusual': True, 'spread': True, 'trade': True},
    'marburg': {'serious': True, 'unusual': True, 'spread': True, 'trade': True},
    'mers': {'serious': True, 'unusual': True, 'spread': True, 'trade': False},
    'cholera': {'serious': True, 'unusual': False, 'spread': True, 'trade': True}, # Trade due to food/water
    'yellow fever': {'serious': True, 'unusual': False, 'spread': True, 'trade': True}, # Vaccination certs
    'monkeypox': {'serious': False, 'unusual': True, 'spread': True, 'trade': False},
    'measles': {'serious': False, 'unusual': False, 'spread': True, 'trade': False},
    'meningitis': {'serious': True, 'unusual': False, 'spread': False, 'trade': False},
    'lassa fever': {'serious': True, 'unusual': True, 'spread': False, 'trade': False},
    'foodborne': {'serious': False, 'unusual': False, 'spread': False, 'trade': True}, # Trade restrictions likely
}

def calculate_ihr_scores(disease: str, is_confirmed: bool, is_fatal: bool, case_count: int, location: str) -> Dict[str, Any]:
    """Determine IHR answers and priority score based on disease characteristics."""
    disease_lower = disease.lower()
    
    # Default configs
    config = {'serious': False, 'unusual': False, 'spread': False, 'trade': False}
    
    # Match fuzzy name
    for key, val in PATHOGEN_CONFIG.items():
        if key in disease_lower:
            config = val.copy()
            break
            
    # Dynamic adjustments
    if is_fatal:
        config['serious'] = True
    if case_count > 100:
        config['serious'] = True
    if not is_confirmed:
        # Unconfirmed rumors might be less "serious" implicitly until confirmed, 
        # but for Triage we assess potential. 
        # However, for priority score calculation, unconfirmed takes a hit.
        pass

    # Questions
    # Q1: Serious Public Health Impact
    q1 = config['serious']
    
    # Q2: Unusual or Unexpected
    q2 = config['unusual']
    
    # Q3: Risk of International Spread
    q3 = config['spread']
    # Boost if border region or large outbreak
    if "border" in location.lower() or case_count > 50:
        q3 = True

    # Q4: Risk of Travel/Trade Restrictions
    q4 = config['trade']

    yes_count = sum([q1, q2, q3, q4])
    
    # Priority Score Derivation (IHR Annex 2 Logic)
    # 2+ Yes -> Critical (90-100)
    # 1 Yes -> High (70-89)
    # 0 Yes + Confirmed -> Medium (50-69)
    # 0 Yes + Unconfirmed -> Low (0-49)
    
    if yes_count >= 2:
        priority = random.randint(90, 100)
    elif yes_count == 1:
        priority = random.randint(70, 89)
    else:
        if is_confirmed:
            priority = random.randint(50, 69)
        else:
            priority = random.randint(10, 49)

    return {
        "ihr_assessment": {
            "question_1_serious_impact": {
                "answer": q1,
                "reasoning": "High case fatality rate or pathogen virulence" if q1 else "Routine containment likely sufficient"
            },
            "question_2_unusual_unexpected": {
                "answer": q2,
                "reasoning": "Emerging or novel pathogen" if q2 else "Endemic or common occurrence"
            },
            "question_3_international_spread": {
                "answer": q3,
                "reasoning": "High transmissibility or cross-border potential" if q3 else "Local containment probable"
            },
            "question_4_travel_trade_restrictions": {
                "answer": q4,
                "reasoning": "Risk of trade embargos or travel bans" if q4 else "Unlikely to trigger restrictions"
            }
        },
        "priority_score": priority
    }


def synthesize_nipah(input_file: Path) -> List[Dict[str, Any]]:
    signals = []
    if not input_file.exists(): return signals
        
    with open(input_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Nipah context
            text = (
                f"URGENT NOTIFICATION: New confirmed case of Nipah Virus detected in {row.get('Location', 'Unknown')}, "
                f"{row.get('District', '')}, {row.get('State', '')}. "
                f"Patient: {row.get('Age_Group', '?')}y {row.get('Gender', 'M/F')}, {row.get('Occupation', 'unknown')}. "
                f"Status: {row.get('Status_Jan21', 'Unknown')}. "
                f"Exposure: {row.get('Exposure_Source', 'Investigating')}."
            )
            
            is_fatal = "Died" in row.get('Status_Jan21', '')
            ihr = calculate_ihr_scores("nipah", True, is_fatal, 1, row.get('State', ''))
            
            signals.append({
                "id": row.get('Case_ID', f"nipah_{random.randint(1000,9999)}"),
                "text": text,
                "classification": "emerging_pathogen",
                "priority_score": ihr['priority_score'],
                "ihr_assessment": ihr['ihr_assessment'],
                "metadata": row
            })
    return signals


def synthesize_monkeypox(input_file: Path) -> List[Dict[str, Any]]:
    signals = []
    if not input_file.exists(): return signals
        
    with open(input_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            status = row.get('Status', 'suspected').lower()
            city = row.get('City', 'Unknown')
            country = row.get('Country', 'Unknown')
            text = (
                f"Health Alert: {status.title()} Monkeypox case reported in {city}, {country}. "
                f"Symptoms: {row.get('Symptoms', 'unspecified')}. "
                f"Hospitalized: {row.get('Hospitalised (Y/N/NA)', 'Unknown')}."
            )
            
            is_confirmed = status == "confirmed"
            ihr = calculate_ihr_scores("monkeypox", is_confirmed, False, 1, country)
            
            signals.append({
                "id": f"mpox_{i}",
                "text": text,
                "classification": "outbreak" if is_confirmed else "rumor",
                "priority_score": ihr['priority_score'],
                "ihr_assessment": ihr['ihr_assessment'],
                "metadata": row
            })
    return signals


def synthesize_nigeria(input_file: Path) -> List[Dict[str, Any]]:
    signals = []
    if not input_file.exists(): return signals
        
    with open(input_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            disease = row.get('disease', 'Unknown')
            outcome = row.get('report_outcome', 'Unconfirmed')
            status = row.get('health_status', 'Alive')
            
            text = (
                f"Incident Report: {outcome} case of {disease} in {row.get('settlement', '')}, {row.get('state', '')}, Nigeria. "
                f"Status: {status}. Date: {row.get('report_date', 'Unknown')}."
            )
            
            is_confirmed = str(outcome).lower() == "confirmed"
            is_fatal = str(status).lower() == "dead"
            
            ihr = calculate_ihr_scores(disease, is_confirmed, is_fatal, 1, "Nigeria")
            
            signals.append({
                "id": f"nga_{i}",
                "text": text,
                "classification": "outbreak" if is_confirmed else "rumor",
                "priority_score": ihr['priority_score'],
                "ihr_assessment": ihr['ihr_assessment'],
                "metadata": row
            })
    return signals


def synthesize_ebola(input_file: Path) -> List[Dict[str, Any]]:
    signals = []
    if not input_file.exists(): return signals
    
    with open(input_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            cases = float(row.get('Cumulative no. of confirmed, probable and suspected cases', 0) or 0)
            deaths = float(row.get('Cumulative no. of confirmed, probable and suspected deaths', 0) or 0)
            country = row.get('Country', 'Unknown')
            
            text = (
                f"WHO SitRep Ebola: As of {row.get('Date', 'Unknown')}, {country} reports {int(cases)} cumulative cases "
                f"and {int(deaths)} deaths. Active transmission continues."
            )
            
            # Ebola is always critical/serious/unusual
            ihr = calculate_ihr_scores("ebola", True, deaths > 0, int(cases), country)
            
            signals.append({
                "id": f"ebola_{i}",
                "text": text,
                # Ebola is definitely an outbreak/emerging pathogen
                "classification": "emerging_pathogen",
                "priority_score": ihr['priority_score'],
                "ihr_assessment": ihr['ihr_assessment'],
                "metadata": row
            })
    return signals


def synthesize_mers(input_file: Path) -> List[Dict[str, Any]]:
    signals = []
    if not input_file.exists(): return signals
        
    with open(input_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            cases = int(row.get('New Cases', 0))
            if cases == 0: continue
            
            region = row.get('Region', 'Unknown')
            text = (
                f"MERS-CoV Update (Week {row.get('Week', '')}, {row.get('Year', '')}): "
                f"{cases} new confirmed cases in {region}. Isolation protocols active."
            )
            
            ihr = calculate_ihr_scores("mers", True, False, cases, region)
            
            signals.append({
                "id": f"mers_{i}",
                "text": text,
                "classification": "outbreak",
                "priority_score": ihr['priority_score'],
                "ihr_assessment": ihr['ihr_assessment'],
                "metadata": row
            })
    return signals


def synthesize_foodborne(input_file: Path) -> List[Dict[str, Any]]:
    signals = []
    if not input_file.exists(): return signals
        
    with open(input_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            pathogen = row.get('Species', 'Unknown')
            text = (
                f"Food Safety Alert: {pathogen} outbreak linked to {row.get('Food', 'food source')}. "
                f"Location: {row.get('Location', '')}, {row.get('State', '')}. "
                f"Illnesses: {row.get('Illnesses', 0)}, Deaths: {row.get('Fatalities', 0)}."
            )
            
            deaths = int(row.get('Fatalities', 0) or 0)
            ihr = calculate_ihr_scores("foodborne", True, deaths > 0, int(row.get('Illnesses', 0)), "USA")
            
            signals.append({
                "id": f"food_{i}",
                "text": text,
                "classification": "public_health_event",
                "priority_score": ihr['priority_score'],
                "ihr_assessment": ihr['ihr_assessment'],
                "metadata": row
            })
    return signals


def create_synthetic_dataset():
    all_signals = []
    
    print("Synthesizing Nipah...")
    all_signals.extend(synthesize_nipah(Path("validation_data/nipah_wb_2026_cases.csv")))
    
    print("Synthesizing Monkeypox...")
    all_signals.extend(synthesize_monkeypox(Path("validation_data/monkeypox/Monkeypox.csv")))
    
    print("Synthesizing Nigeria...")
    all_signals.extend(synthesize_nigeria(Path("validation_data/nigeria/meningitis_dataset.csv")))

    print("Synthesizing Ebola...")
    all_signals.extend(synthesize_ebola(Path("validation_data/ebola/ebola_2014_2016_clean.csv")))

    print("Synthesizing MERS...")
    all_signals.extend(synthesize_mers(Path("validation_data/mers/weekly_clean.csv")))

    print("Synthesizing Foodborne...")
    all_signals.extend(synthesize_foodborne(Path("validation_data/foodborne/outbreaks.csv")))

    output_file = Path("validation_data/multisource_synthetic_signals.json")
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(all_signals, f, indent=2)
        
    print(f"Synthesized {len(all_signals)} total signals to {output_file}")
    
    # Subsets
    random.shuffle(all_signals)
    
    # Training set for Fine-Tuning (10k)
    train_set = all_signals[:10000]
    with open("validation_data/training_set_10k.json", "w") as f:
        json.dump(train_set, f, indent=2)
    print(f"Created training set of {len(train_set)} signals")
        
    # Validation subsets (disjoint from training)
    val_set = all_signals[10000:]
    phase1 = val_set[:25]
    phase2 = val_set[25:50] 
    
    with open("validation_data/phase_i_subset.json", "w") as f:
        json.dump(phase1, f, indent=2)
    with open("validation_data/phase_ii_subset.json", "w") as f:
        json.dump(phase2, f, indent=2)
    print(f"Created Phase I & II validation subsets (from remaining {len(val_set)} signals)")

if __name__ == "__main__":
    create_synthetic_dataset()
