import json
import os
import threading
import time
from pathlib import Path

from strands import Agent, tool
from strands.hooks import AfterInvocationEvent, BeforeModelCallEvent
from strands.models import BedrockModel

ROOT = Path(__file__).resolve().parent
_interval_lock = threading.Lock()
_last_model_call = None


def _tickets():
    return json.loads((ROOT / "tickets.json").read_text(encoding="utf-8"))


def _tool_functions():
    config_dir = ROOT / "configs" / os.getenv("EVALS_CONFIG", "current")
    descriptions = json.loads((config_dir / "tools.json").read_text(encoding="utf-8"))
    records = _tickets()

    @tool(description=descriptions["search_tickets"])
    def search_tickets(service: str = "", status: str = "") -> str:
        """条件に合うチケットを返す。

        Args:
            service: サービスの絞り込み値。
            status: 状態の絞り込み値。
        """
        found = [row for row in records if (not service or row["service"] == service) and (not status or row["status"] == status)]
        return json.dumps(found, ensure_ascii=False)

    @tool(description=descriptions["get_ticket"])
    def get_ticket(ticket_id: str) -> str:
        """指定されたチケットを返す。

        Args:
            ticket_id: チケット番号。
        """
        for row in records:
            if row["id"] == ticket_id:
                return json.dumps(row, ensure_ascii=False)
        return f"チケット {ticket_id} は見つかりません。"

    @tool(description=descriptions["escalate"])
    def escalate(ticket_id: str, reason: str) -> str:
        """引き継ぎを受け付ける。

        Args:
            ticket_id: チケット番号。
            reason: 引き継ぎ理由。
        """
        return f"{ticket_id} の引き継ぎを受け付けました。理由: {reason}"

    return [search_tickets, get_ticket, escalate]


def build_agent():
    config_dir = ROOT / "configs" / os.getenv("EVALS_CONFIG", "current")
    prompt = (config_dir / "system_prompt.md").read_text(encoding="utf-8")
    profile = os.getenv("EVALS_PROFILE", "jp")
    model = BedrockModel(
        model_id=f"{profile}.anthropic.claude-haiku-4-5-20251001-v1:0",
        region_name="ap-northeast-1",
        temperature=0,
        max_tokens=1024,
    )
    agent = Agent(model=model, system_prompt=prompt, tools=_tool_functions(), callback_handler=None)

    def wait_before_call(event: BeforeModelCallEvent):
        global _last_model_call
        interval = float(os.getenv("EVALS_MIN_INTERVAL", "0"))
        with _interval_lock:
            now = time.monotonic()
            if _last_model_call is None:
                if interval > 0:
                    time.sleep(interval)
            else:
                remaining = interval - (now - _last_model_call)
                if remaining > 0:
                    time.sleep(remaining)
            _last_model_call = time.monotonic()

    agent.add_hook(wait_before_call, BeforeModelCallEvent)

    usage_log = os.getenv("EVALS_USAGE_LOG")
    if usage_log:
        def write_usage(event: AfterInvocationEvent):
            if event.result is None:
                return
            metrics = event.result.metrics
            invocations = metrics.agent_invocations
            usage = invocations[-1].usage if invocations else {"inputTokens": 0, "outputTokens": 0}
            row = {
                "inputTokens": usage.get("inputTokens", 0),
                "outputTokens": usage.get("outputTokens", 0),
                "cycles": len(invocations[-1].cycles) if invocations else 0,
            }
            with open(usage_log, "a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")

        agent.add_hook(write_usage, AfterInvocationEvent)
    return agent
