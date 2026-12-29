#!/usr/bin/env python3
"""Summarize runs-*.jsonl files as Markdown."""

import argparse
import json
import statistics
from pathlib import Path

RULES = ("any", "threshold", "two_stage")


def load(paths):
    latest = {}
    for path in paths:
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = (row.get("profile"), row.get("variant"), row.get("run"))
            latest[key] = row
    return list(latest.values())


def med(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return f"{statistics.median(values):.3f}" if values else "—"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()
    paths = args.files or sorted(Path(".").glob("runs-*.jsonl"))
    records = load(paths)
    variants = sorted({r.get("variant", "") for r in records})
    profiles = sorted({r.get("profile", "") for r in records})
    unavailable = sum(3 in (r.get("gates") or {}).values() for r in records)
    valid = [r for r in records if 3 not in (r.get("gates") or {}).values()]

    print(f"評価不能回数: {unavailable}")
    print("\n### 判定別の不合格回数")
    print("| 変更 | 判定 | 不合格回数 | 有効回数 | 評価不能回数 |")
    print("|---|---|---:|---:|---:|")
    for variant in variants:
        for rule in RULES:
            selected = [r for r in records if r.get("variant") == variant]
            good = [r for r in selected if 3 not in (r.get("gates") or {}).values()]
            failed = sum((r.get("gates") or {}).get(rule) == 1 for r in good)
            print(f"| {variant} | {rule} | {failed} | {len(good)} | {len(selected) - len(good)} |")

    print("\n### スコア・時間・トークン")
    print("| 変更 | スコア中央値 | 最小 | 最大 | 秒中央値 | input tokens中央値 | output tokens中央値 | model calls中央値 |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for variant in variants:
        selected = [r for r in valid if r.get("variant") == variant]
        scores = [r["overall_score"] for r in selected if isinstance(r.get("overall_score"), (int, float))]
        score_med = f"{statistics.median(scores):.3f}" if scores else "—"
        low = f"{min(scores):.3f}" if scores else "—"
        high = f"{max(scores):.3f}" if scores else "—"
        print(f"| {variant} | {score_med} | {low} | {high} | {med([r.get('seconds') for r in selected])} | {med([r.get('input_tokens') for r in selected])} | {med([r.get('output_tokens') for r in selected])} | {med([r.get('model_calls') for r in selected])} |")

    print("\n### ケース別の合格回数")
    print("| 変更 | ケース | 評価器 | 合格回数 | 有効回数 |")
    print("|---|---|---|---:|---:|")
    keys = sorted({(r.get("variant", ""), row.get("case", ""), row.get("evaluator", ""))
                   for r in valid for row in r.get("rows", [])})
    for variant, case, evaluator in keys:
        rows = [row for r in valid if r.get("variant") == variant for row in r.get("rows", [])
                if row.get("case", "") == case and row.get("evaluator", "") == evaluator]
        passed = sum(bool(row.get("pass")) for row in rows)
        print(f"| {variant} | {case} | {evaluator} | {passed} | {len(rows)} |")


if __name__ == "__main__":
    main()
