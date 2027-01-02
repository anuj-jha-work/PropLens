"""Reject recognizable live credentials from tracked repository files."""

import re
import subprocess
from pathlib import Path

PATTERNS = {
    "Brevo API key": r"xkey" + r"sib-[A-Za-z0-9_-]{25,}",
    "Google API key": r"AI" + r"za[0-9A-Za-z_-]{30,}",
    "Gemini auth key": r"AQ" + r"\.[A-Za-z0-9_-]{30,}",
    "API.SH key": r"ash" + r"_[A-Za-z0-9_-]{20,}",
    "GitHub token": r"gh[opsu]" + r"_[A-Za-z0-9]{30,}",
    "Private key": r"-----BEGIN " + r"(?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
}


def main() -> int:
    tracked = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    findings: list[str] = []
    for name in filter(None, tracked):
        try:
            content = Path(name).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for label, pattern in PATTERNS.items():
            if re.search(pattern, content):
                findings.append(f"{name}: {label}")
    if findings:
        print("Potential credentials found in tracked files (values hidden):")
        print("\n".join(findings))
        return 1
    print(f"No recognizable credentials in {len(tracked) - 1} tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
