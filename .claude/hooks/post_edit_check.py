"""PostToolUse feedback: lint + format-check every Python file right after it is edited.

On problems, exits 2 so Claude Code shows the ruff output to the agent immediately — the fastest
possible feedback loop. Also reminds the agent which test suite covers the edited service.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])


def ruff_binary() -> str:
    for candidate in (ROOT / ".venv" / "Scripts" / "ruff.exe", ROOT / ".venv" / "bin" / "ruff"):
        if candidate.exists():
            return str(candidate)
    return "ruff"


def service_for(path: Path) -> str | None:
    match = re.search(r"services[\\/]([a-z]+-service)[\\/]", str(path))
    return match.group(1) if match else None


def check(path: Path) -> tuple[bool, str]:
    if path.suffix != ".py" or not path.exists():
        return True, ""
    ruff = ruff_binary()
    try:
        lint = subprocess.run(
            [ruff, "check", "--output-format", "concise", str(path)],
            capture_output=True,
            text=True,
            cwd=ROOT,
            timeout=45,
        )
        fmt = subprocess.run(
            [ruff, "format", "--check", "--diff", str(path)],
            capture_output=True,
            text=True,
            cwd=ROOT,
            timeout=45,
        )
    except (OSError, subprocess.TimeoutExpired):
        return True, ""  # never block work because the linter is unavailable
    problems = []
    if lint.returncode != 0:
        problems.append(lint.stdout.strip())
    if fmt.returncode != 0:
        problems.append(f"Not formatted — run: ruff format {path.name}\n{fmt.stdout[-1500:]}")
    if problems:
        return False, "\n\n".join(problems)
    return True, ""


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    file_path = (payload.get("tool_input") or {}).get("file_path")
    if not file_path:
        return 0
    path = Path(file_path)
    ok, message = check(path)
    if not ok:
        svc = service_for(path)
        hint = f"\nThen run the {svc} tests." if svc else ""
        print(f"ruff found problems in {path.name}:\n{message}{hint}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
