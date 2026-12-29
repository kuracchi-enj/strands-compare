#!/usr/bin/env python3
"""Evaluate a strands-evals JSON report for CI."""

import argparse
import json
import sys
from pathlib import Path


OK, FAIL, UNKNOWN = 0, 1, 3


def _unavailable(report):
    cases = report.get("cases", [])
    if not cases:
        return True
    reasons = report.get("reasons", [])
    details = report.get("detailed_results", [])
    for i in range(len(cases)):
        reason = reasons[i] if i < len(reasons) else ""
        if isinstance(reason, str) and reason.startswith(("An error occurred", "Evaluator error")):
            return True
        outputs = details[i] if i < len(details) else []
        if any(isinstance(output, dict) and (output.get("metadata") or {}).get("could_not_evaluate") for output in outputs):
            return True
    return False


def decide(report, rule="two_stage", threshold=0.85):
    if rule not in {"any", "threshold", "two_stage"}:
        raise ValueError(f"unknown rule: {rule}")
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    if _unavailable(report):
        return UNKNOWN
    passes = report.get("test_passes", [])
    if rule == "any":
        return FAIL if any(not passed for passed in passes) else OK
    score = report.get("overall_score", 0)
    if rule == "threshold":
        return FAIL if score < threshold else OK
    critical_ok = all(
        passed
        for case, passed in zip(report.get("cases", []), passes)
        if (case.get("metadata") or {}).get("critical")
    )
    return OK if critical_ok and score >= threshold else FAIL


def _cell(value):
    return str(value if value is not None else "").replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>").replace("\r", "<br>")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--rule", choices=("any", "threshold", "two_stage"), default="two_stage")
    parser.add_argument("--threshold", type=float, default=0.85)
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text())
        code = decide(report, args.rule, args.threshold)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"判定: 評価不能 ({exc})")
        return UNKNOWN
    label = {OK: "合格", FAIL: "不合格", UNKNOWN: "評価不能"}[code]
    print(f"判定: {label} ({args.rule}, score={report.get('overall_score', 'n/a')})")
    if code != OK:
        print("| ケース | 評価器 | スコア | 理由 |")
        print("|---|---|---:|---|")
        for i, passed in enumerate(report.get("test_passes", [])):
            if passed:
                continue
            case = report.get("cases", [])[i] if i < len(report.get("cases", [])) else {}
            score = report.get("scores", [])[i] if i < len(report.get("scores", [])) else ""
            reason = report.get("reasons", [])[i] if i < len(report.get("reasons", [])) else ""
            print(f"| {_cell(case.get('name', ''))} | {_cell(case.get('evaluator', ''))} | {_cell(score)} | {_cell(reason)} |")
    return code


if __name__ == "__main__":
    sys.exit(main())
