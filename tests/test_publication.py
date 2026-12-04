"""公开副本的日志、合成夹具及敏感文件防护测试；仅使用人工测试值。"""

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_publication import inspect_content


class PublicationTests(unittest.TestCase):
    def test_node_failure_does_not_echo_private_stderr(self):
        private = "TEST_ONLY_STDERR_" + "z" * 80
        for platform in (
            "兰大新闻",
            "国家药监局",
            "海关企业信用公示",
            "深圳大学总医院",
        ):
            with self.subTest(platform=platform):
                folder = ROOT / platform / "补环境版"
                spec = importlib.util.spec_from_file_location(
                    "privacy_error_main", folder / "main.py"
                )
                entry = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(entry)
                response = requests.Response()
                response.url = entry.DEFAULT_URL
                response.status_code = 412
                response.encoding = "utf-8"
                response._content = b'<script src="/test-only-script.js"></script>'
                script = requests.Response()
                script.status_code = 200
                script._content = b"// test only"
                with (
                    requests.Session() as session,
                    patch.object(entry.shutil, "which", return_value="node"),
                    patch.object(
                        entry.subprocess,
                        "run",
                        return_value=SimpleNamespace(returncode=1, stderr=private),
                    ),
                ):
                    session.get = Mock(return_value=script)
                    session.headers["User-Agent"] = entry.USER_AGENT
                    with self.assertRaises(entry.FetchError) as captured:
                        entry.calculate_cookies(session, response, 30)
                    self.assertNotIn(private, str(captured.exception))

    def test_cookie_values_never_reach_main_console(self):
        # 这些值是运行时人工生成的占位串，不是任何真实服务凭据。
        private_o = "TEST_ONLY_O_" + "o" * 96
        private_p = "TEST_ONLY_P_" + "p" * 96
        for platform in (
            "兰大新闻",
            "国家药监局",
            "海关企业信用公示",
            "深圳大学总医院",
        ):
            for version in ("纯算版", "补环境版"):
                with self.subTest(platform=platform, version=version):
                    folder = ROOT / platform / version
                    for name in list(sys.modules):
                        if name == "rs_python" or name.startswith("rs_python."):
                            del sys.modules[name]
                    sys.path.insert(0, str(folder))
                    spec = importlib.util.spec_from_file_location(
                        "privacy_main", folder / "main.py"
                    )
                    entry = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(entry)
                    sys.path.pop(0)
                    response = requests.Response()
                    response.url = entry.DEFAULT_URL
                    response.status_code = 412
                    response.encoding = "utf-8"
                    response._content = b'<script src="/test-only-script.js"></script>'
                    script = requests.Response()
                    script.status_code = 200
                    script._content = b"// test only"
                    host = requests.utils.urlparse(entry.DEFAULT_URL).hostname
                    with requests.Session() as session, contextlib.ExitStack() as stack:
                        session.headers["User-Agent"] = entry.USER_AGENT
                        session.cookies.set("TEST_O", private_o, domain=host, path="/")
                        session.get = Mock(return_value=script)
                        if version == "纯算版":
                            stack.enter_context(
                                patch.object(
                                    entry,
                                    "make_cookie",
                                    return_value=("TEST_P", private_p, {}),
                                )
                            )
                        else:
                            node = {
                                "cookies": [
                                    {
                                        "name": "TEST_P",
                                        "value": private_p,
                                        "domain": host,
                                        "path": "/",
                                        "secure": True,
                                        "httpOnly": False,
                                    }
                                ],
                                "diagnostics": [],
                            }
                            stack.enter_context(
                                patch.object(entry.shutil, "which", return_value="node")
                            )
                            stack.enter_context(
                                patch.object(
                                    entry.subprocess,
                                    "run",
                                    return_value=SimpleNamespace(
                                        returncode=0, stdout=json.dumps(node)
                                    ),
                                )
                            )
                        console = stack.enter_context(
                            contextlib.redirect_stdout(io.StringIO())
                        )
                        result = entry.calculate_cookies(session, response, 30)
                        text = console.getvalue()
                        self.assertNotIn(private_o, text)
                        self.assertNotIn(private_p, text)
                        self.assertIn("<redacted>", text)
                        self.assertEqual(session.cookies.get("TEST_P"), private_p)
                        self.assertEqual(
                            result["cookie_lengths"]["TEST_P"], len(private_p)
                        )
                        self.assertEqual(
                            result["cookie_digests"]["TEST_P"],
                            hashlib.sha256(private_p.encode()).hexdigest(),
                        )

    def test_scanner_rejects_private_state_and_downloaded_assets(self):
        for path in (
            "output/session.json",
            "captures/session.json",
            "x/fixtures/menu_profile.js",
            "dist/package.zip",
            "trace.har",
        ):
            with self.subTest(path=path):
                self.assertTrue(inspect_content(path, b"{}"))

    def test_scanner_detects_token_without_echoing_it(self):
        token = "gh" + "p_" + "x" * 40
        self.assertIn("github-token", inspect_content("example.py", token.encode()))
        cookie = "JSESSIONID=" + "y" * 80
        self.assertIn("cookie-literal", inspect_content("example.md", cookie.encode()))

    def test_every_json_fixture_is_declared_synthetic(self):
        for path in ROOT.glob("*/纯算版/fixtures/*.json"):
            sample = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("synthetic", sample["source"].lower())


if __name__ == "__main__":
    unittest.main()
