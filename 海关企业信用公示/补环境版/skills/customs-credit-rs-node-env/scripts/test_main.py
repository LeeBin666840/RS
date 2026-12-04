"""正常业务首页、挑战误判与失败记录测试，不请求网站。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from main import DEFAULT_URL, FetchError, fetch_page, is_challenge, parse_page

HTML = """<title>中国海关企业进出口信用信息公示平台</title>
<script>window.$_ts={};</script>
<input id="ID_codeName"><button class="serch_ico1" onclick="return checkQueryInfo()">搜索</button>
<input id="checkCode"><img id="verifyCode"><a onclick="directory()">高级认证企业名录</a>
"""


class HomepageTests(unittest.TestCase):
    def test_valid_business_page_may_still_contain_rs_script(self):
        page = parse_page(HTML, DEFAULT_URL)
        self.assertIn("中国海关", page["title"])
        self.assertTrue(page["has_captcha_input"])
        self.assertTrue(page["has_captcha_image"])
        self.assertEqual(page["navigation"], ["高级认证企业名录"])
        self.assertNotIn("window.$_ts", page["text"])

    def test_title_without_business_controls_is_not_success(self):
        with self.assertRaises(FetchError):
            parse_page("<title>中国海关企业进出口信用信息公示平台</title>", DEFAULT_URL)

    def test_controls_on_wrong_page_are_not_success(self):
        with self.assertRaises(FetchError):
            parse_page(
                HTML.replace("中国海关企业进出口信用信息公示平台", "校验中"),
                DEFAULT_URL,
            )

    def test_status_and_signature_are_both_required_for_challenge(self):
        response = requests.Response()
        response.status_code = 200
        response._content = HTML.encode()
        response.encoding = "utf-8"
        self.assertFalse(is_challenge(response))
        response.status_code = 412
        self.assertTrue(is_challenge(response))
        response._content = b"ordinary precondition failure"
        self.assertFalse(is_challenge(response))

    def test_failure_records_current_run_and_preserves_history(self):
        response = requests.Response()
        response.status_code = 400
        response._content = b"denied"
        response.url = DEFAULT_URL
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            previous = folder / "page.html"
            previous.write_text("old page", encoding="utf-8")
            with patch("main.requests.Session.get", return_value=response):
                with self.assertRaises(FetchError):
                    fetch_page(DEFAULT_URL, folder)
            self.assertFalse(
                json.loads((folder / "run.json").read_text(encoding="utf-8"))["success"]
            )
            self.assertEqual(previous.read_text(encoding="utf-8"), "old page")

    def test_unverified_url_stops_before_network(self):
        with patch("main.requests.Session.get", side_effect=AssertionError("network")):
            with self.assertRaises(FetchError):
                fetch_page("https://credit.customs.gov.cn/another", Path("unused"))


if __name__ == "__main__":
    unittest.main()
