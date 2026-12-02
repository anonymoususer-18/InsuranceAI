"""PreToolUse guard for Edit/Write: protect secrets, databases, generated and vendored files.

Exit code 2 blocks the edit; stderr tells the agent what to do instead. `decide()` is unit-tested.
"""

import json
import re
import sys
from pathlib import PurePath

PROTECTED: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(^|/)\.env$|(^|/)\.env\.(?!example$)[^/]+$"), "secrets file — edit .env.example"),
    (re.compile(r"\.(db|sqlite3?)$"), "database file — change data through the service API"),
    (re.compile(r"(^|/)data/"), "runtime data directory"),
    (re.compile(r"(^|/)(\.venv|node_modules|dist|coverage|\.scannerwork)/"), "generated/vendored"),
    (re.compile(r"(^|/)reports/"), "generated report — rerun the harness instead"),
    (re.compile(r"(^|/)package-lock\.json$"), "lockfile — change package.json and run npm install"),
    (re.compile(r"\.(pem|key|p12|pfx)$"), "key material"),
]
SECRET_IN_CONTENT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|sk-[A-Za-z0-9]{32,}"
)


def _normalise(path: str) -> str:
    return PurePath(path.replace("\\", "/")).as_posix()


def decide(tool_input: dict) -> tuple[bool, str]:
    path = _normalise(str(tool_input.get("file_path") or tool_input.get("notebook_path") or ""))
    for pattern, reason in PROTECTED:
        if pattern.search(path):
            return False, f"{path}: {reason}"
    content = " ".join(str(tool_input.get(k, "")) for k in ("content", "new_string", "new_source"))
    for edit in tool_input.get("edits", []) or []:
        content += " " + str(edit.get("new_string", ""))
    if SECRET_IN_CONTENT.search(content):
        return False, f"{path}: content looks like a real credential — load it from the environment"
    return True, ""


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    allowed, reason = decide(payload.get("tool_input") or {})
    if allowed:
        return 0
    print(f"Blocked by InsureHub harness (guard_files): {reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
