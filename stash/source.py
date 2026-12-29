"""Isolated local ticket sources for Strands comparisons."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

TICKETS = Path(__file__).resolve().with_name("tickets.py")


@contextmanager
def mount(stash_executable: str):
    """Yield the mounted filesystem path while a private Stash daemon runs."""
    with tempfile.TemporaryDirectory(prefix="stash-", dir="/tmp") as directory:
        root = Path(directory)
        mount_path = root / "mount"
        overrides = {
            "STASH_DATA_ROOT": str(root / "state"),
            "STASH_CONTROL_ROOT": str(root / "control"),
            "DO_NOT_TRACK": "1",
        }
        previous = {key: os.environ.get(key) for key in overrides}
        config = root / "stash.toml"
        config.write_text(
            f"version = 1\nmount_point = {json.dumps(str(mount_path))}\n"
            "\n[extraction]\nenabled = true\n"
            "\n[sources.tickets]\nkind = \"mcp\"\n"
            'description = "Synthetic incident tickets"\n'
            f"command = {json.dumps(sys.executable)}\n"
            f"args = [{json.dumps(str(TICKETS))}]\n",
            encoding="utf-8",
        )

        def run(*args, **kwargs):
            return subprocess.run([stash_executable, *args], **kwargs)

        os.environ.update(overrides)
        try:
            run("create", "study", "--config", str(config), check=True)
            status = ""
            for _ in range(30):
                result = run("status", "study", capture_output=True, text=True)
                status = result.stdout + result.stderr
                if result.returncode == 0 and "state: ready" in status:
                    break
                time.sleep(1)
            else:
                raise RuntimeError(f"Stash did not become ready: {status}")
            yield mount_path, config
        finally:
            try:
                run("daemon", "stop", check=True, timeout=15)
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value


@contextmanager
def direct():
    """Yield a started Strands MCP client connected to tickets.py over stdio."""
    from mcp import StdioServerParameters, stdio_client
    from strands.tools.mcp import MCPClient

    client = MCPClient(
        lambda: stdio_client(
            StdioServerParameters(command=sys.executable, args=[str(TICKETS)])
        )
    )
    with client:
        yield client
