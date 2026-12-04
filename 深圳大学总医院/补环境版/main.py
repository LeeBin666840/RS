"""requests 获取深圳大学总医院栏目；Cookie 由 Node.js/sdenv 补环境计算。"""

import argparse
import json
import hashlib
import re
import sys
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

ROOT = Path(__file__).resolve().parent
DEFAULT_URL = "https://sugh.szu.edu.cn/Html/News/Columns/624/Index.html"
USER_AGENT = UA
ENGINE = "node+sdenv"


class FetchError(RuntimeError):
    """不能确认首页已通过校验时抛出，不回退旧 Cookie 或旧页面。"""


def is_challenge(response):
    """正常首页也含 $_ts；只有挑战状态码与标记同时存在才求解。"""
    return response.status_code in (202, 412) and "$_ts" in response.text


def calculate_cookies(
    session: requests.Session, response: requests.Response, timeout: float
) -> dict:
    """补环境路径：下载原站 JS -> 本目录 Node/sdenv 运行 -> 回填 Cookie。

    此版本运行原站逻辑，不手写 LCG/AES；因此可与 Python 算法逐阶段对照。
    """
    node = shutil.which("node")
    if not node:
        raise FetchError(
            "未找到 Node.js。需要 Node.js 24，并执行 npm ci --ignore-scripts。"
        )
    soup = BeautifulSoup(response.text, "html.parser")
    scripts = {}
    origin = urlsplit(response.url)
    for tag in soup.select("script[src]"):
        script_url = urljoin(response.url, tag["src"])
        target = urlsplit(script_url)
        if (target.scheme, target.netloc) != (origin.scheme, origin.netloc):
            raise FetchError("校验页包含跨站脚本，需要检查新的校验流程。")
        script = session.get(
            script_url, headers={"Referer": response.url}, timeout=timeout
        )
        script.raise_for_status()
        script.encoding = "utf-8"
        scripts[script_url] = script.text
    if not scripts:
        raise FetchError("校验页中没有找到外部 JavaScript。")
    # 对比求解前后的 Cookie，过滤 enable_ 临时探测值，确认确有生成结果。
    initial_cookies = {cookie.name: cookie.value for cookie in session.cookies}
    # stdin/stdout 是 Python 与 Node 的边界。保留 Cookie 属性，尤其 HttpOnly：
    # 该 Cookie 要随 HTTP 请求发送，但不应被仿真的页面 JS 读到。
    payload = {
        "url": response.url,
        "html": response.text,
        "scripts": scripts,
        "user_agent": session.headers["User-Agent"],
        "cookies": [
            {
                "name": c.name,
                "value": c.value,
                "domain": c.domain,
                "path": c.path,
                "secure": c.secure,
                "httpOnly": c.has_nonstandard_attr("HttpOnly"),
            }
            for c in session.cookies
        ],
    }
    # 不把令牌放进命令行参数。20 秒为本地计算的独立超时，防止子进程挂起。
    # cwd/脚本都指向本版本目录，所以从项目根目录运行入口也能定位依赖。
    result = subprocess.run(
        [
            node,
            "--allow-natives-syntax",
            "--max-old-space-size=512",
            str(ROOT / "rs_cookie.cjs"),
        ],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=20,
        cwd=ROOT,
    )
    if result.returncode:
        raise FetchError(
            f"本地 JavaScript 计算失败，退出码 {result.returncode}；原始 stderr 已隐藏"
        )
    try:
        output = json.loads(result.stdout)
        cookies = output["cookies"]
    except (ValueError, KeyError, TypeError) as exc:
        raise FetchError("本地 JavaScript 没有返回有效的 Cookie JSON。") from exc
    changed = [
        c
        for c in cookies
        if initial_cookies.get(c["name"]) != c["value"]
        and not c["name"].startswith("enable_")
    ]
    if not changed:
        raise FetchError(f"未生成新的校验 Cookie：{output.get('diagnostics', [])}")
    # 将浏览器式 CookieJar 的属性带回 requests，不仅仅复制 name/value。
    for cookie in cookies:
        session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=cookie["domain"],
            path=cookie["path"],
            secure=cookie["secure"],
            rest={"HttpOnly": None} if cookie["httpOnly"] else {},
        )
    cookie_lengths = {c["name"]: len(c["value"]) for c in changed}
    cookie_digests = {
        c["name"]: hashlib.sha256(c["value"].encode("utf-8")).hexdigest()
        for c in changed
    }
    # 公开版仅记录名称与长度；真实值只用于当前 Session，不进入日志。
    for cookie_name, size in cookie_lengths.items():
        print(f"RS Cookie: {cookie_name}=<redacted> ({size} chars)", flush=True)
    return {
        "cookie_lengths": cookie_lengths,
        "cookie_digests": cookie_digests,
        "generated_cookie_names": [c["name"] for c in changed],
        "engine": "node+sdenv",
        "diagnostics": output.get("diagnostics", []),
    }


def parse_page(html, url):
    """同时验收标题、栏目名和带日期的列表，排除 200 校验壳与错误页。"""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    heading = soup.select_one("h2.title_header")
    column = heading.get_text(" ", strip=True) if heading else ""
    container = soup.select_one("ul#zoom.column_list")
    if (
        title != "提升患者就医感受十二项行动-深圳大学总医院"
        or column != "提升患者就医感受十二项行动"
        or container is None
    ):
        raise FetchError("响应缺少预期医院标题、栏目标题或列表容器")
    records = []
    for item in container.select("li"):
        anchor, date = item.select_one("a.dy_title[href]"), item.select_one(".date")
        if anchor is None or date is None:
            raise FetchError("栏目条目缺少标题链接或日期，需要检查页面模板")
        link = urljoin(url, anchor["href"])
        label, day = anchor.get_text(" ", strip=True), date.get_text(strip=True)
        if (
            not label
            or urlsplit(link).scheme not in ("http", "https")
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)
        ):
            raise FetchError("栏目条目标题、日期或链接格式不符")
        # 原栏目包含微信公众号链接，按原链接输出，不下载外站文章。
        records.append({"date": day, "title": label, "url": link})
    if not records:
        raise FetchError("当前栏目列表为空，不能确认抓取成功")
    text = (
        title
        + "\n\n"
        + "\n\n".join(f"{row['date']} {row['title']}\n{row['url']}" for row in records)
    )
    return {
        "url": url,
        "title": title,
        "column": column,
        "text": text,
        "records": records,
    }


def fetch_page(url, output_dir, timeout=30):
    """一轮挑战求解与一次重试；HTML/JS/重试共享 Session，只读取公开栏目。"""
    if url != DEFAULT_URL:
        raise FetchError("当前实现只验收指定深圳大学总医院栏目首页。")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    responses = []
    solver = {}
    with requests.Session() as session:
        session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )
        try:
            response = session.get(url, timeout=timeout)
            response.encoding = "utf-8"
            responses.append({"url": response.url, "status": response.status_code})
            (output_dir / "first-response.html").write_text(
                response.text, encoding="utf-8"
            )
            if is_challenge(response):
                solver = calculate_cookies(session, response, timeout)
                response = session.get(url, headers={"Referer": url}, timeout=timeout)
                response.encoding = "utf-8"
                responses.append({"url": response.url, "status": response.status_code})
            if response.status_code != 200:
                raise FetchError(f"栏目校验未通过，HTTP {response.status_code}。")
            page = parse_page(response.text, response.url)
        except Exception as exc:
            if "response" in locals():
                (output_dir / "failure.html").write_text(
                    response.text, encoding="utf-8"
                )
            (output_dir / "run.json").write_text(
                json.dumps(
                    {
                        "success": False,
                        "error": f"{type(exc).__name__}: {exc}",
                        "responses": responses,
                        "fetched_at": datetime.now(timezone.utc).isoformat(),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            raise
        page.update(
            {
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "transport": "requests",
                "navigation_responses": responses,
                "solver": solver,
            }
        )
        for name, content in (
            ("page.html", response.text),
            ("page.txt", page["text"]),
            ("list.txt", page["text"]),
        ):
            (output_dir / name).write_text(content, encoding="utf-8")
        (output_dir / "page.json").write_text(
            json.dumps(page, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (output_dir / "list.json").write_text(
            json.dumps(page["records"], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (output_dir / "run.json").write_text(
            json.dumps(
                {
                    "success": True,
                    "responses": responses,
                    "title": page["title"],
                    "text_chars": len(page["text"]),
                    "record_count": len(page["records"]),
                    "cookie_engine": solver.get("engine", "not_needed"),
                    "fetched_at": page["fetched_at"],
                    "transport": "requests",
                    "scope": "public news column 624 only",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "requests")
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout 必须大于零")
    try:
        page = fetch_page(DEFAULT_URL, args.output, args.timeout)
    except (FetchError, requests.RequestException, OSError) as exc:
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1
    print(f"栏目校验通过：{page['title']}")
    print("状态：" + " → ".join(str(r["status"]) for r in page["navigation_responses"]))
    print(f"计算方式：{ENGINE}；输出目录：{args.output.resolve()}")
    print("\n正常栏目 text：\n" + page["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
