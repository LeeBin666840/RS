"""检查 Git 待提交文件；仅输出文件名和规则名，不回显疑似秘密。"""

import argparse
import io
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".idea",
    ".npm-cache",
    ".ruff_cache",
    "output",
    "dist",
    "diagnostics",
    ".publish",
}
PRIVATE_SUFFIXES = {
    ".zip",
    ".har",
    ".pcap",
    ".pcapng",
    ".log",
    ".pem",
    ".key",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".html",
    ".bin",
    ".pyc",
}
RULES = {
    "github-token": re.compile(
        rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b"
    ),
    "aws-access-key": re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "private-key": re.compile(
        rb"-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----"
    ),
    "authorization-literal": re.compile(
        rb"(?i)authorization[\x22\x27]?\s*[:=]\s*[\x22\x27](?:Bearer|Basic)\s+[A-Za-z0-9_+/=.\-]{16,}"
    ),
    "cookie-literal": re.compile(
        rb"(?:JSESSIONID|acw_tc|F2RPud6G9GkQ[OP]|CKvDhNH2GZib[OP]|NfBCSins2Oyw[ST])=[A-Za-z0-9_+/.\-]{48,}"
    ),
    "personal-windows-path": re.compile(
        rb"[A-Za-z]:[/\\]+Users[/\\]+[^\s\x22\x27<>]+", re.I
    ),
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def index_blobs(names):
    """单次批量读取暂存对象，避免 Windows 为每个文件启动一个 Git 进程。"""
    if any(b"\n" in name or b"\r" in name for name in names):
        raise ValueError("暂不支持含换行的文件名")
    result = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=ROOT,
        input=b"".join(b":" + name + b"\n" for name in names),
        capture_output=True,
        check=True,
    )
    stream = io.BytesIO(result.stdout)
    blobs = {}
    for name in names:
        header = stream.readline().rstrip(b"\n").split()
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError("无法读取暂存对象，停止提交检查")
        size = int(header[2])
        blobs[name] = stream.read(size)
        if len(blobs[name]) != size or stream.read(1) != b"\n":
            raise ValueError("暂存对象数据截断")
    return blobs


def path_errors(name):
    path = PurePosixPath(name)
    reasons = []
    if set(path.parts) & PRIVATE_DIRS or path.suffix.lower() in PRIVATE_SUFFIXES:
        reasons.append("private-artifact")
    if path.name in {
        "session.json",
        "cookies.json",
        "credentials.json",
        "results.json",
        ".env",
    } or path.name.startswith(".env."):
        reasons.append("private-state-file")
    if name.endswith("fixtures/menu_profile.js"):
        reasons.append("downloaded-website-script")
    return reasons


def inspect_content(name, data):
    reasons = path_errors(name)
    if len(data) > 2_000_000 or b"\0" in data:
        reasons.append("binary-or-oversized-file")
    for label, rule in RULES.items():
        if rule.search(data):
            reasons.append(label)
    if "/fixtures/" in name:
        if name.endswith(".json"):
            try:
                sample = json.loads(data)
                if "synthetic" not in str(sample.get("source", "")).lower():
                    reasons.append("fixture-not-declared-synthetic")
            except (ValueError, AttributeError):
                reasons.append("invalid-fixture-json")
        elif name.endswith(".js") and not data.startswith(b"// Synthetic"):
            reasons.append("unreviewed-script-fixture")
    return sorted(set(reasons))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--staged", action="store_true", help="读取 Git 暂存区的实际文件内容"
    )
    parser.add_argument(
        "--all", action="store_true", help="同时检查未跟踪但未忽略的源码"
    )
    args = parser.parse_args()
    if args.staged:
        names = git(
            "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"
        ).split(b"\0")
    else:
        command = ["ls-files", "-z"] + (
            ["--cached", "--others", "--exclude-standard"] if args.all else []
        )
        names = git(*command).split(b"\0")
    names = sorted(set(n for n in names if n))
    staged = index_blobs(names) if args.staged else {}
    errors, total = [], 0
    for raw in names:
        name = raw.decode("utf-8")
        path = ROOT / name
        if path.is_symlink():
            errors.append({"file": name, "rules": ["symlink-not-reviewed"]})
            continue
        data = staged[raw] if args.staged else path.read_bytes()
        total += 1
        found = inspect_content(name, data)
        if found:
            errors.append({"file": name, "rules": found})
    print(
        json.dumps(
            {"checked_files": total, "passed": not errors, "findings": errors},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
