"""Convert IHR synthesized data to ChatGLM/Llama message format for SFT."""

import json
import argparse
from pathlib import Path

SYSTEM_PROMPT = """You are PandemIQ, an AI assistant for public health surveillance triage using the WHO IHR Annex 2 framework.

Analyze the given signal and evaluate it against the IHR Annex 2 decision instrument.

Provide your assessment in JSON format with:
- ihr_assessment (answers to 4 key questions)
- priority_score (0-100)
- classification
- summary
- suggested_actions
- confidence

IHR Annex 2 Questions:
1. Is the public health impact of the event SERIOUS?
2. Is the event UNUSUAL or UNEXPECTED?
3. Is there a significant risk of INTERNATIONAL SPREAD?
4. Is there a significant risk of INTERNATIONAL TRAVEL or TRADE RESTRICTIONS?

Priority Score Derivation:
- 2+ "Yes": 90-100 (Critical)
- 1 "Yes": 70-89 (High)
- 0 "Yes" (Confirmed): 50-69 (Medium)
- 0 "Yes" (Unconfirmed): 0-49 (Low)

JSON only, no markdown."""

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", "-i", type=str, required=True, help="Input synthesized JSON")
    parser.add_argument("--output", "-o", type=str, required=True, help="Output JSONL")
    args = parser.parse_args()

    with open(args.input, "r", encoding='utf-8') as f:
        data = json.load(f)

    print(f"Converting {len(data)} samples...")

    with open(args.output, "w", encoding='utf-8') as f:
        for item in data:
            # Create user query using the same template as the prompt
            context_str = ""
            if item.get("metadata"):
                context_str = "\nCONTEXT:\n"
                for k, v in item["metadata"].items():
                    if k not in ["text", "id"]:
                        context_str += f"- {k}: {v}\n"

            user_content = f"SIGNAL:\n{item['text']}\n{context_str}\nEvaluate EACH of the 4 IHR Annex 2 questions and provide your assessment in JSON format."

            # Create assistant response
            assistant_content = json.dumps({
                "ihr_assessment": item["ihr_assessment"],
                "priority_score": item["priority_score"],
                "classification": item["classification"],
                "summary": f"Detected {item['classification']} from {item.get('metadata', {}).get('Location', 'signal')}.",
                "suggested_actions": ["Verify source", "Monitor spread"],
                "confidence": 0.95
            })

            message = {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                    {"role": "assistant", "content": assistant_content}
                ]
            }

            f.write(json.dumps(message) + "\n")

    print(f"Saved to {args.output}")

if __name__ == "__main__":
    main()
