"""使用 requests 获取兰大新闻；Python 计算校验 Cookie，不调用 JavaScript 引擎。"""

import argparse
import json
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parent
DEFAULT_URL = "https://news.lzu.edu.cn/info/1052/1195455.htm"
from rs_python import make_cookie, UA

USER_AGENT = UA


class FetchError(RuntimeError):
    """当前抓取流程无法确认成功时抛出，不使用旧正文或旧 Cookie 代替。"""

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
    # 这里只写客户端计算的 P Cookie；原 Session 中的服务端 Cookie 继续保留。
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


def parse_article(html: str, url: str) -> dict:
    """验证新闻模板并提取可读 text；HTTP 200 本身不足以证明拿到了正文。"""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one("h1")
    content = soup.select_one("#vsb_content, .v_news_content")
    if title is None or content is None:
        raise FetchError("响应中没有文章标题或正文，不能判定抓取成功。")
    images = [
        {"url": urljoin(url, image["src"]), "alt": image.get("alt", "")}
        for image in content.select("img[src]")
    ]
    for tag in content.select("script, style"):
        tag.decompose()
    text = content.get_text("\n", strip=True)
    title_text = title.get_text(" ", strip=True)
    if not title_text or not text:
        raise FetchError("文章标题或正文为空。")
    return {"url": url, "title": title_text, "text": text, "images": images}


def fetch_article(url: str, output_dir: Path, timeout: float = 30) -> dict:
    """统一请求链：首访 -> 按需计算 Cookie -> 再访 -> 正文验收 -> 输出。"""
    if urlsplit(url).hostname != "news.lzu.edu.cn" or urlsplit(url).scheme != "https":
        raise FetchError("当前适配仅支持 https://news.lzu.edu.cn 的新闻页面。")
    output_dir.mkdir(parents=True, exist_ok=True)
    responses = []
    solver = {}
    # HTML、校验 JS 和二次文章请求使用同一个 Session，保留服务端 O Cookie。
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
            # 必须同时满足状态码和非空正文，不把校验页/空页面保存成成功文章。
            article = parse_article(response.text, response.url)
        except (FetchError, requests.RequestException, OSError) as exc:
            # run.json 记录最近一次是否成功，旧 article 文件仅保留为历史结果。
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
        article.update(
            {
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "transport": "requests",
                "navigation_responses": responses,
                "solver": solver,
            }
        )
        (output_dir / "article.json").write_text(
            json.dumps(article, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (output_dir / "article.txt").write_text(
            f"{article['title']}\n{article['url']}\n\n{article['text']}\n",
            encoding="utf-8",
        )
        (output_dir / "page.html").write_text(response.text, encoding="utf-8")
        (output_dir / "run.json").write_text(
            json.dumps(
                {
                    "success": True,
                    "responses": responses,
                    "title": article["title"],
                    "body_chars": len(article["text"]),
                    "fetched_at": article["fetched_at"],
                    "transport": "requests",
                    "cookie_engine": solver.get("engine", "not_needed"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return article


def main() -> int:
    """命令行入口：读取参数并打印真实 Cookie、状态码和正常正文。"""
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
        article = fetch_article(args.url, args.output, args.timeout)
    except (FetchError, requests.RequestException, OSError) as exc:
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1
    print(f"抓取成功：{article['title']}")
    print(
        "页面状态："
        + " -> ".join(str(r["status"]) for r in article["navigation_responses"])
    )
    print(f"正文：{len(article['text'])} 字符；网络请求：requests；Cookie 计算：Python")
    print(f"保存目录：{args.output.resolve()}")
    print("\n文章正文：")
    print(article["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
