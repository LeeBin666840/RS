"""查询会话协议离线测试；不识别验证码，不连接海关或 AI 服务。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from business_crypto import CipherProfile
from main import DEFAULT_URL
from query_client import (
    CAPTCHA_URL,
    HOST,
    QUERY_URL,
    AccessRestrictedError,
    CustomsClient,
    QueryError,
    result_stage,
    validate_keyword,
)

SAMPLE = json.loads(
    (Path(__file__).resolve().parent / "fixtures/query_response.json").read_text(
        encoding="utf-8"
    )
)


def response(status, body, url=QUERY_URL, media="application/json"):
    result = requests.Response()
    result.status_code = status
    result._content = body.encode() if isinstance(body, str) else body
    result.encoding = "utf-8"
    result.url = url
    result.headers["Content-Type"] = media
    return result


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.session = requests.Session()
        self.session.request = Mock()
        self.client = CustomsClient(self.tmp.name, session=self.session)
        self.addCleanup(self.client.close)
        self.client.profile = CipherProfile.from_dict(SAMPLE["profile"])
        self.client.ready = True
        self.session.cookies.set(
            "JSESSIONID", "same-image-session", domain=HOST, path="/ccppserver"
        )

    def image(self):
        image = b"GIF89a" + bytes(20)
        self.session.request.return_value = response(
            200, image, CAPTCHA_URL, "image/jpeg;charset=UTF-8"
        )
        return self.client.fetch_captcha()

    def test_gif_magic_takes_precedence_over_jpeg_header(self):
        challenge = self.image()
        self.assertEqual(challenge.media_type, "image/gif")
        self.assertEqual(challenge.path.suffix, ".gif")
        self.assertEqual(challenge.path.read_bytes(), challenge.image)

    def test_non_image_captcha_response_rejected(self):
        self.session.request.return_value = response(
            200, b"<html>error</html>", CAPTCHA_URL
        )
        with self.assertRaises(QueryError):
            self.client.fetch_captcha()

    def test_query_payload_and_decode_business_error(self):
        self.session.request.return_value = response(200, SAMPLE["ciphertext"])
        result = self.client.query(" 中国海关 ", " ab12 ")
        args, kwargs = self.session.request.call_args
        self.assertEqual(args, ("POST", QUERY_URL))
        self.assertEqual(
            json.loads(kwargs["data"]), {"nameSaic": "中国海关", "checkCode": "ab12"}
        )
        self.assertEqual(kwargs["headers"]["Referer"], DEFAULT_URL)
        self.assertEqual(result_stage(result), "captcha_required")
        self.assertFalse(result["ok"])

    def test_api_challenge_preserves_session_and_homepage_context(self):
        challenge = response(412, "<script>$_ts={}</script>")
        self.session.request.side_effect = [
            challenge,
            response(200, SAMPLE["ciphertext"]),
        ]
        with patch("query_client.calculate_cookies", return_value={}) as calculate:
            result = self.client.query("中国海关", "a123")
        calculate.assert_called_once_with(
            self.session, challenge, 30, page_url=DEFAULT_URL
        )
        self.assertEqual(self.session.cookies.get("JSESSIONID"), "same-image-session")
        self.assertEqual(self.session.request.call_count, 2)
        first, second = self.session.request.call_args_list
        self.assertEqual(first, second)
        self.assertEqual(result, SAMPLE["expected"])

    def test_repeated_challenge_stops_after_one_retry(self):
        self.session.request.return_value = response(412, "<script>$_ts={}</script>")
        with patch("query_client.calculate_cookies", return_value={}):
            with self.assertRaises(QueryError):
                self.client.query("中国海关", "a123")
        self.assertEqual(self.session.request.call_count, 2)

    def test_explicit_access_restriction_is_not_retried_or_decrypted(self):
        self.session.request.return_value = response(
            400, "<title>访问受到安全防护限制</title>"
        )
        with patch("query_client.calculate_cookies") as calculate:
            with self.assertRaises(AccessRestrictedError):
                self.client.query("中国海关", "a123")
        calculate.assert_not_called()
        self.assertEqual(self.session.request.call_count, 1)
        self.assertIn(
            "访问受到",
            (Path(self.tmp.name) / "failure.response").read_text(encoding="utf-8"),
        )

    def test_restore_and_ai_callback_use_original_image_without_refetch(self):
        image = self.image()
        state = self.client.save_state(Path(self.tmp.name) / "session.json")
        with CustomsClient(Path(self.tmp.name) / "restored") as restored:
            restored.session.request = Mock(
                return_value=response(200, SAMPLE["ciphertext"])
            )
            restored.restore_state(state)
            restored.session.request.assert_not_called()
            solver = Mock(return_value="a123")
            result = restored.query_with_solver("中国海关", solver)
            solver.assert_called_once_with(image.image)
            self.assertEqual(
                restored.session.cookies.get("JSESSIONID"), "same-image-session"
            )
            self.assertEqual(
                restored.session.request.call_args.args, ("POST", QUERY_URL)
            )
            self.assertEqual(restored.session.request.call_count, 1)
            self.assertEqual(result, SAMPLE["expected"])

    def test_overwritten_image_is_not_sent_to_ai_with_old_state(self):
        image = self.image()
        self.client.challenge = None
        image.path.write_bytes(b"another-image")
        solver = Mock()
        with self.assertRaises(QueryError):
            self.client.query_with_solver("中国海关", solver)
        solver.assert_not_called()

    def test_foreign_cookie_in_state_rejected(self):
        self.image()
        path = self.client.save_state(Path(self.tmp.name) / "session.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["cookies"][0]["domain"] = "other.example"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(QueryError):
            self.client.restore_state(path)

    def test_keywords_and_optional_rx(self):
        self.assertEqual(validate_keyword("中国海关（测试）"), "中国海关（测试）")
        for keyword in ("", "中", "中国 a", "中国（海关", "中国<script>"):
            with self.subTest(keyword=keyword), self.assertRaises(ValueError):
                validate_keyword(keyword)
        self.session.request.return_value = response(200, SAMPLE["ciphertext"])
        self.client.query("中国海关", "a123", rx="provided-by-caller")
        self.assertEqual(
            json.loads(self.session.request.call_args.kwargs["data"])["rx"],
            "provided-by-caller",
        )

    def test_success_and_no_matches_stages(self):
        self.assertEqual(
            result_stage({"ok": True, "data": [{"name": "企业"}]}), "success"
        )
        self.assertEqual(result_stage({"ok": True, "data": []}), "no_matches")


if __name__ == "__main__":
    unittest.main()
