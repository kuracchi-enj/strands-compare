"""Sequential, interleaved process benchmarks for the Strands SDK examples."""

import argparse
import json
import math
import os
import platform
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parent
COMMANDS = {
    "python": ("python", [".venv/bin/python", "main.py"]),
    "typescript": ("typescript", ["node", "dist/main.js"]),
    "rust": ("rust", ["target/release/strands-compare-rust"]),
}


def run_process(language: str, mode: str, iterations: int) -> dict:
    directory, command = COMMANDS[language]
    command = [*command, "--mode", mode, "--iterations", str(iterations)]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        start = perf_counter()
        process = subprocess.Popen(command, cwd=ROOT / directory, stdout=stdout, stderr=stderr)
        _, status, usage = os.wait4(process.pid, 0)
        wall_ms = (perf_counter() - start) * 1000
        process.returncode = os.waitstatus_to_exitcode(status)
        stdout.seek(0)
        stderr.seek(0)
        output = stdout.read().decode("utf-8", errors="replace")
        errors = stderr.read().decode("utf-8", errors="replace")
    peak_mib = usage.ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024)
    sample = {
        "language": language,
        "wall_ms": wall_ms,
        "user_cpu_ms": usage.ru_utime * 1000,
        "system_cpu_ms": usage.ru_stime * 1000,
        "peak_mib": peak_mib,
        "exit_code": process.returncode,
    }
    try:
        if process.returncode:
            raise ValueError(f"process exited with code {process.returncode}")
        payload = json.loads(output.strip().splitlines()[-1])
        if payload["language"] != language or payload["mode"] != mode:
            raise ValueError("unexpected language or mode")
        durations, responses = payload["invocations_ms"], payload["responses"]
        tool_calls = payload["tool_calls"]
        count = 0 if mode == "init" else iterations
        if len(durations) != count or len(responses) != count or len(tool_calls) != count:
            raise ValueError("unexpected invocation or response count")
        if not all(isinstance(x, (int, float)) and math.isfinite(x) and x >= 0
                   for x in [payload["init_ms"], *durations]):
            raise ValueError("invalid duration")
        if not all(type(x) is int and x >= 0 for x in tool_calls):
            raise ValueError("invalid tool call count")
        if mode == "tool" and not all(x >= 1 for x in tool_calls):
            raise ValueError("tool was not called for every invocation")
        if mode == "invoke" and any(tool_calls):
            raise ValueError("unexpected tool call")
        if not all(isinstance(x, str) for x in responses):
            raise ValueError("invalid response")
        valid = all(
            response.strip() in ("OK", "OK.") if mode == "invoke" else bool(re.search(r"\b42\b", response))
            for response in responses
        )
        sample.update({
            "init_ms": payload["init_ms"],
            "invocations_ms": durations,
            "responses": responses,
            "tool_calls": tool_calls,
            "responses_valid": valid,
        })
        if not valid:
            sample["error"] = "response validation failed"
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        sample["error"] = str(exc)
        sample["stdout_tail"] = output[-2000:]
    if errors:
        sample["stderr_tail"] = errors[-2000:]
    return sample


def describe(values: list[float]) -> dict:
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "median": statistics.median(ordered),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
    }


def summarize(samples: list[dict], languages: list[str]) -> dict:
    summary = {}
    for language in languages:
        group = [s for s in samples if s["language"] == language]
        good = [s for s in group if "error" not in s]
        metrics = {}
        for key in ("wall_ms", "user_cpu_ms", "system_cpu_ms", "peak_mib", "init_ms"):
            if good:
                metrics[key] = describe([s[key] for s in good])
        if good and good[0]["invocations_ms"]:
            metrics["first_invoke_ms"] = describe([s["invocations_ms"][0] for s in good])
            warm = [v for s in good for v in s["invocations_ms"][1:]]
            if warm:
                metrics["warm_invoke_ms"] = describe(warm)
        summary[language] = {"successful_runs": len(good), "failed_runs": len(group) - len(good), **metrics}
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("init", "invoke", "tool"), default="init")
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--iterations", type=int, default=3)
    parser.add_argument("--languages", nargs="+", choices=tuple(COMMANDS), default=list(COMMANDS))
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "bench.json")
    args = parser.parse_args()
    if args.runs < 1 or args.iterations < 1:
        parser.error("--runs and --iterations must be positive")
    if len(set(args.languages)) != len(args.languages):
        parser.error("--languages must not contain duplicates")
    if sys.platform not in ("darwin", "linux"):
        parser.error("this runner requires macOS or Linux")
    samples = []
    for run in range(args.runs):
        # Rotate the starting language to reduce systematic ordering bias.
        offset = run % len(args.languages)
        order = args.languages[offset:] + args.languages[:offset]
        for language in order:
            try:
                sample = run_process(language, args.mode, args.iterations)
            except OSError as exc:
                sample = {"language": language, "error": str(exc)}
            sample["run"] = run + 1
            samples.append(sample)
            print(f"run {run + 1}/{args.runs} {language}: {'failed' if 'error' in sample else 'ok'}",
                  file=sys.stderr)
    summary = summarize(samples, args.languages)
    result = {
        "mode": args.mode,
        "runs": args.runs,
        "iterations": args.iterations,
        "languages": args.languages,
        "platform": sys.platform,
        "os_release": platform.release(),
        "machine": platform.machine(),
        "runner_python_version": platform.python_version(),
        "aws_region": os.environ.get("AWS_REGION", "us-east-1"),
        "model_id": os.environ.get("BENCH_MODEL_ID", "amazon.nova-lite-v1:0"),
        "samples": samples,
        "summary": summary,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return int(any("error" in sample for sample in samples))


if __name__ == "__main__":
    raise SystemExit(main())
