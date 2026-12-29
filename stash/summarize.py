"""Summarize ABC comparison JSONL files without Strands dependencies."""
import argparse
import json
from pathlib import Path
from statistics import median

MODES = ("A", "B", "C")
METRICS = ("input_tokens", "request_bytes", "after_listing_input_tokens", "output_tokens", "calls")


def metric_values(rows, metric):
    values = [row[metric] for row in rows if row.get(metric) is not None]
    return [len(value) for value in values] if metric == "calls" else values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    rows = [json.loads(line) for file in args.files for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
    tasks = dict.fromkeys(row["task"] for row in rows)
    for task in tasks:
        groups = {}
        for mode in MODES:
            group = [row for row in rows if row["task"] == task and row["mode"] == mode]
            if not group:
                continue
            groups[mode] = group
            outcomes = {name: sum(row["outcome"] == name for row in group)
                        for name in ("correct", "wrong", "unknown", "no_answer", "limit")}
            print(f"{task} {mode} outcomes={outcomes}")
            for metric in METRICS:
                values = metric_values(group, metric)
                if values:
                    print(f"  {metric}: median={median(values)} min={min(values)} max={max(values)}")
            sequences = {}
            for row in group:
                sequence = tuple(call["name"] for call in row.get("tool_calls", []))
                sequences[sequence] = sequences.get(sequence, 0) + 1
            print("  tool_call_sequences:", {" -> ".join(key) if key else "(none)": value
                                              for key, value in sequences.items()})
        for left, right in (("A", "B"), ("B", "C"), ("A", "C")):
            if left not in groups or right not in groups:
                continue
            valid = all(row["outcome"] == "correct" for row in groups[left] + groups[right])
            label = "" if valid else " 参考値"
            print(f"  {left}→{right} median change:{label}")
            for metric in METRICS:
                first = metric_values(groups[left], metric)
                second = metric_values(groups[right], metric)
                if first and second:
                    before, after = median(first), median(second)
                    change = (after - before) / before * 100 if before else None
                    print(f"    {metric}: {change:+.1f}%" if change is not None else f"    {metric}: n/a")


if __name__ == "__main__":
    main()
