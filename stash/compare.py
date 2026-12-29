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
from strands import Agent, tool
from strands.hooks import BeforeModelCallEvent

from measure import MeteredBedrockModel
from source import direct, mount
from tickets import tickets

REGION = "ap-northeast-1"
MODEL = "apac.amazon.nova-lite-v1:0"
SYSTEM = "You are an incident analyst. Use the ticket listing tool once. Answer only in the requested format."
QUESTIONS = {
    "first": "What is the service of the first ticket in the list? Return only the service name.",
    "count": "How many tickets have service exactly payments? Return only the integer.",
    "detail": (
        "For every ticket with service exactly payments, return its id and exact message, "
        "one per line in ascending id order, formatted as ID: message. "
        "If the listing is a partial view, use read_payments to get the full matching rows."
    ),
}


def expected(task):
    if task == "first":
        return tickets()[0]["service"]
    rows = [row for row in tickets() if row["service"] == "payments"]
    if task == "count":
        return str(len(rows))
    return "\n".join(f"{row['id']}: {row['message']}" for row in rows)


def correct_answer(task, answer):
    content = re.sub(r"<thinking>.*?</thinking>", "", answer, flags=re.DOTALL).strip()
    if task == "first":
        return re.findall(r"\b(?:catalog|payments)\b", content.lower()) == [expected(task)]
    if task == "count":
        return re.findall(r"\b\d+\b", content) == [expected(task)]
    lines = [line.strip().removeprefix("- ") for line in content.splitlines()
             if line.strip().removeprefix("- ").startswith("INC-")]
    return lines == expected(task).splitlines()


def reader(root: Path):
    @tool
    def read_payments() -> str:
        """Read all payments rows from the saved ticket listing, including their exact messages."""
        results = root.glob("mcp/tickets/_tools_results/list_tickets/*/content/1.json")
        result = max(results)
        rows = json.loads(result.read_text())
        return json.dumps([row for row in rows if row["service"] == "payments"])

    return read_payments


def run(task, mode, executable):
    model = MeteredBedrockModel(
        boto_session=boto3.Session(region_name=REGION),
        model_id=MODEL, temperature=0, max_tokens=512,
    )
    with ExitStack() as stack:
        if mode == "without":
            client = stack.enter_context(direct())
            options = {"tools": client.list_tools_sync()}
        else:
            root, config = stack.enter_context(mount(executable))
            options = {
                "tools": [reader(root)],
                "memory_manager": StrandsStash(
                    config_path=config, mount_name="study", command=executable,
                    session_id=str(uuid.uuid4()),
                ),
            }
        agent = stack.enter_context(Agent(
            model=model, system_prompt=SYSTEM, callback_handler=None, **options,
        ))

        def limit_calls(event):
            if len(model.calls) >= 5:
                event.cancel = "MODEL_CALL_LIMIT"

        agent.add_hook(limit_calls, BeforeModelCallEvent)
        started = time.monotonic()
        answer = str(agent(QUESTIONS[task])).strip()
        duration = time.monotonic() - started
    calls = model.calls
    if not calls or any("usage" not in call for call in calls):
        raise RuntimeError("Missing Bedrock usage metadata")
    return {
        "mode": mode, "task": task, "answer": answer, "correct": correct_answer(task, answer),
        "exact_format": answer == expected(task), "limit_reached": answer == "MODEL_CALL_LIMIT",
        "seconds": round(duration, 3), "calls": calls,
        "input_tokens": sum(call["usage"]["inputTokens"] for call in calls),
        "output_tokens": sum(call["usage"]["outputTokens"] for call in calls),
        "request_bytes": sum(call["request_bytes"] for call in calls),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--stash", default="stash")
    parser.add_argument("--task", choices=QUESTIONS)
    parser.add_argument("--output", type=Path, default=Path("results/compare.jsonl"))
    args = parser.parse_args()
    executable = shutil.which(args.stash)
    if not executable or args.runs < 1:
        parser.error("Stash must be available and runs must be positive")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as output:
        for index in range(args.runs):
            for task in ([args.task] if args.task else QUESTIONS):
                modes = ["without", "with"] if index % 2 == 0 else ["with", "without"]
                for mode in modes:
                    row = run(task, mode, executable)
                    row["round"] = index + 1
                    print(json.dumps(row), file=output, flush=True)
                    print(index + 1, task, mode, row["correct"], row["input_tokens"],
                          row["request_bytes"], len(row["calls"]), flush=True)


if __name__ == "__main__":
    main()
