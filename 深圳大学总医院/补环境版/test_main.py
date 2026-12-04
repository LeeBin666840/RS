"""栏目业务解析、挑战识别和失败记录；不发出网络请求。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from main import DEFAULT_URL, FetchError, fetch_page, is_challenge, parse_page

HTML = """<title>提升患者就医感受十二项行动-深圳大学总医院</title>
<script>$_ts={};</script><h2 class="title_header">提升患者就医感受十二项行动</h2>
<ul class="column_list" id="zoom"><li><a class="dy_title" href="/Html/News/Articles/11983.html">义诊活动</a><span class="date">2025-06-19</span></li>
<li><a class="dy_title" href="https://mp.weixin.qq.com/s/example">栏目外链</a><span class="date">2025-06-13</span></li></ul>"""


class ColumnTests(unittest.TestCase):
    def test_records_dates_absolute_urls_and_text(self):
        page = parse_page(HTML, DEFAULT_URL)
        self.assertEqual(len(page["records"]), 2)
        self.assertEqual(page["records"][0]["date"], "2025-06-19")
        self.assertEqual(
            page["records"][0]["url"],
            "https://sugh.szu.edu.cn/Html/News/Articles/11983.html",
        )
        self.assertEqual(
            page["records"][1]["url"], "https://mp.weixin.qq.com/s/example"
        )
        self.assertNotIn("$_ts", page["text"])

    def test_title_without_actual_column_is_not_success(self):
        with self.assertRaises(FetchError):
            parse_page(
                "<title>提升患者就医感受十二项行动-深圳大学总医院</title>", DEFAULT_URL
            )

    def test_invalid_record_stops_instead_of_dropping_data(self):
        for broken in (
            HTML.replace('class="date"', 'class="missing"'),
            HTML.replace("2025-06-19", "验证码"),
        ):
            with self.subTest(html=broken), self.assertRaises(FetchError):
                parse_page(broken, DEFAULT_URL)

    def test_status_and_marker_both_required_for_challenge(self):
        response = requests.Response()
        response.status_code = 200
        response.encoding = "utf-8"
        response._content = HTML.encode()
        self.assertFalse(is_challenge(response))
        response.status_code = 412
        self.assertTrue(is_challenge(response))
        response._content = b"ordinary HTTP error"
        self.assertFalse(is_challenge(response))

    def test_failure_report_preserves_history_without_claiming_success(self):
        response = requests.Response()
        response.status_code = 400
        response.url = DEFAULT_URL
        response._content = b"denied"
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "list.txt").write_text("previous run", encoding="utf-8")
            with patch("main.requests.Session.get", return_value=response):
                with self.assertRaises(FetchError):
                    fetch_page(DEFAULT_URL, output)
            self.assertFalse(
                json.loads((output / "run.json").read_text(encoding="utf-8"))["success"]
            )
            self.assertEqual(
                (output / "list.txt").read_text(encoding="utf-8"), "previous run"
            )

    def test_other_urls_not_silently_treated_as_verified(self):
        with patch("main.requests.Session.get", side_effect=AssertionError("network")):
            with self.assertRaises(FetchError):
                fetch_page("https://sugh.szu.edu.cn/", "unused")


if __name__ == "__main__":
    unittest.main()
