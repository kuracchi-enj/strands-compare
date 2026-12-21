"""AWS Lambda entry point for the Python Strands benchmark."""

import os
from time import perf_counter

import boto3
from strands import Agent
from strands.models import BedrockModel

_started = perf_counter()
_session = boto3.Session(region_name=os.environ.get("AWS_REGION", "us-east-1"))
_model = BedrockModel(
    model_id=os.environ.get("BENCH_MODEL_ID", "apac.amazon.nova-lite-v1:0"),
    boto_session=_session,
)
_agent = Agent(model=_model, tools=[], callback_handler=None)
_init_ms = (perf_counter() - _started) * 1000
_cold = True


def handler(event, context):
    global _cold
    cold_start = _cold
    _cold = False
    mode = event["mode"]
    if mode not in ("init", "invoke"):
        raise ValueError("mode must be init or invoke")
    invocation_ms = None
    response = None
    if mode == "invoke":
        _agent.messages.clear()
        started = perf_counter()
        result = _agent("Reply with exactly the word OK.")
        invocation_ms = (perf_counter() - started) * 1000
        response = str(result)
    return {
        "language": "python",
        "mode": mode,
        "init_ms": _init_ms,
        "invocation_ms": invocation_ms,
        "response": response,
        "cold_start": cold_start,
    }
