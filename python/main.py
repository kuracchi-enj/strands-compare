import argparse
import json
import os
from time import perf_counter

import boto3
from strands import Agent, tool
from strands.models import BedrockModel


tool_calls = 0


@tool
def add(a: int, b: int) -> int:
    """Add two integers."""
    global tool_calls
    tool_calls += 1
    return a + b


def main() -> None:
    global tool_calls
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("init", "invoke", "tool"), required=True)
    parser.add_argument("--iterations", type=int, default=1)
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("--iterations must be positive")

    start = perf_counter()
    session = boto3.Session(region_name=os.environ.get("AWS_REGION", "us-east-1"))
    model = BedrockModel(
        model_id=os.environ.get("BENCH_MODEL_ID", "amazon.nova-lite-v1:0"),
        boto_session=session,
    )
    agent = Agent(model=model, tools=[add] if args.mode == "tool" else [], callback_handler=None)
    init_ms = (perf_counter() - start) * 1000

    durations: list[float] = []
    responses: list[str] = []
    call_counts: list[int] = []
    if args.mode != "init":
        prompt = (
            "Reply with exactly the word OK."
            if args.mode == "invoke"
            else "Use the add tool to add 17 and 25. Reply with the result."
        )
        for _ in range(args.iterations):
            agent.messages.clear()
            tool_calls = 0
            start = perf_counter()
            result = agent(prompt)
            durations.append((perf_counter() - start) * 1000)
            responses.append(str(result))
            call_counts.append(tool_calls)

    print(json.dumps({
        "language": "python",
        "mode": args.mode,
        "init_ms": init_ms,
        "invocations_ms": durations,
        "responses": responses,
        "tool_calls": call_counts,
    }))


if __name__ == "__main__":
    main()
