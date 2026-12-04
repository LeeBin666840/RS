"""有限请求头对照示例；仅手动运行，报告不保存 Cookie 原值。"""

import argparse
import json
import os
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

URL = "https://www.nmpa.gov.cn/yaopin/ypjgdt/index_1.html"
ROOT = Path(__file__).resolve().parent
BASELINE = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
WINDOWS_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
LANGUAGE = "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6"
REFERER = "https://www.nmpa.gov.cn/yaopin/ypjgdt/index.html"
ACCESSIBILITY = "arialoadData=true; ariawapChangeViewPort=true; visualdevice=pc; ariauseGraymode=false"
BROWSER = {
    **BASELINE,
    "User-Agent": WINDOWS_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
    "Accept-Language": LANGUAGE,
    "Accept-Encoding": "gzip, deflate, br, zstd",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-User": "?1",
    "Sec-Fetch-Dest": "document",
    "Referer": REFERER,
}


def describe_cookie(header):
    pairs = [pair.strip().split("=", 1) for pair in header.split(";") if "=" in pair]
    return [{"name": name, "value_length": len(value)} for name, value in pairs]


def run_case(name, headers):
    acquired = {}
    item = {"case": name, "checked_at": datetime.now(timezone.utc).isoformat()}
    with requests.Session() as session:
        session.headers.update(headers)
        item["request_headers"] = {
            key: value
            for key, value in session.headers.items()
            if key.lower() != "cookie"
        }
        item["sent_cookies"] = describe_cookie(session.headers.get("Cookie", ""))
        try:
            response = session.get(URL, timeout=20)
            response.encoding = "utf-8"
            html = response.text
            soup = BeautifulSoup(html, "html.parser")
            container = soup.select_one(".yp-child-list .list ul")
            item.update(
                {
                    "status": response.status_code,
                    "final_url": response.url,
                    "redirect_statuses": [r.status_code for r in response.history],
                    "has_ts": "$_ts" in html,
                    "title": soup.title.get_text(strip=True) if soup.title else None,
                    "list_rows": len(container.select("li")) if container else 0,
                    "content_encoding": response.headers.get("Content-Encoding"),
                    "server_cookie_names": [c.name for c in session.cookies],
                    "response_headers": {
                        key: value
                        for key, value in response.headers.items()
                        if key.lower() != "set-cookie"
                    },
                }
            )
            item["normal_page"] = (
                item["status"] == 200
                and item["title"] is not None
                and "药品监管工作" in item["title"]
                and item["list_rows"] > 0
            )
            # 只取本环境首访下发的 acw_tc 作为对照，不带入同轮瑞数 S Cookie。
            acquired = {c.name: c.value for c in session.cookies if c.name == "acw_tc"}
        except requests.RequestException as exc:
            item["error"] = str(exc)
    print(
        f"{name}: HTTP {item.get('status', 'error')}, ts={item.get('has_ts')}, normal={item.get('normal_page')}",
        flush=True,
    )
    return item, acquired


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results.json")
    args = parser.parse_args()
    screenshot_cookie = os.environ.get("NMPA_SCREENSHOT_COOKIE", "")
    cases = [
        ("baseline_start", BASELINE),
        ("windows_ua_only_approx", {**BASELINE, "User-Agent": WINDOWS_UA}),
        ("zh_language_only_approx", {**BASELINE, "Accept-Language": LANGUAGE}),
        ("same_origin_referer_only_approx", {**BASELINE, "Referer": REFERER}),
        ("accessibility_cookies_only", {**BASELINE, "Cookie": ACCESSIBILITY}),
        ("browser_headers_approx_no_cookie", BROWSER),
    ]
    if screenshot_cookie:
        cases.extend(
            [
                ("screenshot_cookies_only", {**BASELINE, "Cookie": screenshot_cookie}),
                (
                    "browser_approx_with_screenshot_cookies",
                    {**BROWSER, "Cookie": screenshot_cookie},
                ),
            ]
        )
    report = {
        "url": URL,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "client": {"requests": requests.__version__, "tls": ssl.OPENSSL_VERSION},
        "approximate_fields": [
            "User-Agent",
            "Accept",
            "Accept-Language",
            "Referer",
            "sec-ch-ua",
        ],
        "limitations": [
            "The screenshot truncates several fields; these runs do not exactly reproduce the original request.",
            "Same local runtime and proxy settings are used; the actual public source IP/edge node was not measured or pinned.",
            "Requests cannot reproduce Reqable's TLS handshake or its connection history by changing HTTP headers.",
            "Requests here only decodes gzip/deflate; any br/zstd response requires inspecting its status separately from body classification.",
            "A screenshot cookie may be expired or tied to a different network context; failure here does not prove it is irrelevant on the user's network.",
        ],
        "runs": [],
    }
    local_acw = {}
    for name, headers in cases:
        item, acquired = run_case(name, headers)
        if name == "baseline_start":
            local_acw = acquired
        report["runs"].append(item)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        time.sleep(0.5)
    if local_acw:
        item, _ = run_case(
            "local_fresh_acw_only",
            {**BASELINE, "Cookie": f"acw_tc={local_acw['acw_tc']}"},
        )
        report["runs"].append(item)
    item, _ = run_case("baseline_end", BASELINE)
    report["runs"].append(item)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"报告：{args.output.resolve()}")


if __name__ == "__main__":
    main()
