"""Local MCP source with 2,000 synthetic tickets. No network or credentials."""
import json
import sys

tool = {
    "name": "list_tickets",
    "description": "Return all incident tickets as JSON.",
    "inputSchema": {"type": "object", "properties": {}},
}


def tickets():
    return [
        {
            "id": f"INC-{i:04d}",
            "service": "payments" if i % 400 == 0 else "catalog",
            "message": f"Request timed out during deployment {i}",
        }
        for i in range(1, 2001)
    ]


def handle(request):
    method = request["method"]
    if method == "initialize":
        return {
            "protocolVersion": request["params"]["protocolVersion"],
            "serverInfo": {"name": "tickets", "version": "1.0"},
            "capabilities": {"tools": {}},
        }
    if method == "tools/list":
        return {"tools": [tool]}
    if method == "tools/call" and request["params"]["name"] == tool["name"]:
        return {"content": [{"type": "text", "text": json.dumps(tickets())}]}
    if method == "ping":
        return {}
    raise ValueError(method)


if __name__ == "__main__":
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        response = {"jsonrpc": "2.0", "id": request["id"]}
        try:
            response["result"] = handle(request)
        except ValueError:
            response["error"] = {"code": -32601, "message": "Unknown method"}
        print(json.dumps(response), flush=True)
