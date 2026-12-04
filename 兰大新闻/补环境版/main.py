"""使用 requests 获取兰大新闻；Node.js + sdenv 计算校验 Cookie，不启动浏览器。"""

import argparse
import json
import hashlib
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parent
DEFAULT_URL = "https://news.lzu.edu.cn/info/1052/1195455.htm"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class FetchError(RuntimeError):
    """当前抓取流程无法确认成功时抛出，不使用旧正文或旧 Cookie 代替。"""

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
        except (
            FetchError,
            requests.RequestException,
            subprocess.SubprocessError,
            OSError,
        ) as exc:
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
    except (
        FetchError,
        requests.RequestException,
        subprocess.SubprocessError,
        OSError,
    ) as exc:
        print(f"抓取失败：{exc}", file=sys.stderr)
        return 1
    print(f"抓取成功：{article['title']}")
    print(
        "页面状态："
        + " -> ".join(str(r["status"]) for r in article["navigation_responses"])
    )
    print(
        f"正文：{len(article['text'])} 字符；网络请求：requests；Cookie 计算：Node.js 补环境"
    )
    print(f"保存目录：{args.output.resolve()}")
    print("\n文章正文：")
    print(article["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
