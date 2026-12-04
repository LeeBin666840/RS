"""使用 requests 获取国家药监局列表；Python 计算校验 Cookie，不调用 JavaScript 引擎。"""

import argparse
import json
import hashlib
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parent
DEFAULT_URL = "https://www.nmpa.gov.cn/yaopin/ypjgdt/index.html"
from rs_python import make_cookie, UA

USER_AGENT = UA


class FetchError(RuntimeError):
    """当前抓取流程无法确认成功时抛出，不使用旧列表或旧 Cookie 代替。"""

    pass


def is_challenge(response: requests.Response) -> bool:
    """状态码与脚本标识同时匹配才求解，避免把普通 412 错误当成瑞数挑战。"""
    return response.status_code in (202, 412) and "$_ts" in response.text


def calculate_cookies(
    session: requests.Session, response: requests.Response, timeout: float
) -> dict:
    """Python 路径：下载本轮 JS -> make_cookie 解码/加密 -> 回填生成值。"""
    # 脚本来自本次挑战，不读取以前成功会话的参数。
    soup = BeautifulSoup(response.text, "html.parser")
    scripts = soup.select("script[src]")
    if len(scripts) != 1:
        raise FetchError("校验脚本数量改变，需要重新检查 Python 适配。")
    script_url = urljoin(response.url, scripts[0]["src"])
    origin, target = urlsplit(response.url), urlsplit(script_url)
    if (target.scheme, target.netloc) != (origin.scheme, origin.netloc):
        raise FetchError("校验页包含跨站脚本，需要检查新的校验流程。")
    script = session.get(script_url, headers={"Referer": response.url}, timeout=timeout)
    script.raise_for_status()
    script.encoding = "utf-8"
    try:
        name, value, metadata = make_cookie(script.text, response.text, response.url)
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        RuntimeError,
        StopIteration,
    ) as exc:
        raise FetchError(f"Python 校验计算失败：{exc}") from exc
    # 这里只写客户端计算的 T Cookie；原 Session 中的服务端 Cookie 继续保留。
    session.cookies.set(name, value, domain=origin.hostname, path="/", secure=True)
    cookie_lengths = {name: len(value)}
    cookie_digests = {name: hashlib.sha256(value.encode("utf-8")).hexdigest()}
    # 公开版仅记录名称与长度；真实值只用于当前 Session，不进入日志。
    for cookie_name, size in cookie_lengths.items():
        print(f"RS Cookie: {cookie_name}=<redacted> ({size} chars)", flush=True)
    return {
        "cookie_lengths": cookie_lengths,
        "cookie_digests": cookie_digests,
        "generated_cookie_names": [name],
        "engine": "python",
        "calculation": metadata,
        "diagnostics": [],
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
        except (FetchError, requests.RequestException, OSError) as exc:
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
    except (FetchError, requests.RequestException, OSError) as exc:
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1
    print(f"抓取成功：{page['title']}，共 {page['item_count']} 条记录")
    print(
        "页面状态："
        + " -> ".join(str(r["status"]) for r in page["navigation_responses"])
    )
    print(
        f"列表：{page['item_count']} 条，{len(page['text'])} 字符；网络请求：requests；Cookie 计算：Python"
    )
    print(f"保存目录：{args.output.resolve()}")
    print("\n本页列表 text：")
    print(page["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
