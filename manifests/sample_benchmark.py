import json
import random
from datasets import load_dataset

UNIVERSITY_ID = 202202168
NUM_SAMPLES = 4
OUTPUT_FILE = "manifests/assigned_instances.json"

def main():
    print("Loading SWE-bench_Lite test split...")
    dataset = load_dataset("princeton-nlp/SWE-bench_Lite", split="test")
    all_instances = list(dataset)

    rng = random.Random(UNIVERSITY_ID)
    sampled = rng.sample(all_instances, NUM_SAMPLES)

    extracted = []
    for item in sampled:
        extracted.append({
            "instance_id": item["instance_id"],
            "repo": item["repo"],
            "base_commit": item["base_commit"],
            "problem_statement": item["problem_statement"],
            "test_patch": item["test_patch"],
            "FAIL_TO_PASS": item.get("FAIL_TO_PASS", ""),
            "PASS_TO_PASS": item.get("PASS_TO_PASS", "")
        })
        print(f"Selected: {item['instance_id']} ({item['repo']})")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(extracted, f, indent=2)

    print(f"\nSaved {NUM_SAMPLES} deterministic instances to {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
