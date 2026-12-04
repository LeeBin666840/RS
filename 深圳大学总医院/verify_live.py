"""手动联网验收两版栏目；每版两次新 Session，Python 阶段禁止子进程。"""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent


def load_entry(version):
    folder = ROOT / version
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(version, folder / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    report = {"checked_at": datetime.now(timezone.utc).isoformat(), "runs": []}
    cookies = set()
    texts = []
    for version in ("纯算版", "补环境版"):
        entry = load_entry(version)
        for attempt in (1, 2):
            stdout = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(contextlib.redirect_stdout(stdout))
                if version == "纯算版":
                    for obj, name in (
                        (subprocess, "Popen"),
                        (os, "system"),
                        (os, "startfile"),
                    ):
                        stack.enter_context(
                            patch.object(
                                obj,
                                name,
                                side_effect=AssertionError("Python 验收期间禁止子进程"),
                                create=True,
                            )
                        )
                page = entry.fetch_page(
                    entry.DEFAULT_URL, ROOT / version / "output/requests"
                )
            statuses = [r["status"] for r in page["navigation_responses"]]
            # 本验收用于覆盖挑战求解；网站直接 200 需要另外记录，不能冒充求解已测试。
            if statuses != [412, 200] or page["solver"]["diagnostics"]:
                raise AssertionError(f"未完整覆盖挑战或出现 JS 错误：{statuses}")
            names = page["solver"]["generated_cookie_names"]
            cookie_digest = next(iter(page["solver"]["cookie_digests"].values()))
            cookie_chars = next(iter(page["solver"]["cookie_lengths"].values()))
            cookies.add(cookie_digest)
            texts.append(page["text"])
            run = {
                "version": version,
                "attempt": attempt,
                "statuses": statuses,
                "title": page["title"],
                "text_chars": len(page["text"]),
                "record_count": len(page["records"]),
                "solver": page["solver"],
                "cookie_chars": cookie_chars,
                "subprocess_blocked": version == "纯算版",
            }
            report["runs"].append(run)
            print(
                f"{version} #{attempt}: {statuses}, {len(page['text'])} 字符",
                flush=True,
            )
    report["success"] = True
    report["same_text_in_all_runs"] = all(text == texts[0] for text in texts)
    report["distinct_generated_cookies"] = len(cookies)
    if not report["same_text_in_all_runs"] or len(cookies) != 4:
        raise AssertionError("页面不同或 Cookie 重用，需要检查是否恰逢网站更新")
    output = ROOT / "output/verification.json"
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"验收通过：{output}")


if __name__ == "__main__":
    main()
