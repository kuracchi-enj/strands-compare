"""Compare direct MCP and StrandsStash with fresh agents and identical inputs."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import shutil
import time
import uuid

import boto3
from stash_strands import StrandsStash
from strands import Agent
from strands.hooks import BeforeModelCallEvent

from measure import MeteredBedrockModel
from query import make_query_file
from source import direct, mount
from tickets import tickets

REGION = "ap-northeast-1"
MODEL = "anthropic.claude-haiku-4-5-20251001-v1:0"
SYSTEM = (
    "You are an incident analyst. Use the available tools to answer. "
    "Answer only in the requested format. If you cannot determine the answer, reply UNKNOWN."
)
QUESTIONS = {
    "first": "What is the service of the first ticket in the list? Return only the service name.",
    "count": "How many tickets have service exactly payments? Return only the integer.",
    "detail": (
        "For every ticket with service exactly payments, return its id and exact message, "
        "one per line in ascending id order, formatted as ID: message."
    ),
}


def expected(task):
    rows = tickets()
    if task == "first":
        return rows[0]["service"]
    rows = [row for row in rows if row["service"] == "payments"]
    if task == "count":
        return str(len(rows))
    return "\n".join(f"{row['id']}: {row['message']}" for row in rows)


def correct_answer(task, answer):
    content = re.sub(r"<thinking>.*?</thinking>", "", answer, flags=re.DOTALL).strip()
    if not content:
        return "no_answer"
    if re.search(r"\bUNKNOWN\b", content, flags=re.IGNORECASE):
        return "unknown"
    if task == "first":
        services = {row["service"].lower() for row in tickets()}
        found = re.findall(r"(?<!\w)(" + "|".join(map(re.escape, sorted(services))) + r")(?!\w)", content.lower())
        return "correct" if set(found) == {expected(task).lower()} else "wrong"
    if task == "count":
        last = content.splitlines()[-1].strip(" *`")
        found = [last] if last.isdigit() else re.findall(
            r"(?<!\w)\d+(?!\w)", re.sub(r"INC-\d+", "", content))
        return "correct" if found == [expected(task)] else "wrong"
    lines = [re.sub(r"^(?:[-*]|\d+\.)\s+", "", line.strip()).replace("*", "")
             for line in content.splitlines()]
    lines = list(dict.fromkeys(line for line in lines if line.startswith("INC-")))
    return "correct" if lines == expected(task).splitlines() else "wrong"


def tool_calls(messages):
    calls = []
    for message in messages:
        if message.get("role") != "assistant":
            continue
        for block in message.get("content", []):
            if isinstance(block, dict) and "toolUse" in block:
                use = block["toolUse"]
                calls.append({"name": use["name"], "input": use.get("input", {})})
    return calls


def run(task, mode, executable, profile="jp"):
    model = MeteredBedrockModel(
        boto_session=boto3.Session(region_name=REGION),
        model_id=f"{profile}.{MODEL}", temperature=0, max_tokens=1024,
    )
    with ExitStack() as stack:
        if mode == "A":
            client = stack.enter_context(direct())
            tools = client.list_tools_sync()
            options = {"tools": tools}
        else:
            root, config = stack.enter_context(mount(executable))
            tools = [make_query_file(root)] if mode == "C" else []
            options = {
                "tools": tools,
                "memory_manager": StrandsStash(
                    config_path=config, mount_name="study", command=executable,
                    session_id=str(uuid.uuid4()),
                ),
            }
        agent = stack.enter_context(Agent(
            model=model, system_prompt=SYSTEM, callback_handler=None, **options,
        ))

        def limit_calls(event):
            if len(model.completed) >= 8:
                event.cancel = "MODEL_CALL_LIMIT"

        tools_provided = agent.tool_names
        agent.add_hook(limit_calls, BeforeModelCallEvent)
        started = time.monotonic()
        answer = str(agent(QUESTIONS[task])).strip()
        duration = time.monotonic() - started
        messages = list(agent.messages)
    calls = model.completed
    if not calls:
        raise RuntimeError("Missing Bedrock usage metadata")
    cache_keys = ("cacheReadInputTokens", "cacheWriteInputTokens")
    cache_usage = {key: sum(call["usage"].get(key, 0) for call in calls)
                   for key in cache_keys if any(key in call["usage"] for call in calls)}
    for key, value in cache_usage.items():
        if value != 0:
            raise RuntimeError(f"Unexpected Bedrock cache tokens: {key}={value}")
    calls_made = tool_calls(messages)
    if answer == "MODEL_CALL_LIMIT" or len(calls) >= 8 and calls[-1].get("stop_reason") == "MODEL_CALL_LIMIT":
        outcome = "limit"
    else:
        outcome = correct_answer(task, answer)
    after_listing = next((call["usage"]["inputTokens"] for call in calls
                          if any(name.endswith("list_tickets") for name in call["tools_used"])), None)
    return {
        "profile": profile, "throttled_requests": len(model.calls) - len(calls),
        "mode": mode, "task": task, "answer": answer, "outcome": outcome,
        "exact_format": answer == expected(task), "seconds": round(duration, 3),
        "stop_reason": calls[-1].get("stop_reason"), "tools_provided": tools_provided,
        "tool_calls": calls_made, "calls": calls,
        "input_tokens": sum(call["usage"]["inputTokens"] for call in calls),
        "output_tokens": sum(call["usage"]["outputTokens"] for call in calls),
        "request_bytes": sum(call["request_bytes"] for call in calls),
        "after_listing_input_tokens": after_listing,
        **cache_usage,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--stash", default="stash")
    parser.add_argument("--task", choices=QUESTIONS)
    parser.add_argument("--output", type=Path, default=Path("results/abc.jsonl"))
    parser.add_argument("--profile", choices=("jp", "global"), default="jp")
    parser.add_argument("--shard", default="0/1", help="K/N runs only rounds where index %% N == K")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    shard, shards = map(int, args.shard.split("/"))
    executable = shutil.which(args.stash)
    if not executable or args.runs < 1:
        parser.error("Stash must be available and runs must be positive")
    if args.output.exists() and not args.resume:
        parser.error(f"Output already exists: {args.output}; use --resume to append")
    existing = set()
    if args.resume and args.output.exists():
        for line in args.output.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            existing.add((row["round"], row["task"], row["mode"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("a" if args.resume else "x", encoding="utf-8") as output:
        for index in range(shard, args.runs, shards):
            modes = (["A", "B", "C"], ["B", "C", "A"], ["C", "A", "B"])[index % 3]
            for task in ([args.task] if args.task else QUESTIONS):
                for mode in modes:
                    key = (index + 1, task, mode)
                    if key in existing:
                        continue
                    row = run(task, mode, executable, args.profile)
                    row["round"] = index + 1
                    print(json.dumps(row, ensure_ascii=False), file=output, flush=True)
                    print(index + 1, task, mode, row["outcome"], row["input_tokens"], flush=True)


if __name__ == "__main__":
    main()
