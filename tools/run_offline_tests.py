"""运行所有平台及发布保护测试；测试过程不访问目标站点。"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ("兰大新闻", "国家药监局", "海关企业信用公示", "深圳大学总医院")


def main():
    total = 0
    for platform in PLATFORMS:
        for version in ("纯算版", "补环境版"):
            folder = ROOT / platform / version
            tests = sorted(p.name for p in folder.glob("test_*.py"))
            result = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "unittest", "-q", *tests],
                cwd=folder,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            print(
                f"{platform}/{version}: {'PASS' if not result.returncode else 'FAIL'}",
                flush=True,
            )
            if result.returncode:
                print(result.stdout + result.stderr)
                return result.returncode
            matched = re.search(r"Ran (\d+) tests?", result.stderr)
            total += int(matched[1]) if matched else 0
    print(f"平台离线测试通过：{total} 项", flush=True)
    return subprocess.call(
        [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-v",
        ],
        cwd=ROOT,
    )


if __name__ == "__main__":
    raise SystemExit(main())
