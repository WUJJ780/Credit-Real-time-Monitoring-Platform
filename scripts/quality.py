"""Check every Python file. Only exact, unchanged legacy findings may pass."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / ".quality-baseline.json"
COMMANDS = {
    "lint": ("ruff", "check", "--output-format=json", "."),
    "format": ("ruff", "format", "--check", "."),
    "types": ("mypy", "--output=json", "."),
}


def relative_name(filename: str) -> str:
    return (ROOT / filename).resolve().relative_to(ROOT).as_posix()


def parse_report(check: str, output: str) -> dict[str, list[str]]:
    findings: dict[str, list[str]] = defaultdict(list)
    if check == "lint":
        for row in json.loads(output):
            name = relative_name(row["filename"])
            line = row["location"]["row"]
            findings[name].append(f"{line} {row['code']} {row['message']}")
    elif check == "format":
        for line_text in output.splitlines():
            if line_text.startswith("Would reformat: "):
                name = relative_name(line_text.removeprefix("Would reformat: "))
                findings[name].append("Run python -m ruff format on this file")
    else:
        for line_text in output.splitlines():
            # MyPy JSON 模式无错误时可能仅输出一个换行符。
            if not line_text.strip():
                continue
            row = json.loads(line_text)
            if row["severity"] == "error":
                name = relative_name(row["file"])
                findings[name].append(f"{row['line']} {row['code']} {row['message']}")
    return findings


def collect(check: str) -> dict[str, list[str]]:
    result = subprocess.run(
        [sys.executable, "-m", *COMMANDS[check]],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    # A configuration failure or an unexpected report must never become a green check.
    if result.returncode not in (0, 1):
        raise RuntimeError(f"{check} exited {result.returncode}: {result.stdout[:1000]}")
    findings = parse_report(check, result.stdout)
    if bool(result.returncode) != bool(findings):
        raise RuntimeError(f"Inconsistent {check} report: {result.stdout[:1000]}")
    return findings


def fingerprint(path: Path, messages: list[str]) -> str:
    """Normalize CRLF for Windows. Include diagnostics to catch cross-module regressions."""
    source = path.read_text(encoding="utf-8")
    content = json.dumps([source, sorted(messages)], ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def check_project(check: str, baseline: dict[str, str]) -> bool:
    findings = collect(check)
    legacy = 0
    failed = False
    for name, messages in sorted(findings.items()):
        if baseline.get(name) == fingerprint(ROOT / name, messages):
            legacy += len(messages)
            continue
        failed = True
        for message in messages:
            print(f"{name}:{message}")
    # A resolved issue must not be allowed to return under its old fingerprint.
    for name in sorted(baseline.keys() - findings.keys()):
        print(f"{name}: remove obsolete {check} entry from {BASELINE.name}")
        failed = True
    print(f"{check}: {legacy} unchanged legacy findings, {len(findings)} affected files")
    return not failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=COMMANDS)
    check = parser.parse_args().check
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    return 0 if check_project(check, baseline[check]) else 1


if __name__ == "__main__":
    sys.exit(main())
