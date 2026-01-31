"""Test client for PandemIQ AI Service."""

import requests
import json
import sys


def test_health(base_url: str = "http://localhost:8001"):
    """Test the health endpoint."""
    print("Testing /health endpoint...")
    response = requests.get(f"{base_url}/health")
    print(f"Status Code: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}\n")
    return response.status_code == 200


def test_triage(base_url: str = "http://localhost:8001"):
    """Test signal triage analysis."""
    print("Testing /analyze endpoint (triage)...")

    payload = {
        "text": "Reports of unusual respiratory illness in City X with 50 confirmed cases. "
                "Symptoms include high fever, cough, and difficulty breathing. "
                "Local hospitals report increased admissions.",
        "task": "triage",
        "context": {
            "location": "City X",
            "source": "local_health_department",
            "date": "2024-01-30"
        }
    }

    response = requests.post(
        f"{base_url}/analyze",
        json=payload,
        headers={"Content-Type": "application/json"}
    )

    print(f"Status Code: {response.status_code}")
    if response.status_code == 200:
        result = response.json()
        print(f"Response: {json.dumps(result, indent=2)}\n")
        print(f"Priority Score: {result['priority_score']}")
        print(f"Classification: {result['classification']}")
        print(f"Summary: {result['summary']}")
        print(f"Confidence: {result['confidence']}")
        print(f"Suggested Actions: {', '.join(result['suggested_actions'])}\n")
    else:
        print(f"Error: {response.text}\n")

    return response.status_code == 200


def test_assessment(base_url: str = "http://localhost:8001"):
    """Test rapid risk assessment."""
    print("Testing /analyze endpoint (assessment)...")

    payload = {
        "text": "Novel coronavirus identified in Region Y with confirmed human-to-human transmission. "
                "Initial cluster of 15 cases linked to a market. Genomic sequencing shows a new variant. "
                "Health authorities have implemented quarantine measures.",
        "task": "assessment",
        "context": {
            "location": "Region Y",
            "source": "WHO report",
            "date": "2024-01-30"
        }
    }

    response = requests.post(
        f"{base_url}/analyze",
        json=payload,
        headers={"Content-Type": "application/json"}
    )

    print(f"Status Code: {response.status_code}")
    if response.status_code == 200:
        result = response.json()
        print(f"Response: {json.dumps(result, indent=2)}\n")
        print(f"Priority Score: {result['priority_score']}")
        print(f"Classification: {result['classification']}")
        print(f"Risk Level: {result.get('rra_data', {}).get('risk_level', 'N/A')}\n")
    else:
        print(f"Error: {response.text}\n")

    return response.status_code == 200


def main():
    """Run all tests."""
    base_url = "http://localhost:8001"

    if len(sys.argv) > 1:
        base_url = sys.argv[1]

    print(f"Testing PandemIQ AI Service at {base_url}\n")
    print("=" * 80 + "\n")

    # Test health
    health_ok = test_health(base_url)
    if not health_ok:
        print("Health check failed. Is the service running?")
        return

    print("=" * 80 + "\n")

    # Test triage
    test_triage(base_url)

    print("=" * 80 + "\n")

    # Test assessment
    test_assessment(base_url)

    print("=" * 80 + "\n")
    print("Testing complete!")


if __name__ == "__main__":
    main()
