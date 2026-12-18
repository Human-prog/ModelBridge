import json

with open("bandit_results.json") as f:
    d = json.load(f)
for r in d.get("results", []):
    print(f"{r['filename']}:{r['line_number']} - {r['test_id']} - {r['issue_text'][:80]}")
