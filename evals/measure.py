#!/usr/bin/env python3
"""Run each experiment variant in round-robin order and append results."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import gate

DEFAULT_VARIANTS = ("baseline", "rephrase", "prompt_degraded", "tool_degraded", "critical_only")


def _usage(path):
    totals = {"input_tokens": 0, "output_tokens": 0, "model_calls": 0}
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return totals
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if any(key in entry for key in ("input_tokens", "output_tokens", "inputTokens", "outputTokens")):
            totals["input_tokens"] += int(entry.get("input_tokens", entry.get("inputTokens", 0)))
            totals["output_tokens"] += int(entry.get("output_tokens", entry.get("outputTokens", 0)))
            totals["model_calls"] += int(entry.get("model_calls", entry.get("cycles", len(entry.get("calls", [])))))
        else:
            calls = entry.get("calls", [])
            totals["model_calls"] += len(calls)
            for call in calls:
                usage = call.get("usage", {})
                totals["input_tokens"] += int(usage.get("inputTokens", usage.get("input_tokens", 0)))
                totals["output_tokens"] += int(usage.get("outputTokens", usage.get("output_tokens", 0)))
    return totals


def _read_report(path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _rows(report):
    if report is None:
        return []
    result = []
    for i, case in enumerate(report.get("cases", [])):
        result.append({
            "case": case.get("name", ""),
            "evaluator": case.get("evaluator", ""),
            "score": report.get("scores", [])[i] if i < len(report.get("scores", [])) else None,
            "pass": report.get("test_passes", [])[i] if i < len(report.get("test_passes", [])) else False,
            "reason": report.get("reasons", [])[i] if i < len(report.get("reasons", [])) else "",
        })
    return result


def run_one(variant, run, profile, out):
    report_path = out / "reports" / f"{variant}-{profile}-{run}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.unlink(missing_ok=True)
    experiment = "experiment-global.json" if profile == "global" else "experiment.json"
    binary = Path(sys.executable).with_name("strands-evals")
    with tempfile.TemporaryDirectory(prefix="evals-usage-") as temp:
        usage_path = Path(temp) / "usage.jsonl"
        env = os.environ.copy()
        env.update({
            "EVALS_CONFIG": variant,
            "EVALS_PROFILE": profile,
            "EVALS_MIN_INTERVAL": "6.3",
            "EVALS_USAGE_LOG": str(usage_path),
            "AWS_REGION": "ap-northeast-1",
        })
        command = [
            str(binary), "run", experiment, "--agent", "agent:build_agent",
            "--custom-evaluator", "checks:Checks", "--max-workers", "1",
            "--fail-on", "any", "-o", str(report_path),
        ]
        started = time.monotonic()
        completed = subprocess.run(command, cwd=Path(__file__).parent, env=env, check=False)
        seconds = time.monotonic() - started
        report = _read_report(report_path)
        gates = {rule: gate.decide(report, rule) if report is not None else gate.UNKNOWN
                 for rule in ("any", "threshold", "two_stage")}
        return {
            "variant": variant,
            "run": run,
            "profile": profile,
            "exit_code": completed.returncode,
            "seconds": seconds,
            "overall_score": report.get("overall_score") if report is not None else None,
            **_usage(usage_path),
            "gates": gates,
            "rows": _rows(report),
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=("jp", "global"), required=True)
    parser.add_argument("--runs", type=int, choices=range(1, 6), required=True)
    parser.add_argument("--variants", help="comma-separated variant names")
    parser.add_argument("--out", default="results")
    args = parser.parse_args()
    variants = tuple(v.strip() for v in args.variants.split(",") if v.strip()) if args.variants else DEFAULT_VARIANTS
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    results_path = out / f"runs-{args.profile}.jsonl"
    existing = {}
    if results_path.exists():
        for line in results_path.read_text().splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("profile") == args.profile:
                existing[(row.get("variant"), row.get("run"))] = row
    for run in range(1, args.runs + 1):
        for variant in variants:
            key = (variant, run)
            old = existing.get(key)
            if old and gate.UNKNOWN not in old.get("gates", {}).values():
                continue
            result = run_one(variant, run, args.profile, out)
            with results_path.open("a") as stream:
                stream.write(json.dumps(result, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
