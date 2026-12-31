"""Cross-check the whole interval with a closed form."""
import json
import sys


def prefix(m):
    return m * (m + 1) * (2 * m + 1) // 6


task = json.load(sys.stdin)
expected = task["input"]["factor"] * (prefix(task["stop"] - 1) - prefix(task["start"] - 1))
print(json.dumps(type(task["result"]) is int and task["result"] == expected))
