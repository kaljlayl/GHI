"""
Disease Transmissibility Classification

Determines if a disease is communicable/transmissible for international surveillance.
Filters out non-communicable conditions like poisoning, accidents, and local incidents.
"""

from typing import Dict
from enum import Enum


class Transmissibility(Enum):
    """Disease transmissibility classification."""
    COMMUNICABLE = "communicable"  # Person-to-person or vector-borne
    NON_COMMUNICABLE = "non_communicable"  # Poisoning, accidents, chronic conditions
    UNKNOWN = "unknown"  # Needs AI classification


# Communicable diseases (international concern)
COMMUNICABLE_DISEASES = {
    # Viral infections
    "covid-19", "coronavirus", "sars", "mers", "influenza", "flu",
    "avian influenza", "h5n1", "h1n1", "h7n9", "bird flu",
    "smallpox", "monkeypox", "mpox",
    "ebola", "marburg", "lassa fever",
    "dengue", "chikungunya", "zika",
    "measles", "rubella", "mumps",
    "polio", "poliomyelitis",
    "yellow fever", "west nile",
    "hiv", "aids",
    "hepatitis", "rabies",
    "nipah", "hendra",

    # Bacterial infections
    "cholera", "plague", "tuberculosis", "tb",
    "meningitis", "diphtheria", "pertussis", "whooping cough",
    "anthrax", "typhoid", "typhus",
    "legionnaires", "legionellosis",

    # Parasitic diseases
    "malaria", "schistosomiasis", "leishmaniasis",
    "trypanosomiasis", "sleeping sickness",

    # Prion diseases
    "cjd", "creutzfeldt-jakob",
}

# Non-communicable conditions (should be filtered out)
NON_COMMUNICABLE_KEYWORDS = {
    "poisoning", "poison", "carbon monoxide",
    "accident", "industrial accident",
    "contamination", "toxic", "toxin",
    "food poisoning", "chemical exposure",
    "radiation", "nuclear",
    "drowning", "fire", "explosion",
    "heat stroke", "hypothermia",
    "cancer", "diabetes", "heart disease",
    "stroke", "burn", "burns",
    "injury", "injuries",
}


def is_communicable(disease_name: str) -> Dict[str, any]:
    """
    Determine if a disease is communicable/transmissible.

    Args:
        disease_name: Name of the disease to classify

    Returns:
        {
            "transmissibility": Transmissibility enum,
            "should_include": bool,
            "needs_ai_review": bool,
            "reason": str
        }
    """
    disease_lower = disease_name.lower().strip()

    # Check for non-communicable keywords first
    for keyword in NON_COMMUNICABLE_KEYWORDS:
        if keyword in disease_lower:
            return {
                "transmissibility": Transmissibility.NON_COMMUNICABLE,
                "should_include": False,
                "needs_ai_review": False,
                "reason": f"Contains non-communicable keyword: {keyword}"
            }

    # Check if it's a known communicable disease
    if disease_lower in COMMUNICABLE_DISEASES:
        return {
            "transmissibility": Transmissibility.COMMUNICABLE,
            "should_include": True,
            "needs_ai_review": False,
            "reason": "Known communicable disease"
        }

    # Check for partial matches
    for comm_disease in COMMUNICABLE_DISEASES:
        if comm_disease in disease_lower or disease_lower in comm_disease:
            return {
                "transmissibility": Transmissibility.COMMUNICABLE,
                "should_include": True,
                "needs_ai_review": False,
                "reason": f"Matches communicable disease: {comm_disease}"
            }

    # Unknown - needs AI classification (include by default, let AI filter later)
    return {
        "transmissibility": Transmissibility.UNKNOWN,
        "should_include": True,
        "needs_ai_review": True,
        "reason": "Unknown disease - requires AI classification"
    }
