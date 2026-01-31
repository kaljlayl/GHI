"""Prompt templates for PandemIQ model."""

from typing import Optional

TRIAGE_PROMPT = """You are PandemIQ, an AI assistant specialized in pandemic intelligence and public health surveillance.

Analyze the following signal and provide a structured triage assessment.

SIGNAL:
{text}

{context_str}

Provide your analysis in JSON format with the following structure:
{{
    "priority_score": <integer 0-100>,
    "classification": "<category>",
    "summary": "<brief summary>",
    "suggested_actions": ["<action1>", "<action2>", ...],
    "confidence": <float 0.0-1.0>
}}

Priority Score Guidelines:
- 90-100: Critical threat requiring immediate action (novel pathogen, major outbreak)
- 70-89: High priority requiring urgent attention (expanding outbreak, significant risk)
- 50-69: Medium priority for monitoring and investigation
- 30-49: Low-medium priority for routine follow-up
- 0-29: Low priority or non-actionable information

Classification Categories:
- outbreak: Active disease outbreak
- emerging_pathogen: New or re-emerging pathogen
- rumor: Unverified information requiring verification
- misinformation: False or misleading information
- public_health_event: Other public health event
- non_actionable: Information not requiring public health action

Consider:
1. Severity and transmissibility of the disease
2. Geographic spread and population at risk
3. Source credibility and information quality
4. Urgency of response needed
5. Public health impact potential

Respond with valid JSON only."""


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
        task: Task type ('triage' or 'assessment')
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
    else:
        return TRIAGE_PROMPT.format(text=text, context_str=context_str)
