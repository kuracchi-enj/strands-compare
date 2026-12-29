"""Run a jq filter on a JSON file inside the mounted filesystem."""
import re
import shutil
import subprocess
from pathlib import Path

from strands import tool


def make_query_file(root: Path):
    root = root.resolve()
    jq = shutil.which("jq")

    @tool
    def query_file(path: str, filter: str) -> str:
        """Run a jq filter on a JSON file inside the mounted filesystem. path is the file path; filter is the jq filter to run."""
        if not jq:
            return "Error: jq not found"
        try:
            target = (root / path).resolve()
            target.relative_to(root)
        except (OSError, RuntimeError, ValueError):
            return "Error: path must be inside the mounted filesystem"
        if not target.is_file():
            return "Error: path must be a regular file inside the mounted filesystem"
        if re.search(r"(?m)^\s*(?:include|import)\b", filter):
            return "Error: jq module loading is not allowed"
        try:
            result = subprocess.run(
                [jq, "--", filter, str(target)], capture_output=True, text=True,
                env={}, timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"Error: {error}"
        if result.returncode:
            return result.stderr or f"Error: jq exited with status {result.returncode}"
        return result.stdout

    return query_file
