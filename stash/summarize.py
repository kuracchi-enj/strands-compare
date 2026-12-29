"""Summarize each task and mode, including unsuccessful trials."""
import argparse
import json
from pathlib import Path
from statistics import median

from compare import correct_answer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    rows = [json.loads(line) for file in args.files for line in file.read_text().splitlines()]
    for task in dict.fromkeys(row["task"] for row in rows):
        for mode in ("without", "with"):
            group = [row for row in rows if row["task"] == task and row["mode"] == mode]
            if not group:
                continue
            correct = sum(correct_answer(task, row["answer"]) for row in group)
            print(task, mode, f"{correct}/{len(group)} correct")
            for key in ("input_tokens", "output_tokens", "request_bytes", "seconds"):
                values = [row[key] for row in group]
                print(key, median(values), values)
            print("calls", [len(row["calls"]) for row in group])
            print("tools", [row["calls"][-1]["tools_used"] for row in group])


if __name__ == "__main__":
    main()
