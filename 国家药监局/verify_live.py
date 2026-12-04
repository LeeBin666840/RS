r"""手动联网验收：两种实现分别建立新会话，纯 Python 阶段禁止启动子进程。

在项目根目录运行：.venv\Scripts\python.exe -X utf8 国家药监局\verify_live.py
不会复用磁盘上的 Cookie，也不会把 Cookie 原文写入验收报告。
"""

import contextlib
import importlib.util
import io
import json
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
    records = []
    cookie_hashes = set()
    for version in ("纯算版", "补环境版"):
        entry = load_entry(version)
        for attempt in (1, 2):
            captured = io.StringIO()
            guard = (
                patch.object(
                    subprocess,
                    "Popen",
                    side_effect=AssertionError("纯 Python 验收期间不允许启动子进程"),
                )
                if version == "纯算版"
                else contextlib.nullcontext()
            )
            with guard, contextlib.redirect_stdout(captured):
                page = entry.fetch_page(
                    entry.DEFAULT_URL, ROOT / version / "output" / "requests"
                )
            statuses = [r["status"] for r in page["navigation_responses"]]
            if statuses != [412, 200]:
                raise AssertionError(f"本轮未完整覆盖挑战求解：{statuses}")
            if page["item_count"] < 1 or page["solver"]["diagnostics"]:
                raise AssertionError("列表为空或桥接器报告异常")
            names = page["solver"]["generated_cookie_names"]
            cookie_digest = next(iter(page["solver"]["cookie_digests"].values()))
            cookie_chars = next(iter(page["solver"]["cookie_lengths"].values()))
            cookie_hashes.add(cookie_digest)
            records.append(page["items"])
            run = {
                "version": version,
                "attempt": attempt,
                "statuses": statuses,
                "item_count": page["item_count"],
                "title": page["title"],
                "cookie_names": names,
                "cookie_chars": cookie_chars,
                "subprocess_blocked": version == "纯算版",
                "solver": page["solver"],
            }
            report["runs"].append(run)
            print(
                f"{version} #{attempt}: {statuses}, {page['item_count']} 条", flush=True
            )
    report["same_items_in_all_runs"] = all(items == records[0] for items in records)
    report["distinct_generated_cookies"] = len(cookie_hashes)
    if not report["same_items_in_all_runs"] or len(cookie_hashes) != 4:
        raise AssertionError("四轮列表不一致或 Cookie 被复用；需检查是否恰逢网站更新")
    output = ROOT / "output" / "verification.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"验收通过：{output}")


if __name__ == "__main__":
    main()
