"""PreToolUse guard for Bash/PowerShell: block destructive or secret-leaking commands.

Claude Code passes the tool call as JSON on stdin. Exit code 2 blocks the call; stderr is shown
to the agent so it can choose a safer approach. Stdlib only; `decide()` is unit-tested.
"""

import json
import re
import sys

RULES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)[a-z]*\s+(/|~|\*|\.\s*$|\.\.)", re.I),
        "recursive force-delete of a root/home/parent/wildcard path",
    ),
    (
        re.compile(r"Remove-Item\b.*-Recurse.*\s([A-Z]:\\?\s*$|~|\\\s*$|\.\.)", re.I),
        "recursive delete of a drive root, home or parent directory",
    ),
    (re.compile(r"\bgit\s+push\b.*(--force\b|\s-f\b)"), "force-push rewrites shared history"),
    (re.compile(r"\bgit\s+reset\s+--hard\b"), "hard reset discards uncommitted work"),
    (re.compile(r"\bgit\s+clean\s+-[a-z]*f"), "git clean -f deletes untracked files"),
    (re.compile(r"--no-verify\b"), "skipping hooks/verification is not allowed"),
    (
        re.compile(r"\bdocker\s+(system|volume|image)\s+prune\b|\bdocker\s+volume\s+rm\b"),
        "pruning Docker volumes/images can delete databases and SonarQube data",
    ),
    (
        re.compile(r"\bdocker\s+compose\b.*\bdown\b.*(-v\b|--volumes\b)"),
        "compose down -v deletes the service databases",
    ),
    (re.compile(r"\b(drop\s+(table|database)|truncate\s+table)\b", re.I), "destructive SQL"),
    (
        re.compile(r"(curl|wget|iwr|Invoke-WebRequest)\b[^|]*\|\s*(sh|bash|iex|python)", re.I),
        "piping a download into a shell",
    ),
    (
        re.compile(
            r"\b(cat|type|more|less|head|tail|Get-Content|gc)\b[^|;&]*(^|[\s/\\])\.env\b(?!\.)",
            re.I,
        ),
        "reading .env would expose secrets; use .env.example for the variable names",
    ),
    (re.compile(r"\b(printenv|env)\b\s*($|\|)|\bGet-ChildItem\s+env:", re.I), "dumping env vars"),
]


def decide(tool_input: dict) -> tuple[bool, str]:
    command = str(tool_input.get("command", ""))
    for pattern, reason in RULES:
        if pattern.search(command):
            return False, reason
    return True, ""


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    allowed, reason = decide(payload.get("tool_input") or {})
    if allowed:
        return 0
    print(
        f"Blocked by InsureHub harness (guard_shell): {reason}.\n"
        "If this is genuinely required, explain why and ask the user to run it themselves.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
