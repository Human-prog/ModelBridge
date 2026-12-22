import json

with open("bandit_output.json") as f:
    data = json.load(f)
results = data.get("results", [])
for r in results:
    print(
        f"{r['filename']}:{r['line_number']} - {r['test_name']} ({r['test_id']}) - {r['issue_severity']} - {r['issue_text'][:100]}"
    )
