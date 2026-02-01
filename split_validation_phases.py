import json
import random
from pathlib import Path

def split_phases():
    input_file = Path("validation_data/multisource_subset_50.json")
    if not input_file.exists():
        print("Input file not found.")
        return

    with open(input_file, 'r') as f:
        data = json.load(f)
    
    # Shuffle just in case
    random.shuffle(data)
    
    midpoint = len(data) // 2
    phase_1 = data[:midpoint]
    phase_2 = data[midpoint:]
    
    with open("validation_data/phase_i_subset.json", "w") as f:
        json.dump(phase_1, f, indent=2)
        
    with open("validation_data/phase_ii_subset.json", "w") as f:
        json.dump(phase_2, f, indent=2)
        
    print(f"Created Phase I ({len(phase_1)} samples) and Phase II ({len(phase_2)} samples).")

if __name__ == "__main__":
    split_phases()
