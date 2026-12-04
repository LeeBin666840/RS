"""使用 requests 获取国家药监局列表；Node.js + sdenv 计算校验 Cookie，不启动浏览器。"""

import argparse
import json
import hashlib
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parent
DEFAULT_URL = "https://www.nmpa.gov.cn/yaopin/ypjgdt/index.html"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class FetchError(RuntimeError):
    """当前抓取流程无法确认成功时抛出，不使用旧列表或旧 Cookie 代替。"""

    pass


def is_challenge(response: requests.Response) -> bool:
    """状态码与脚本标识同时匹配才求解，避免把普通 412 错误当成瑞数挑战。"""
    return response.status_code in (202, 412) and "$_ts" in response.text


def calculate_cookies(
    session: requests.Session, response: requests.Response, timeout: float
) -> dict:
    """补环境路径：下载原站 JS -> Node/sdenv 运行 -> 回填 Cookie。"""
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


def parse_page(html: str, url: str) -> dict:
    """验证正常列表容器，再提取本页标题、发布日期和完整链接。"""
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one(".yp-child-list .list ul")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if container is None or "药品监管工作" not in title:
        raise FetchError("响应中未找到药品监管工作列表，不能判定校验通过。")
    items = []
    seen = set()
    for row in container.select("li"):
        anchor = row.select_one("a[href]")
        date = re.search(r"\b\d{4}-\d{2}-\d{2}\b", row.get_text(" ", strip=True))
        if anchor is None or date is None:
            continue
        link = urljoin(url, anchor["href"])
        if urlsplit(link).hostname != "www.nmpa.gov.cn" or urlsplit(
            link
        ).scheme not in ("http", "https"):
            continue
        heading = (anchor.get("title") or anchor.get_text(" ", strip=True)).strip()
        if not heading or link in seen:
            continue
        seen.add(link)
        items.append({"title": heading, "date": date[0], "url": link})
    if not items:
        raise FetchError("列表容器存在，但没有提取到有效的带日期记录。")
    text = "\n\n".join(
        f"{item['date']}  {item['title']}\n{item['url']}" for item in items
    )
    return {
        "url": url,
        "title": title,
        "text": text,
        "items": items,
        "item_count": len(items),
    }


def fetch_page(url: str, output_dir: Path, timeout: float = 30) -> dict:
    """统一请求链：首访 -> 按需计算 Cookie -> 再访 -> 列表验收 -> 输出。"""
    if urlsplit(url).hostname != "www.nmpa.gov.cn" or urlsplit(url).scheme != "https":
        raise FetchError("当前适配仅支持 https://www.nmpa.gov.cn 的列表页面。")
    output_dir.mkdir(parents=True, exist_ok=True)
    responses = []
    solver = {}
    # HTML、校验 JS 和二次列表请求使用同一个 Session，保留服务端 Cookie（本平台含 S 与 acw_tc）。
    # 两个版本的差别集中在 calculate_cookies，下面的网络流程便于逐段对照。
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
            # 只进行一轮求解与重试；Cookie 写回同一 Session 后由 requests 自动发送。
            if is_challenge(response):
                solver = calculate_cookies(session, response, timeout)
                response = session.get(
                    url, headers={"Referer": response.url}, timeout=timeout
                )
                response.encoding = "utf-8"
                responses.append({"url": response.url, "status": response.status_code})
            if response.status_code != 200:
                raise FetchError(f"校验未通过，HTTP 状态 {response.status_code}。")
            # 必须同时满足状态码和有效列表，不把校验页/空页面保存成成功结果。
            page = parse_page(response.text, response.url)
        except (
            FetchError,
            requests.RequestException,
            subprocess.SubprocessError,
            OSError,
        ) as exc:
            # run.json 记录最近一次是否成功，旧 page 文件仅保留为历史结果。
            if "response" in locals():
                (output_dir / "failure.html").write_text(
                    response.text, encoding="utf-8"
                )
            (output_dir / "run.json").write_text(
                json.dumps(
                    {
                        "success": False,
                        "error": str(exc),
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
        (output_dir / "list.json").write_text(
            json.dumps(page, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (output_dir / "list.txt").write_text(
            f"{page['title']}\n{page['url']}\n\n{page['text']}\n",
            encoding="utf-8",
        )
        (output_dir / "page.html").write_text(response.text, encoding="utf-8")
        (output_dir / "run.json").write_text(
            json.dumps(
                {
                    "success": True,
                    "responses": responses,
                    "title": page["title"],
                    "body_chars": len(page["text"]),
                    "item_count": page["item_count"],
                    "fetched_at": page["fetched_at"],
                    "transport": "requests",
                    "cookie_engine": solver.get("engine", "not_needed"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return page


def main() -> int:
    """命令行入口：读取参数并打印真实 Cookie、状态码和正常列表。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default=DEFAULT_URL)
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "requests")
    parser.add_argument(
        "--timeout", type=float, default=30, help="单次 HTTP 请求超时（秒）"
    )
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout 必须大于 0")
    try:
        page = fetch_page(args.url, args.output, args.timeout)
    except (
        FetchError,
        requests.RequestException,
        subprocess.SubprocessError,
        OSError,
    ) as exc:
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1
    print(f"抓取成功：{page['title']}，共 {page['item_count']} 条记录")
    print(
        "页面状态："
        + " -> ".join(str(r["status"]) for r in page["navigation_responses"])
    )
    print(
        f"列表：{page['item_count']} 条，{len(page['text'])} 字符；网络请求：requests；Cookie 计算：Node.js 补环境"
    )
    print(f"保存目录：{args.output.resolve()}")
    print("\n本页列表 text：")
    print(page["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
