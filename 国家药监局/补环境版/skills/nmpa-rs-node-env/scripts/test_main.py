"""列表解析与失败处理测试；不发起网络请求。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from main import FetchError, fetch_page, is_challenge, parse_page


URL = "https://www.nmpa.gov.cn/yaopin/ypjgdt/index.html"


def page(rows):
    return (
        '<title>药品监管工作</title><div class="yp-child-list"><div class="list"><ul>'
        + rows
        + "</ul></div></div>"
    )


class ListTests(unittest.TestCase):
    def test_extracts_title_date_and_absolute_url(self):
        result = parse_page(
            page(
                '<li><a href="../../yaowen/example.html" title="完整标题">短标题</a><span>(2026-11-26)</span></li>'
            ),
            URL,
        )
        self.assertEqual(result["item_count"], 1)
        self.assertEqual(
            result["items"][0],
            {
                "title": "完整标题",
                "date": "2026-11-26",
                "url": "https://www.nmpa.gov.cn/yaowen/example.html",
            },
        )
        self.assertIn("完整标题", result["text"])

    def test_ignores_menu_external_links_and_duplicate_rows(self):
        valid = '<li><a href="/yaowen/a.html">记录</a><span>2026-11-26</span></li>'
        invalid = '<li><a href="/menu">无日期菜单</a></li><li><a href="https://example.com/a">外站</a><span>2026-11-26</span></li><li><a href="javascript:void(0)">按钮</a><span>2026-11-26</span></li>'
        result = parse_page(page(valid + invalid + valid), URL)
        self.assertEqual(result["item_count"], 1)

    def test_challenge_blank_and_empty_lists_are_rejected(self):
        for html in [
            "<body></body>",
            "<title>校验中</title>",
            page(""),
            page('<li><a href="/a">没有日期</a></li>'),
        ]:
            with self.subTest(html=html), self.assertRaises(FetchError):
                parse_page(html, URL)

    def test_challenge_requires_status_and_signature(self):
        response = requests.Response()
        response.status_code = 412
        response._content = b"<script>$_ts={}</script>"
        self.assertTrue(is_challenge(response))
        response._content = b"ordinary precondition failure"
        self.assertFalse(is_challenge(response))

    def test_http_failure_is_not_reported_as_old_list_success(self):
        response = requests.Response()
        response.status_code = 400
        response.url = URL
        response._content = b"<body></body>"
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            previous = output / "list.json"
            previous.write_text("previous result", encoding="utf-8")
            with patch("main.requests.Session.get", return_value=response):
                with self.assertRaises(FetchError):
                    fetch_page(URL, output)
            self.assertFalse(
                json.loads((output / "run.json").read_text(encoding="utf-8"))["success"]
            )
            self.assertEqual(previous.read_text(encoding="utf-8"), "previous result")


if __name__ == "__main__":
    unittest.main()
