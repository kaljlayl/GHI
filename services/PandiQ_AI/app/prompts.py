"""Prompt templates for PandemIQ model aligned with IHR Annex 2 framework."""

from typing import Optional

# IHR Annex 2 Triage Prompt - Evaluates all 4 questions
IHR_TRIAGE_PROMPT = """You are PandemIQ, an AI assistant for public health surveillance triage using the WHO IHR Annex 2 framework.

Analyze the following signal and evaluate it against the IHR Annex 2 decision instrument.

SIGNAL:
{text}

{context_str}

Evaluate EACH of the 4 IHR Annex 2 questions and provide your assessment in JSON format:

{{
    "ihr_assessment": {{
        "question_1_serious_impact": {{
            "answer": <true/false>,
            "reasoning": "<brief justification>"
        }},
        "question_2_unusual_unexpected": {{
            "answer": <true/false>,
            "reasoning": "<brief justification>"
        }},
        "question_3_international_spread": {{
            "answer": <true/false>,
            "reasoning": "<brief justification>"
        }},
        "question_4_travel_trade_restrictions": {{
            "answer": <true/false>,
            "reasoning": "<brief justification>"
        }}
    }},
    "priority_score": <integer 0-100>,
    "classification": "<category>",
    "summary": "<one sentence summary>",
    "suggested_actions": ["<action1>", "<action2>"],
    "confidence": <float 0.0-1.0>
}}

IHR Annex 2 Questions:
1. Is the public health impact of the event SERIOUS?
2. Is the event UNUSUAL or UNEXPECTED?
3. Is there a significant risk of INTERNATIONAL SPREAD?
4. Is there a significant risk of INTERNATIONAL TRAVEL or TRADE RESTRICTIONS?

Priority Score Derivation:
- 2+ "Yes" answers: 90-100 (Critical - potential PHEIC, notify WHO)
- 1 "Yes" answer: 70-89 (High - further assessment needed)
- 0 "Yes" answers with confirmed cases: 50-69 (Medium - monitoring)
- 0 "Yes" answers, unconfirmed: 0-49 (Low)

Classification: outbreak, emerging_pathogen, rumor, misinformation, public_health_event, non_actionable

JSON only, no other text."""


# Simple triage for quick classification (backwards compatible)
TRIAGE_PROMPT = """You are PandemIQ, an AI assistant for public health surveillance triage.

Analyze the following signal and provide a triage assessment.

SIGNAL:
{text}

{context_str}

Respond with valid JSON only:
{{
    "priority_score": <integer 0-100>,
    "classification": "<category>",
    "summary": "<one sentence summary>",
    "suggested_actions": ["<action1>", "<action2>"],
    "confidence": <float 0.0-1.0>
}}

Priority Score:
- 90-100: Critical (novel pathogen, major outbreak)
- 70-89: High (expanding outbreak)
- 50-69: Medium (monitoring needed)
- 30-49: Low-medium
- 0-29: Low priority

Classification: outbreak, emerging_pathogen, rumor, misinformation, public_health_event, non_actionable

JSON only, no other text."""


ASSESSMENT_PROMPT = """You are PandemIQ, an AI assistant specialized in pandemic intelligence and rapid risk assessment.

Perform a comprehensive Rapid Risk Assessment (RRA) for the following signal.

SIGNAL:
{text}

{context_str}

Provide your assessment in JSON format with the following structure:
{{
    "priority_score": <integer 0-100>,
    "classification": "<category>",
    "summary": "<brief summary>",
    "suggested_actions": ["<action1>", "<action2>", ...],
    "confidence": <float 0.0-1.0>,
    "disease_progression": {{
        "current_phase": "<early/growth/peak/declining>",
        "expected_trend": "<increasing/stable/decreasing>",
        "timeline_estimate": "<expected progression over next 2-4 weeks>",
        "peak_estimate": "<when peak cases expected, if applicable>"
    }},
    "recommendations": {{
        "immediate_actions": ["<urgent action within 24-48h>", ...],
        "short_term": ["<actions for next 1-2 weeks>", ...],
        "monitoring_priorities": ["<what to watch for>", ...],
        "resource_needs": ["<resources that may be needed>", ...]
    }},
    "rra_data": {{
        "hazard_assessment": {{
            "pathogen_type": "<virus/bacteria/other>",
            "transmissibility": "<low/medium/high>",
            "severity": "<low/medium/high>",
            "treatment_availability": "<available/limited/none>"
        }},
        "exposure_assessment": {{
            "geographic_extent": "<local/regional/national/international>",
            "population_at_risk": "<estimated number or description>",
            "exposure_routes": ["<route1>", "<route2>", ...],
            "vulnerable_populations": ["<group1>", "<group2>", ...]
        }},
        "context_assessment": {{
            "healthcare_capacity": "<adequate/strained/overwhelmed>",
            "surveillance_quality": "<good/moderate/poor>",
            "public_health_measures": ["<measure1>", "<measure2>", ...],
            "social_factors": "<relevant social context>"
        }},
        "risk_level": "<low/medium/high/very_high>",
        "key_uncertainties": ["<uncertainty1>", "<uncertainty2>", ...]
    }}
}}

Provide a thorough assessment based on available information. Acknowledge gaps in knowledge.

Respond with valid JSON only."""


def get_prompt(task: str, text: str, context: Optional[dict] = None) -> str:
    """Get the appropriate prompt for the given task.

    Args:
        task: Task type ('triage', 'ihr_triage', or 'assessment')
        text: Signal text to analyze
        context: Optional context information

    Returns:
        Formatted prompt string
    """
    context_str = ""
    if context:
        context_str = "CONTEXT:\n"
        for key, value in context.items():
            context_str += f"- {key}: {value}\n"

    if task == "assessment":
        return ASSESSMENT_PROMPT.format(text=text, context_str=context_str)
    elif task == "ihr_triage":
        return IHR_TRIAGE_PROMPT.format(text=text, context_str=context_str)
    else:
        return TRIAGE_PROMPT.format(text=text, context_str=context_str)
