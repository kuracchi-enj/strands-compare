"""Measure serialized Bedrock requests and usage without retaining request content."""
import json
import threading

from strands.models.bedrock import BedrockModel


def _json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class MeteredBedrockModel(BedrockModel):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls = []
        self._meter_local = threading.local()
        self._meter_lock = threading.Lock()
        self.client.meta.events.register(
            "before-call.bedrock-runtime.ConverseStream", self._meter_request
        )

    def _meter_request(self, params, model, **kwargs):
        # The body here is the SDK-serialized JSON payload, before signing.
        body = params.get("body", b"")
        if isinstance(body, str):
            body = body.encode("utf-8")
        record = {"operation": model.name, "request_bytes": len(body)}
        payload = json.loads(body)
        for key in ("system", "toolConfig", "messages"):
            record[key + "_json_bytes"] = _json_bytes(payload[key]) if key in payload else 0
        record["tools_used"] = [
            block["toolUse"]["name"]
            for message in payload.get("messages", [])
            for block in message.get("content", [])
            if "toolUse" in block
        ]
        record["tool_result_text_bytes"] = sum(
            len(item["text"].encode("utf-8"))
            for message in payload.get("messages", [])
            for block in message.get("content", [])
            for item in block.get("toolResult", {}).get("content", [])
            if isinstance(item.get("text"), str)
        )
        with self._meter_lock:
            self.calls.append(record)
        self._meter_local.record = record

    def _stream(self, callback, *args, **kwargs):
        self._meter_local.record = None

        def measured_callback(event=None):
            if isinstance(event, dict) and "metadata" in event:
                record = getattr(self._meter_local, "record", None)
                if record is not None and "usage" in event["metadata"]:
                    record["usage"] = dict(event["metadata"]["usage"])
            return callback(event)

        return super()._stream(measured_callback, *args, **kwargs)
