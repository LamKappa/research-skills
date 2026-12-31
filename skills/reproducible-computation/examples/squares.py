"""Sum scaled squares directly on [start, stop)."""
import json
import sys

task = json.load(sys.stdin)
factor = task["input"]["factor"]
print(json.dumps(factor * sum(i * i for i in range(task["start"], task["stop"]))))
