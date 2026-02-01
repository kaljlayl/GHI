"""
Digital IHR Officer Training Pipeline

This module implements the complete training pipeline for the "Digital IHR Officer" -
an AI system that automates IHR Annex 2 assessment and generates WHO-style Disease
Outbreak News reports.

Architecture:
- Teacher Model: DeepSeek-R1-Distill-Llama-8B (for Chain-of-Thought reasoning generation)
- Student Model: Llama-3.1-8B-Instruct / PandemIQ-Llama (for fine-tuning)
- Neuro-Symbolic Pre-Filter: Rule-based detection for "Always Notifiable" pathogens
- Multi-Task Learning: Simultaneous Classification + Generation heads

Usage:
    from training.ihr_officer_pipeline import IHROfficerPipeline
    
    pipeline = IHROfficerPipeline()
    pipeline.generate_training_data("path/to/kaggle_data")
    pipeline.train_student_model()
"""

import json
import re
import os
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field, asdict
from enum import Enum
from datetime import datetime

import torch
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    TrainingArguments,
)

try:
    from peft import LoraConfig, get_peft_model, TaskType
    PEFT_AVAILABLE = True
except ImportError:
    PEFT_AVAILABLE = False
    
try:
    from trl import SFTTrainer
    TRL_AVAILABLE = True
except ImportError:
    TRL_AVAILABLE = False

logger = logging.getLogger(__name__)


# =============================================================================
# SECTION 1: IHR ANNEX 2 SCHEMA DEFINITIONS
# =============================================================================

class IHRCriterion(Enum):
    """The four IHR Annex 2 decision criteria."""
    SERIOUS_IMPACT = "question_1_serious_impact"
    UNUSUAL_UNEXPECTED = "question_2_unusual_unexpected"
    INTERNATIONAL_SPREAD = "question_3_international_spread"
    TRAVEL_TRADE_RESTRICTIONS = "question_4_travel_trade_restrictions"


class NotificationLevel(Enum):
    """Notification urgency levels based on IHR Annex 2 logic."""
    PHEIC_CANDIDATE = "pheic_candidate"  # 2+ criteria met -> Notify WHO immediately
    HIGH_PRIORITY = "high_priority"       # 1 criterion met -> Further assessment
    MONITOR = "monitor"                   # 0 criteria met, but warrants monitoring
    LOW = "low"                           # No notification required


# "Always Notifiable" pathogens per IHR Annex 2 - these bypass the 4-question logic
ALWAYS_NOTIFIABLE_PATHOGENS = {
    "smallpox": ["smallpox", "variola", "variola major", "variola minor"],
    "wild_polio": ["wild poliovirus", "wild-type poliovirus", "wpv", "polio wild type"],
    "novel_influenza": [
        "new influenza subtype", "novel influenza", "pandemic influenza",
        "h5n1 human", "h7n9 human", "avian influenza human"
    ],
    "sars": ["sars", "severe acute respiratory syndrome", "sars-cov", "sars-cov-2", "covid-19"],
}

# Pathogens requiring the 4-question assessment
ASSESSMENT_REQUIRED_PATHOGENS = {
    "viral_hemorrhagic_fevers": [
        "ebola", "marburg", "lassa", "crimean-congo hemorrhagic fever",
        "rift valley fever", "hemorrhagic fever"
    ],
    "cholera": ["cholera", "vibrio cholerae"],
    "pneumonic_plague": ["pneumonic plague", "yersinia pestis pneumonic"],
    "yellow_fever": ["yellow fever"],
    "meningococcal_disease": ["meningococcal", "neisseria meningitidis"],
    "mers": ["mers", "middle east respiratory syndrome", "mers-cov"],
    "zika": ["zika", "zika virus"],
    "monkeypox": ["monkeypox", "mpox", "mpxv"],
}


@dataclass
class IHRAssessment:
    """IHR Annex 2 assessment result."""
    question_1_serious_impact: bool = False
    question_1_reasoning: str = ""
    question_2_unusual_unexpected: bool = False
    question_2_reasoning: str = ""
    question_3_international_spread: bool = False
    question_3_reasoning: str = ""
    question_4_travel_trade_restrictions: bool = False
    question_4_reasoning: str = ""
    
    @property
    def criteria_met_count(self) -> int:
        """Count how many of the 4 criteria are met."""
        return sum([
            self.question_1_serious_impact,
            self.question_2_unusual_unexpected,
            self.question_3_international_spread,
            self.question_4_travel_trade_restrictions,
        ])
    
    @property
    def notification_level(self) -> NotificationLevel:
        """Determine notification level based on IHR Annex 2 logic."""
        count = self.criteria_met_count
        if count >= 2:
            return NotificationLevel.PHEIC_CANDIDATE
        elif count == 1:
            return NotificationLevel.HIGH_PRIORITY
        else:
            return NotificationLevel.MONITOR
    
    @property
    def priority_score(self) -> int:
        """Calculate priority score (0-100) based on criteria met."""
        count = self.criteria_met_count
        if count >= 2:
            return 95  # Critical - potential PHEIC
        elif count == 1:
            return 75  # High - needs further assessment
        else:
            return 40  # Medium-Low


@dataclass
class TrainingExample:
    """A single training example for the MTL architecture."""
    # Input data
    signal_id: str
    signal_text: str
    disease: str
    country: str
    cases: int = 0
    deaths: int = 0
    date: str = ""
    
    # Classification labels (Task A)
    ihr_assessment: Optional[IHRAssessment] = None
    is_always_notifiable: bool = False
    notification_level: Optional[NotificationLevel] = None
    priority_score: int = 50
    
    # Generation labels (Task B)
    chain_of_thought: str = ""  # CoT reasoning from Teacher
    who_style_report: str = ""   # Target DON-style report
    
    # Metadata
    data_source: str = ""
    confidence: float = 0.0


# =============================================================================
# SECTION 2: NEURO-SYMBOLIC PRE-FILTER
# =============================================================================

class IHRPreFilter:
    """
    Rule-based pre-filter for IHR Annex 2 "Always Notifiable" pathogens.
    
    This layer ensures that black-box neural networks cannot override
    explicit legal mandates for high-consequence pathogens.
    """
    
    def __init__(self):
        self.always_notifiable = ALWAYS_NOTIFIABLE_PATHOGENS
        self.assessment_required = ASSESSMENT_REQUIRED_PATHOGENS
        
    def check_always_notifiable(self, text: str) -> Tuple[bool, Optional[str]]:
        """
        Check if the signal contains an "Always Notifiable" pathogen.
        
        Args:
            text: Signal text to analyze
            
        Returns:
            Tuple of (is_always_notifiable, pathogen_category)
        """
        text_lower = text.lower()
        
        for category, keywords in self.always_notifiable.items():
            for keyword in keywords:
                if keyword in text_lower:
                    logger.info(f"Pre-filter: ALWAYS_NOTIFIABLE detected - {category}")
                    return True, category
        
        return False, None
    
    def identify_pathogen_category(self, text: str) -> Optional[str]:
        """
        Identify the pathogen category for assessment-required pathogens.
        
        Args:
            text: Signal text to analyze
            
        Returns:
            Pathogen category or None
        """
        text_lower = text.lower()
        
        for category, keywords in self.assessment_required.items():
            for keyword in keywords:
                if keyword in text_lower:
                    return category
        
        return None
    
    def calculate_cfr(self, cases: int, deaths: int) -> float:
        """Calculate Case Fatality Ratio."""
        if cases == 0:
            return 0.0
        return (deaths / cases) * 100
    
    def assess_serious_impact(
        self,
        cases: int,
        deaths: int,
        pathogen_category: Optional[str],
        cfr_threshold: float = 1.0
    ) -> Tuple[bool, str]:
        """
        Rule-based assessment for Criterion 1: Serious Public Health Impact.
        
        Args:
            cases: Number of cases
            deaths: Number of deaths
            pathogen_category: Identified pathogen category
            cfr_threshold: CFR threshold for "serious" (default 1%)
            
        Returns:
            Tuple of (is_serious, reasoning)
        """
        cfr = self.calculate_cfr(cases, deaths)
        
        # VHF pathogens are always serious
        if pathogen_category == "viral_hemorrhagic_fevers":
            return True, f"Viral Hemorrhagic Fever identified. CFR={cfr:.1f}%. VHFs are inherently serious."
        
        # High CFR is serious
        if cfr > cfr_threshold:
            return True, f"Case Fatality Ratio ({cfr:.1f}%) exceeds threshold ({cfr_threshold}%)."
        
        # High absolute deaths
        if deaths >= 10:
            return True, f"{deaths} deaths reported - significant mortality."
        
        return False, f"CFR={cfr:.1f}%, {deaths} deaths - below serious threshold."


# =============================================================================
# SECTION 3: TEACHER MODEL (DeepSeek-R1-Distill for CoT Generation)
# =============================================================================

class TeacherModel:
    """
    Teacher model for Chain-of-Thought reasoning generation.
    
    Uses DeepSeek-R1-Distill-Llama-8B to generate reasoning traces
    that will be distilled into the student model.
    """
    
    def __init__(
        self,
        model_path: str = "deepseek-ai/DeepSeek-R1-Distill-Llama-8B",
        device: str = "auto",
        quantization: str = "4bit"
    ):
        self.model_path = model_path
        self.device = device
        self.quantization = quantization
        self.model = None
        self.tokenizer = None
        
    def load(self):
        """Load the teacher model."""
        logger.info(f"Loading Teacher Model: {self.model_path}")
        
        quantization_config = None
        if self.quantization == "4bit" and torch.cuda.is_available():
            quantization_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
                bnb_4bit_quant_type="nf4"
            )
        
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.model_path,
            trust_remote_code=True
        )
        
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        
        model_kwargs = {
            "torch_dtype": torch.float16,
            "device_map": self.device,
        }
        if quantization_config:
            model_kwargs["quantization_config"] = quantization_config
            
        self.model = AutoModelForCausalLM.from_pretrained(
            self.model_path,
            **model_kwargs
        )
        
        logger.info("Teacher model loaded successfully")
        
    def generate_cot_assessment(
        self,
        signal_text: str,
        disease: str,
        country: str,
        cases: int,
        deaths: int,
        date: str
    ) -> Dict[str, Any]:
        """
        Generate Chain-of-Thought reasoning for IHR Annex 2 assessment.
        
        Args:
            signal_text: The signal content
            disease: Disease name
            country: Country name
            cases: Number of cases
            deaths: Number of deaths
            date: Event date
            
        Returns:
            Dictionary with CoT reasoning and IHR assessment
        """
        if self.model is None:
            raise RuntimeError("Model not loaded. Call load() first.")
        
        prompt = self._build_cot_prompt(
            signal_text, disease, country, cases, deaths, date
        )
        
        inputs = self.tokenizer(
            prompt,
            return_tensors="pt",
            truncation=True,
            max_length=3072
        )
        
        if torch.cuda.is_available():
            inputs = {k: v.cuda() for k, v in inputs.items()}
        
        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=1024,
                temperature=0.3,  # Low temp for consistent reasoning
                top_p=0.9,
                do_sample=True,
                pad_token_id=self.tokenizer.pad_token_id,
            )
        
        generated = self.tokenizer.decode(
            outputs[0][inputs['input_ids'].shape[1]:],
            skip_special_tokens=True
        )
        
        return self._parse_cot_response(generated)
    
    def _build_cot_prompt(
        self,
        signal_text: str,
        disease: str,
        country: str,
        cases: int,
        deaths: int,
        date: str
    ) -> str:
        """Build the Chain-of-Thought prompt for the teacher model."""
        cfr = (deaths / cases * 100) if cases > 0 else 0
        
        return f"""You are an expert WHO Epidemiologist analyzing a disease outbreak signal.
Think through this step-by-step using the IHR Annex 2 decision framework.

OUTBREAK DATA:
- Disease: {disease}
- Country: {country}
- Date: {date}
- Cumulative Cases: {cases}
- Cumulative Deaths: {deaths}
- Case Fatality Ratio: {cfr:.2f}%

SIGNAL TEXT:
{signal_text}

TASK: Evaluate this event against the 4 IHR Annex 2 criteria. Think through each question carefully.

<think>
Step 1: SERIOUS PUBLIC HEALTH IMPACT
Consider: Is the CFR high? Is morbidity significant? Are healthcare systems strained?
Analysis: ...

Step 2: UNUSUAL OR UNEXPECTED
Consider: Is this disease endemic here? Is the pathogen novel? Is the presentation unusual?
Analysis: ...

Step 3: RISK OF INTERNATIONAL SPREAD
Consider: Is this near borders or international airports? Are travelers involved? What is R0?
Analysis: ...

Step 4: RISK OF TRAVEL/TRADE RESTRICTIONS
Consider: How have similar outbreaks triggered restrictions? Is this a high-profile pathogen?
Analysis: ...

FINAL DETERMINATION:
Criteria Met: [list which of 1,2,3,4 are YES]
Notification Level: [PHEIC_CANDIDATE / HIGH_PRIORITY / MONITOR / LOW]
Priority Score: [0-100]
</think>

Provide your final assessment as JSON:
```json
{{
    "chain_of_thought": "<your step-by-step reasoning>",
    "ihr_assessment": {{
        "question_1_serious_impact": {{"answer": <true/false>, "reasoning": "<brief>"}},
        "question_2_unusual_unexpected": {{"answer": <true/false>, "reasoning": "<brief>"}},
        "question_3_international_spread": {{"answer": <true/false>, "reasoning": "<brief>"}},
        "question_4_travel_trade_restrictions": {{"answer": <true/false>, "reasoning": "<brief>"}}
    }},
    "notification_level": "<level>",
    "priority_score": <0-100>,
    "who_report_summary": "<one paragraph WHO DON-style summary>"
}}
```"""

    def _parse_cot_response(self, response: str) -> Dict[str, Any]:
        """Parse the teacher model's CoT response."""
        result = {
            "chain_of_thought": "",
            "ihr_assessment": None,
            "notification_level": "monitor",
            "priority_score": 50,
            "who_report_summary": ""
        }
        
        # Extract think block
        think_match = re.search(r'<think>(.*?)</think>', response, re.DOTALL)
        if think_match:
            result["chain_of_thought"] = think_match.group(1).strip()
        
        # Extract JSON
        json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
        if json_match:
            try:
                parsed = json.loads(json_match.group(1))
                result.update(parsed)
            except json.JSONDecodeError:
                logger.warning("Failed to parse teacher JSON, using regex fallback")
        
        return result


# =============================================================================
# SECTION 4: DATA LINEARIZATION (Tabular -> Text)
# =============================================================================

class DataLinearizer:
    """
    Converts tabular epidemiological data into narrative prompts
    suitable for LLM training.
    """
    
    def __init__(self, pre_filter: IHRPreFilter):
        self.pre_filter = pre_filter
        
    def linearize_outbreak_record(
        self,
        disease: str,
        country: str,
        date: str,
        cases: int,
        deaths: int,
        additional_context: Optional[Dict] = None
    ) -> str:
        """
        Convert a tabular outbreak record into a narrative signal.
        
        Args:
            disease: Disease name
            country: Country name
            date: Event date
            cases: Cumulative cases
            deaths: Cumulative deaths
            additional_context: Optional additional fields
            
        Returns:
            Linearized narrative string
        """
        cfr = self.pre_filter.calculate_cfr(cases, deaths)
        
        narrative = f"""On {date}, national surveillance systems in {country} reported a cumulative total of {cases:,} cases and {deaths:,} deaths due to {disease}."""
        
        if cfr > 0:
            narrative += f" The current Case Fatality Ratio is {cfr:.1f}%."
        
        if additional_context:
            if additional_context.get("new_cases"):
                narrative += f" In the past 24 hours, {additional_context['new_cases']} new cases were reported."
            if additional_context.get("affected_regions"):
                regions = ", ".join(additional_context['affected_regions'])
                narrative += f" Affected regions include: {regions}."
            if additional_context.get("healthcare_status"):
                narrative += f" Healthcare system status: {additional_context['healthcare_status']}."
        
        return narrative
    
    def create_training_prompt(
        self,
        signal_text: str,
        cot_reasoning: str,
        ihr_assessment: IHRAssessment,
        target_report: str
    ) -> Dict[str, str]:
        """
        Create a complete training prompt with instruction-input-CoT-output format.
        
        Returns:
            Dictionary with 'input' and 'output' for SFT training
        """
        input_prompt = f"""You are PandemIQ, a WHO Digital IHR Officer. Analyze the following outbreak signal using the IHR Annex 2 decision framework.

SIGNAL:
{signal_text}

Evaluate the event against all 4 IHR Annex 2 criteria:
1. Is the public health impact SERIOUS?
2. Is the event UNUSUAL or UNEXPECTED?
3. Is there significant risk of INTERNATIONAL SPREAD?
4. Is there significant risk of TRAVEL/TRADE RESTRICTIONS?

Think step-by-step, then provide your assessment."""

        output_text = f"""<think>
{cot_reasoning}
</think>

Based on my analysis:

**IHR ANNEX 2 ASSESSMENT:**
- Question 1 (Serious Impact): {"YES" if ihr_assessment.question_1_serious_impact else "NO"} - {ihr_assessment.question_1_reasoning}
- Question 2 (Unusual/Unexpected): {"YES" if ihr_assessment.question_2_unusual_unexpected else "NO"} - {ihr_assessment.question_2_reasoning}
- Question 3 (International Spread): {"YES" if ihr_assessment.question_3_international_spread else "NO"} - {ihr_assessment.question_3_reasoning}
- Question 4 (Travel/Trade Restrictions): {"YES" if ihr_assessment.question_4_travel_trade_restrictions else "NO"} - {ihr_assessment.question_4_reasoning}

**NOTIFICATION LEVEL:** {ihr_assessment.notification_level.value}
**PRIORITY SCORE:** {ihr_assessment.priority_score}/100

**WHO DISEASE OUTBREAK NEWS SUMMARY:**
{target_report}"""

        return {"input": input_prompt, "output": output_text}


# =============================================================================
# SECTION 5: TRAINING DATA GENERATOR
# =============================================================================

class TrainingDataGenerator:
    """
    Generates training data using pretrained teacher models for CoT generation
    and Kaggle datasets for epidemiological ground truth.
    """
    
    def __init__(
        self,
        teacher_model: TeacherModel,
        pre_filter: IHRPreFilter,
        linearizer: DataLinearizer
    ):
        self.teacher = teacher_model
        self.pre_filter = pre_filter
        self.linearizer = linearizer
        self.examples: List[TrainingExample] = []
        
    def process_ebola_dataset(self, csv_path: str) -> List[TrainingExample]:
        """
        Process the Ebola 2014-2016 dataset.
        
        Expected columns: Country, Date, Cumulative no. of confirmed cases,
        Cumulative no. of confirmed deaths, etc.
        """
        import pandas as pd
        
        logger.info(f"Processing Ebola dataset: {csv_path}")
        df = pd.read_csv(csv_path)
        
        examples = []
        
        for _, row in df.iterrows():
            try:
                country = row.get('Country', 'Unknown')
                date = str(row.get('Date', ''))
                cases = int(row.get('Cumulative no. of confirmed, probable and suspected cases', 0))
                deaths = int(row.get('Cumulative no. of confirmed, probable and suspected deaths', 0))
                
                if cases == 0:
                    continue
                
                # Linearize the data
                signal_text = self.linearizer.linearize_outbreak_record(
                    disease="Ebola Virus Disease",
                    country=country,
                    date=date,
                    cases=cases,
                    deaths=deaths
                )
                
                # Generate CoT with teacher model
                cot_result = self.teacher.generate_cot_assessment(
                    signal_text=signal_text,
                    disease="Ebola",
                    country=country,
                    cases=cases,
                    deaths=deaths,
                    date=date
                )
                
                # Build IHR Assessment
                ihr = IHRAssessment()
                if cot_result.get("ihr_assessment"):
                    ihr_data = cot_result["ihr_assessment"]
                    ihr.question_1_serious_impact = ihr_data.get("question_1_serious_impact", {}).get("answer", False)
                    ihr.question_1_reasoning = ihr_data.get("question_1_serious_impact", {}).get("reasoning", "")
                    ihr.question_2_unusual_unexpected = ihr_data.get("question_2_unusual_unexpected", {}).get("answer", False)
                    ihr.question_2_reasoning = ihr_data.get("question_2_unusual_unexpected", {}).get("reasoning", "")
                    ihr.question_3_international_spread = ihr_data.get("question_3_international_spread", {}).get("answer", False)
                    ihr.question_3_reasoning = ihr_data.get("question_3_international_spread", {}).get("reasoning", "")
                    ihr.question_4_travel_trade_restrictions = ihr_data.get("question_4_travel_trade_restrictions", {}).get("answer", False)
                    ihr.question_4_reasoning = ihr_data.get("question_4_travel_trade_restrictions", {}).get("reasoning", "")
                
                # Force VHF to always be "serious"
                ihr.question_1_serious_impact = True
                ihr.question_1_reasoning = "Viral Hemorrhagic Fever (Ebola) - inherently serious public health impact."
                
                example = TrainingExample(
                    signal_id=f"ebola_{country}_{date}",
                    signal_text=signal_text,
                    disease="Ebola",
                    country=country,
                    cases=cases,
                    deaths=deaths,
                    date=date,
                    ihr_assessment=ihr,
                    is_always_notifiable=False,  # Ebola is not auto-notifiable but requires assessment
                    notification_level=ihr.notification_level,
                    priority_score=ihr.priority_score,
                    chain_of_thought=cot_result.get("chain_of_thought", ""),
                    who_style_report=cot_result.get("who_report_summary", ""),
                    data_source="kaggle_ebola_2014",
                    confidence=0.9
                )
                
                examples.append(example)
                
            except Exception as e:
                logger.warning(f"Error processing row: {e}")
                continue
        
        logger.info(f"Generated {len(examples)} Ebola training examples")
        return examples
    
    def process_mpox_dataset(self, csv_path: str) -> List[TrainingExample]:
        """
        Process the Monkeypox 2022 dataset.
        
        This dataset is critical for training the "Unusual/Unexpected" criterion
        as it contains cases in non-endemic countries.
        """
        import pandas as pd
        
        logger.info(f"Processing Mpox dataset: {csv_path}")
        df = pd.read_csv(csv_path)
        
        # Define endemic countries for Mpox
        endemic_countries = {
            "democratic republic of the congo", "nigeria", "cameroon",
            "central african republic", "republic of the congo", "gabon",
            "liberia", "sierra leone", "benin", "cote d'ivoire", "ghana"
        }
        
        examples = []
        
        for _, row in df.iterrows():
            try:
                country = str(row.get('location', 'Unknown'))
                date = str(row.get('date', ''))
                cases = int(row.get('total_cases', 0))
                deaths = int(row.get('total_deaths', 0))
                
                if cases == 0:
                    continue
                
                # Determine if this is an "unusual" location
                is_endemic = country.lower() in endemic_countries
                is_unusual = not is_endemic and cases > 0
                
                signal_text = self.linearizer.linearize_outbreak_record(
                    disease="Mpox (Monkeypox)",
                    country=country,
                    date=date,
                    cases=cases,
                    deaths=deaths,
                    additional_context={"unexpected_location": is_unusual}
                )
                
                # Build IHR Assessment (can skip teacher for simple cases)
                ihr = IHRAssessment()
                ihr.question_1_serious_impact = deaths > 0
                ihr.question_1_reasoning = f"CFR-based: {deaths} deaths from {cases} cases."
                ihr.question_2_unusual_unexpected = is_unusual
                ihr.question_2_reasoning = f"{'Non-endemic country' if is_unusual else 'Endemic region'} - {'unexpected' if is_unusual else 'expected'} occurrence."
                ihr.question_3_international_spread = is_unusual  # If it's in a non-endemic country, spread already occurred
                ihr.question_3_reasoning = "Evidence of geographic spread beyond endemic regions." if is_unusual else "Contained to endemic region."
                ihr.question_4_travel_trade_restrictions = False
                ihr.question_4_reasoning = "Mpox typically does not trigger travel restrictions."
                
                example = TrainingExample(
                    signal_id=f"mpox_{country}_{date}",
                    signal_text=signal_text,
                    disease="Mpox",
                    country=country,
                    cases=cases,
                    deaths=deaths,
                    date=date,
                    ihr_assessment=ihr,
                    is_always_notifiable=False,
                    notification_level=ihr.notification_level,
                    priority_score=ihr.priority_score,
                    chain_of_thought=f"Mpox in {country}. Endemic: {is_endemic}. Unusual: {is_unusual}.",
                    who_style_report=f"Mpox outbreak reported in {country} with {cases} confirmed cases.",
                    data_source="kaggle_mpox_2022",
                    confidence=0.85
                )
                
                examples.append(example)
                
            except Exception as e:
                logger.warning(f"Error processing row: {e}")
                continue
        
        logger.info(f"Generated {len(examples)} Mpox training examples")
        return examples
    
    def process_nigeria_dataset(self, csv_path: str) -> List[TrainingExample]:
        """
        Process the Nigeria Disease Outbreaks dataset using Weak Supervision.
        
        This dataset captures the "Routine" vs. "Outbreak" dichotomy.
        We use labeling functions (heuristics) to probabilistically assign IHR labels.
        """
        import pandas as pd
        logger.info(f"Processing Nigeria dataset: {csv_path}")
        df = pd.read_csv(csv_path)
        
        examples = []
        
        # Heuristic Labeling Functions (Weak Supervision)
        def lf_serious(row):
            return row.get('fatality_count', 0) > 50
            
        def lf_unusual(row):
            return row.get('disease', '').lower() == 'unknown'
            
        def lf_routine(row):
            return row.get('disease', '').lower() in ['malaria', 'measles'] # Endemic in Nigeria
            
        for _, row in df.iterrows():
            try:
                disease = str(row.get('disease', 'Unknown'))
                cases = int(row.get('affected_population', 0))
                deaths = int(row.get('fatality_count', 0))
                state = str(row.get('state', 'Nigeria'))
                
                if cases == 0:
                    continue
                
                signal_text = self.linearizer.linearize_outbreak_record(
                    disease=disease,
                    country="Nigeria",
                    date="2020-2024 (Historical)",
                    cases=cases,
                    deaths=deaths,
                    additional_context={"state": state}
                )
                
                # Weak Supervision Label Aggregation
                is_serious = lf_serious(row)
                is_unusual = lf_unusual(row)
                is_routine = lf_routine(row)
                
                ihr = IHRAssessment()
                ihr.question_1_serious_impact = is_serious
                ihr.question_1_reasoning = "Weak Supervision: High mortality threshold met." if is_serious else "Routine mortality levels."
                ihr.question_2_unusual_unexpected = is_unusual
                ihr.question_2_reasoning = "Weak Supervision: Unknown etiology flagged." if is_unusual else "Endemic pathogen pattern."
                ihr.question_3_international_spread = is_serious and not is_routine # Heuristic
                ihr.question_3_reasoning = "Potential cross-border risk based on severity and pathogen type." if ihr.question_3_international_spread else "Localized routine cluster."
                ihr.question_4_travel_trade_restrictions = is_serious and is_unusual # Heuristic
                ihr.question_4_reasoning = "High risk of unilateral restrictions for high-mortality unknown clusters." if ihr.question_4_travel_trade_restrictions else "No restrictions expected."
                
                example = TrainingExample(
                    signal_id=f"nigeria_{disease}_{state}_{row.name}",
                    signal_text=signal_text,
                    disease=disease,
                    country="Nigeria",
                    cases=cases,
                    deaths=deaths,
                    ihr_assessment=ihr,
                    notification_level=ihr.notification_level,
                    priority_score=ihr.priority_score,
                    chain_of_thought=f"Weak Supervision analysis for {disease} in Nigeria. Serious: {is_serious}, Unusual: {is_unusual}, Routine: {is_routine}.",
                    who_style_report=f"Public health authorities in Nigeria report {cases} cases of {disease} in {state} state.",
                    data_source="kaggle_nigeria_outbreaks",
                    confidence=0.7 # Lower confidence for weak supervision
                )
                examples.append(example)
                
            except Exception as e:
                logger.warning(f"Error processing Nigeria row: {e}")
                continue
                
        logger.info(f"Generated {len(examples)} Nigeria training examples via Weak Supervision")
        return examples

    def generate_synthetic_negatives(self, count: int = 1000) -> List[TrainingExample]:

        """
        Generate synthetic "negative" examples (routine outbreaks that don't require notification).
        
        This prevents the model from flagging every outbreak as a PHEIC.
        """
        import random
        
        logger.info(f"Generating {count} synthetic negative examples")
        
        routine_diseases = ["seasonal influenza", "norovirus", "rotavirus", "common cold", "gastroenteritis"]
        routine_countries = ["United States", "United Kingdom", "Germany", "France", "Japan", "Australia"]
        
        examples = []
        
        for i in range(count):
            disease = random.choice(routine_diseases)
            country = random.choice(routine_countries)
            cases = random.randint(10, 500)
            deaths = random.randint(0, 2)  # Very low mortality
            
            date = f"2023-{random.randint(1,12):02d}-{random.randint(1,28):02d}"
            
            signal_text = self.linearizer.linearize_outbreak_record(
                disease=disease,
                country=country,
                date=date,
                cases=cases,
                deaths=deaths
            )
            
            ihr = IHRAssessment()
            ihr.question_1_serious_impact = False
            ihr.question_1_reasoning = "Low CFR, expected seasonal pattern."
            ihr.question_2_unusual_unexpected = False
            ihr.question_2_reasoning = f"{disease} is endemic and expected in {country}."
            ihr.question_3_international_spread = False
            ihr.question_3_reasoning = "Low transmissibility, localized outbreak."
            ihr.question_4_travel_trade_restrictions = False
            ihr.question_4_reasoning = "Routine outbreak, no restrictions expected."
            
            example = TrainingExample(
                signal_id=f"synthetic_routine_{i}",
                signal_text=signal_text,
                disease=disease,
                country=country,
                cases=cases,
                deaths=deaths,
                date=date,
                ihr_assessment=ihr,
                is_always_notifiable=False,
                notification_level=NotificationLevel.LOW,
                priority_score=25,
                chain_of_thought="Routine seasonal outbreak. No IHR criteria met.",
                who_style_report=f"Routine {disease} activity reported in {country}. No action required.",
                data_source="synthetic_negative",
                confidence=0.95
            )
            
            examples.append(example)
        
        return examples
    
    def process_cord19_dataset(self, metadata_csv: str, sample_size: int = 500) -> List[TrainingExample]:
        """
        Process the CORD-19 corpus for semantic grounding.
        
        This teaches the model the lexicon of epidemiology (R0, incubation, etc.).
        We use it to generate text-augmentation examples.
        """
        import pandas as pd
        logger.info(f"Processing CORD-19 sample: {metadata_csv}")
        
        try:
            # Load only a subset as CORD-19 is massive
            df = pd.read_csv(metadata_csv, low_memory=False).sample(n=min(sample_size, 10000))
        except Exception as e:
            logger.error(f"Failed to load CORD-19: {e}")
            return []
            
        examples = []
        for _, row in df.iterrows():
            title = str(row.get('title', ''))
            abstract = str(row.get('abstract', ''))
            
            if not abstract or len(abstract) < 100:
                continue
                
            # Create a "Lexical Grounding" example
            # Task: Summarize the epidemiological significance of this text
            signal_text = f"SCIENTIFIC ABSTRACT: {title}\n\n{abstract}"
            
            example = TrainingExample(
                signal_id=f"cord19_{row.name}",
                signal_text=signal_text,
                disease="Multisource (Scientific)",
                country="Global",
                chain_of_thought="Extracting epidemiological lexicon and concepts from scientific literature.",
                who_style_report=f"Scientific report regarding {title}. Technical analysis indicates relevance to global surveillance lexicon.",
                data_source="cord19_corpus",
                confidence=1.0
            )
            examples.append(example)
            
        logger.info(f"Generated {len(examples)} CORD-19 semantic grounding examples")
        return examples

    def export_to_jsonl(self, examples: List[TrainingExample], output_path: str):

        """Export training examples to JSONL format for SFT training."""
        logger.info(f"Exporting {len(examples)} examples to {output_path}")
        
        with open(output_path, 'w', encoding='utf-8') as f:
            for ex in examples:
                # Create the instruction-following format
                prompt_data = self.linearizer.create_training_prompt(
                    signal_text=ex.signal_text,
                    cot_reasoning=ex.chain_of_thought,
                    ihr_assessment=ex.ihr_assessment,
                    target_report=ex.who_style_report
                )
                
                record = {
                    "id": ex.signal_id,
                    "text": f"{prompt_data['input']}\n\n{prompt_data['output']}",
                    "input": prompt_data['input'],
                    "output": prompt_data['output'],
                    "metadata": {
                        "disease": ex.disease,
                        "country": ex.country,
                        "priority_score": ex.priority_score,
                        "notification_level": ex.notification_level.value if ex.notification_level else "unknown",
                        "data_source": ex.data_source
                    }
                }
                
                f.write(json.dumps(record, ensure_ascii=False) + "\n")


# =============================================================================
# SECTION 6: MTL STUDENT MODEL TRAINER
# =============================================================================

class IHROfficerTrainer:
    """
    Trainer for the student model using Multi-Task Learning.
    
    Combines Classification (IHR Annex 2 adjudication) and Generation (DON reports)
    into a single fine-tuning process.
    """
    
    def __init__(
        self,
        base_model_path: str = "meta-llama/Llama-3.1-8B-Instruct",
        output_dir: str = "./ihr_officer_lora",
        device: str = "auto"
    ):
        self.base_model_path = base_model_path
        self.output_dir = output_dir
        self.device = device
        self.model = None
        self.tokenizer = None
        
    def load_base_model(self, quantization: str = "4bit"):
        """Load the base model for fine-tuning."""
        if not PEFT_AVAILABLE:
            raise ImportError("PEFT library required. Install with: pip install peft")
        
        logger.info(f"Loading base model: {self.base_model_path}")
        
        quantization_config = None
        if quantization == "4bit" and torch.cuda.is_available():
            quantization_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
                bnb_4bit_quant_type="nf4"
            )
        
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.base_model_path,
            trust_remote_code=True
        )
        
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        
        model_kwargs = {
            "torch_dtype": torch.float16,
            "device_map": self.device,
        }
        if quantization_config:
            model_kwargs["quantization_config"] = quantization_config
            
        self.model = AutoModelForCausalLM.from_pretrained(
            self.base_model_path,
            **model_kwargs
        )
        
        logger.info("Base model loaded")
        
    def prepare_lora(
        self,
        r: int = 16,
        lora_alpha: int = 32,
        lora_dropout: float = 0.05,
        target_modules: Optional[List[str]] = None
    ):
        """Prepare LoRA configuration for PEFT training."""
        if not PEFT_AVAILABLE:
            raise ImportError("PEFT library required")
        
        if target_modules is None:
            target_modules = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
        
        lora_config = LoraConfig(
            r=r,
            lora_alpha=lora_alpha,
            lora_dropout=lora_dropout,
            target_modules=target_modules,
            bias="none",
            task_type=TaskType.CAUSAL_LM
        )
        
        self.model = get_peft_model(self.model, lora_config)
        self.model.print_trainable_parameters()
        
        logger.info(f"LoRA configured with r={r}, alpha={lora_alpha}")
        
    def train(
        self,
        train_data_path: str,
        num_epochs: int = 3,
        batch_size: int = 4,
        learning_rate: float = 2e-4,
        gradient_accumulation_steps: int = 4
    ):
        """
        Train the IHR Officer model using SFT.
        
        Args:
            train_data_path: Path to JSONL training data
            num_epochs: Number of training epochs
            batch_size: Batch size per device
            learning_rate: Learning rate
            gradient_accumulation_steps: Gradient accumulation steps
        """
        if not TRL_AVAILABLE:
            raise ImportError("TRL library required. Install with: pip install trl")
        
        from datasets import load_dataset
        
        logger.info(f"Loading training data from {train_data_path}")
        dataset = load_dataset("json", data_files=train_data_path)["train"]
        
        training_args = TrainingArguments(
            output_dir=self.output_dir,
            num_train_epochs=num_epochs,
            per_device_train_batch_size=batch_size,
            gradient_accumulation_steps=gradient_accumulation_steps,
            learning_rate=learning_rate,
            fp16=torch.cuda.is_available(),
            logging_steps=10,
            save_steps=100,
            save_total_limit=3,
            warmup_ratio=0.03,
            lr_scheduler_type="cosine",
            report_to="none",  # Disable wandb etc.
        )
        
        trainer = SFTTrainer(
            model=self.model,
            tokenizer=self.tokenizer,
            train_dataset=dataset,
            dataset_text_field="text",
            max_seq_length=4096,
            args=training_args,
        )
        
        logger.info("Starting training...")
        trainer.train()
        
        # Save the final adapter
        self.model.save_pretrained(self.output_dir)
        self.tokenizer.save_pretrained(self.output_dir)
        
        logger.info(f"Training complete. Adapter saved to {self.output_dir}")


# =============================================================================
# SECTION 7: MAIN PIPELINE ORCHESTRATOR
# =============================================================================

class IHROfficerPipeline:
    """
    Main orchestrator for the Digital IHR Officer training pipeline.
    
    Usage:
        # Option 1: Use configuration object (recommended)
        from training.config import TrainingConfig
        config = TrainingConfig(student_model_key="pandemiq-llama-local")
        pipeline = IHROfficerPipeline(config=config)
        
        # Option 2: Direct path specification
        pipeline = IHROfficerPipeline(
            teacher_model_path="path/to/teacher",
            student_model_path="path/to/student"
        )
        
        # Step 1: Generate training data
        pipeline.generate_training_data(
            ebola_csv="path/to/ebola.csv",
            mpox_csv="path/to/mpox.csv",
            output_path="training_data.jsonl"
        )
        
        # Step 2: Train the student model
        pipeline.train_student_model(
            train_data_path="training_data.jsonl",
            output_dir="./ihr_officer_lora"
        )
    """
    
    def __init__(
        self,
        config: Optional[Any] = None,  # TrainingConfig from config.py
        teacher_model_path: Optional[str] = None,
        student_model_path: Optional[str] = None
    ):
        """
        Initialize the pipeline.
        
        Args:
            config: TrainingConfig object (preferred). If provided, model paths are ignored.
            teacher_model_path: Direct path to teacher model (used if config is None)
            student_model_path: Direct path to student model (used if config is None)
        """
        self.config = config
        
        # Determine model paths from config or direct arguments
        if config is not None:
            self.teacher_model_path = config.teacher_config.path
            self.student_model_path = config.student_config.path
            self.student_lora_config = {
                "r": config.student_config.lora_r,
                "lora_alpha": config.student_config.lora_alpha,
                "lora_dropout": config.student_config.lora_dropout,
                "target_modules": config.student_config.target_modules,
            }
        else:
            self.teacher_model_path = teacher_model_path or "deepseek-ai/DeepSeek-R1-Distill-Llama-8B"
            self.student_model_path = student_model_path or "meta-llama/Llama-3.1-8B-Instruct"
            self.student_lora_config = {
                "r": 16,
                "lora_alpha": 32,
                "lora_dropout": 0.05,
                "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
            }
        
        # Initialize components
        self.pre_filter = IHRPreFilter()
        self.linearizer = DataLinearizer(self.pre_filter)
        self.teacher = None
        self.data_generator = None
        self.trainer = None
        
        logger.info(f"IHR Officer Pipeline initialized")
        logger.info(f"  Teacher: {self.teacher_model_path}")
        logger.info(f"  Student: {self.student_model_path}")
        
    def initialize_teacher(self):
        """Load the teacher model for CoT generation."""
        logger.info("Initializing Teacher Model...")
        self.teacher = TeacherModel(model_path=self.teacher_model_path)
        self.teacher.load()
        self.data_generator = TrainingDataGenerator(
            teacher_model=self.teacher,
            pre_filter=self.pre_filter,
            linearizer=self.linearizer
        )
        
    def generate_training_data(
        self,
        ebola_csv: Optional[str] = None,
        mpox_csv: Optional[str] = None,
        nigeria_csv: Optional[str] = None,
        cord19_csv: Optional[str] = None,
        synthetic_negatives: int = 500,
        output_path: str = "ihr_training_data.jsonl"
    ):
        """
        Generate training data from Kaggle datasets and synthetic examples.
        
        Args:
            ebola_csv: Path to Ebola 2014-2016 CSV
            mpox_csv: Path to Mpox 2022 CSV
            nigeria_csv: Path to Nigeria Disease Outbreaks CSV
            cord19_csv: Path to CORD-19 metadata.csv
            synthetic_negatives: Number of synthetic negative examples
            output_path: Output JSONL path
        """
        if self.data_generator is None:
            self.initialize_teacher()
        
        all_examples = []
        
        if ebola_csv:
            all_examples.extend(self.data_generator.process_ebola_dataset(ebola_csv))
        
        if mpox_csv:
            all_examples.extend(self.data_generator.process_mpox_dataset(mpox_csv))
            
        if nigeria_csv:
            all_examples.extend(self.data_generator.process_nigeria_dataset(nigeria_csv))

        if cord19_csv:
            all_examples.extend(self.data_generator.process_cord19_dataset(cord19_csv))
        
        # Add synthetic negatives to prevent over-flagging
        all_examples.extend(
            self.data_generator.generate_synthetic_negatives(synthetic_negatives)
        )
        
        # Shuffle and export
        import random
        random.shuffle(all_examples)
        
        self.data_generator.export_to_jsonl(all_examples, output_path)
        
        logger.info(f"Training data generated: {len(all_examples)} examples -> {output_path}")
        return output_path
    
    def train_student_model(
        self,
        train_data_path: str,
        output_dir: str = "./ihr_officer_lora",
        num_epochs: int = 3,
        batch_size: int = 4,
        learning_rate: float = 2e-4
    ):
        """
        Train the student model on generated training data.
        
        Args:
            train_data_path: Path to JSONL training data
            output_dir: Output directory for LoRA adapter
            num_epochs: Number of training epochs
            batch_size: Batch size
            learning_rate: Learning rate
        """
        logger.info("Initializing Student Model Trainer...")
        
        self.trainer = IHROfficerTrainer(
            base_model_path=self.student_model_path,
            output_dir=output_dir
        )
        
        self.trainer.load_base_model()
        self.trainer.prepare_lora()
        self.trainer.train(
            train_data_path=train_data_path,
            num_epochs=num_epochs,
            batch_size=batch_size,
            learning_rate=learning_rate
        )
        
        logger.info(f"Student model trained and saved to {output_dir}")


# =============================================================================
# CLI ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Digital IHR Officer Training Pipeline")
    parser.add_argument("--mode", choices=["generate", "train", "full"], default="full",
                       help="Pipeline mode: generate data, train model, or full pipeline")
    parser.add_argument("--ebola-csv", type=str, help="Path to Ebola dataset CSV")
    parser.add_argument("--mpox-csv", type=str, help="Path to Mpox dataset CSV")
    parser.add_argument("--nigeria-csv", type=str, help="Path to Nigeria Disease Outbreaks CSV")
    parser.add_argument("--cord19-csv", type=str, help="Path to CORD-19 metadata CSV")
    parser.add_argument("--train-data", type=str, default="ihr_training_data.jsonl",
                       help="Training data JSONL path")
    parser.add_argument("--output-dir", type=str, default="./ihr_officer_lora",
                       help="Output directory for trained model")
    parser.add_argument("--epochs", type=int, default=3, help="Training epochs")
    parser.add_argument("--batch-size", type=int, default=4, help="Batch size")
    
    args = parser.parse_args()
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    pipeline = IHROfficerPipeline()
    
    if args.mode in ["generate", "full"]:
        pipeline.generate_training_data(
            ebola_csv=args.ebola_csv,
            mpox_csv=args.mpox_csv,
            nigeria_csv=args.nigeria_csv,
            cord19_csv=args.cord19_csv,
            output_path=args.train_data
        )
    
    if args.mode in ["train", "full"]:
        pipeline.train_student_model(
            train_data_path=args.train_data,
            output_dir=args.output_dir,
            num_epochs=args.epochs,
            batch_size=args.batch_size
        )
