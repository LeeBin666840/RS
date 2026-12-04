"""海关企业查询的纯 Python 客户端。

两层协议分别处理：RS Cookie 用 rs_python；业务响应用 business_crypto。
验证码只负责下载原始图片和保持 JSESSIONID，不内置识别、OCR 或浏览器。
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

from business_crypto import CipherProfile, decrypt_response, extract_profile
from main import DEFAULT_URL, USER_AGENT, calculate_cookies, is_challenge, parse_page

ORIGIN = "https://credit.customs.gov.cn"
MENU_URL = ORIGIN + "/ccppserver/menuManger"
CAPTCHA_URL = ORIGIN + "/ccppserver/verifyCode/creator"
QUERY_URL = ORIGIN + "/ccppserver/ccpp/queryList"
HOST = "credit.customs.gov.cn"


class QueryError(RuntimeError):
    """请求、会话或业务协议不符合预期，不能报告查询成功。"""


class AccessRestrictedError(QueryError):
    """网站明确返回访问限制，保留响应并结束本次操作。"""


@dataclass(frozen=True)
class CaptchaChallenge:
    image: bytes = field(repr=False)
    media_type: str
    declared_type: str
    path: Path
    fetched_at: str

    def metadata(self):
        return {
            "path": str(self.path.resolve()),
            "media_type": self.media_type,
            "declared_type": self.declared_type,
            "bytes": len(self.image),
            "sha256": hashlib.sha256(self.image).hexdigest(),
            "fetched_at": self.fetched_at,
        }


def validate_keyword(keyword):
    """复现当前页面对查询词的基本限制，保留原有中英文括号和企业名称。"""
    keyword = keyword.strip()
    if keyword == "企业名称或统一社会信用代码" or not re.fullmatch(
        r"[\u4e00-\u9fa5_a-zA-Z0-9 （）()]+", keyword
    ):
        raise ValueError("查询词只能包含汉字、字母、数字、下划线、空格和括号")
    if any(len(word) < 2 for word in keyword.split()):
        raise ValueError("每个空格分隔的查询词至少需要两个字符")
    depth = 0
    for char in keyword.replace("（", "(").replace("）", ")"):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("查询词括号不匹配")
    if depth:
        raise ValueError("查询词括号不匹配")
    return keyword


def result_stage(result):
    if result["ok"]:
        return "success" if result.get("data") else "no_matches"
    if str(result.get("errorCode", "")) in ("501", "502") or any(
        "验证码" in str(error) for error in result.get("errors", [])
    ):
        return "captcha_required"
    return "business_error"


class CustomsClient:
    def __init__(self, output_dir=None, timeout=30, session=None):
        if timeout <= 0:
            raise ValueError("timeout 必须大于零")
        self.output_dir = (
            Path(output_dir)
            if output_dir
            else Path(__file__).resolve().parent / "output/query"
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.session = session if session is not None else requests.Session()
        self.session.headers.update(
            {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
        )
        self.profile = None
        self.challenge = None
        self.captcha_metadata = None
        self.trace = []
        self.ready = False

    def close(self):
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _request(self, method, url, **kwargs):
        if urlsplit(url).scheme != "https" or urlsplit(url).hostname != HOST:
            raise QueryError("只允许当前海关站点的 HTTPS 请求")
        headers = {"Referer": DEFAULT_URL, **kwargs.pop("headers", {})}
        for attempt in (0, 1):
            response = self.session.request(
                method, url, headers=headers, timeout=self.timeout, **kwargs
            )
            response.encoding = "utf-8"
            challenged = is_challenge(response)
            self.trace.append(
                {
                    "method": method,
                    "url": url,
                    "attempt": attempt + 1,
                    "status": response.status_code,
                    "rs_challenge": challenged,
                }
            )
            if not challenged:
                if response.status_code != 200:
                    (self.output_dir / "failure.response").write_bytes(response.content)
                if "访问受到安全防护限制" in response.text:
                    (self.output_dir / "failure.response").write_bytes(response.content)
                    raise AccessRestrictedError(
                        f"HTTP {response.status_code}：海关返回访问限制页，本次停止，不自动重试"
                    )
                response.raise_for_status()
                if response.status_code != 200:
                    raise QueryError(
                        f"接口未返回预期的 HTTP 200：{response.status_code}"
                    )
                return response
            if attempt:
                (self.output_dir / "failure.html").write_text(
                    response.text, encoding="utf-8"
                )
                raise QueryError("本次请求计算 Cookie 后仍被瑞数拒绝")
            # 仍在原 Session 内求解，保留验证码对应的 JSESSIONID。不重新取图。
            solver = calculate_cookies(
                self.session, response, self.timeout, page_url=DEFAULT_URL
            )
            self.trace[-1]["solver"] = solver
        raise AssertionError("unreachable")

    def open_homepage(self):
        response = self._request(
            "GET",
            DEFAULT_URL,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            },
        )
        page = parse_page(response.text, response.url)
        self.ready = True
        return page

    def load_profile(self):
        response = self._request("GET", MENU_URL)
        self.profile = extract_profile(response.text)
        return self.profile

    def fetch_captcha(self):
        response = self._request(
            "GET", CAPTCHA_URL, headers={"Accept": "image/*,*/*;q=0.8"}
        )
        image = response.content
        # 实测声明 image/jpeg，文件却以 GIF89a 开头。按实际文件魔数保存，
        # 将原始字节交给外部识别项目，避免擅自转成一张 JPEG 丢失 GIF 信息。
        if image.startswith((b"GIF87a", b"GIF89a")):
            extension, media_type = ".gif", "image/gif"
        elif image.startswith(b"\x89PNG\r\n\x1a\n"):
            extension, media_type = ".png", "image/png"
        elif image.startswith(b"\xff\xd8\xff"):
            extension, media_type = ".jpg", "image/jpeg"
        else:
            raise QueryError("验证码响应不是已识别的图片格式")
        path = self.output_dir / ("captcha" + extension)
        path.write_bytes(image)
        self.challenge = CaptchaChallenge(
            image,
            media_type,
            response.headers.get("Content-Type", ""),
            path,
            datetime.now(timezone.utc).isoformat(),
        )
        self.captcha_metadata = self.challenge.metadata()
        return self.challenge

    def prepare(self):
        """建立会话，读取本次业务解密配置，只获取一张验证码，不执行识别。"""
        self.open_homepage()
        self.load_profile()
        return self.fetch_captcha()

    def query(self, keyword, captcha_code, *, rx=None):
        if not self.ready or self.profile is None:
            raise QueryError("请先 prepare，或恢复同一张验证码对应的会话")
        keyword = validate_keyword(keyword)
        if not isinstance(captcha_code, str):
            raise ValueError("验证码识别结果必须是字符串")
        payload = {"nameSaic": keyword, "checkCode": captcha_code.strip()}
        # 浏览器 JSON.stringify 会省略 undefined 的 rx。只有调用方明确提供时
        # 才发送它，不伪造滑块结果，不把未提供值写成字符串或 null。
        if rx is not None:
            payload["rx"] = rx
        response = self._request(
            "POST",
            QUERY_URL,
            data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            ),
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "X-Requested-With": "XMLHttpRequest",
                "Origin": ORIGIN,
            },
        )
        (self.output_dir / "response.encrypted.json").write_text(
            response.text, encoding="utf-8"
        )
        result = decrypt_response(response.text, self.profile)
        (self.output_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return result

    def query_with_solver(self, keyword, solver, *, rx=None):
        """接入用户自己的 AI 项目：solver 接收原始图片 bytes，返回验证码 str。

        同一进程内识别后直接提交，不重建 Session、不刷新验证码。识别功能由
        调用方提供，本项目不调用任何 AI 服务、Node 进程或外部 OCR 程序。
        """
        if self.challenge is not None:
            image = self.challenge.image
        elif self.captcha_metadata is not None:
            # 从磁盘恢复的会话仍要识别原题目。文件不在或摘要不符时明确失败，
            # 不能悄悄 prepare，后者会让 AI 结果与 JSESSIONID 对应题目错位。
            image = Path(self.captcha_metadata["path"]).read_bytes()
            if hashlib.sha256(image).hexdigest() != self.captcha_metadata["sha256"]:
                raise QueryError("保存的验证码文件已改变，请显式重新 prepare")
        else:
            image = self.prepare().image
        code = solver(image)
        return self.query(keyword, code, rx=rx)

    def save_state(self, path):
        """用于跨进程交给 AI 项目：保存验证码对应会话，不包含识别结果。"""
        if not self.ready or self.profile is None or self.captcha_metadata is None:
            raise QueryError("尚未准备好验证码会话")
        state = {
            "version": 1,
            "homepage": DEFAULT_URL,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "profile": self.profile.to_dict(),
            "captcha": self.captcha_metadata,
            "cookies": [
                {
                    "name": c.name,
                    "value": c.value,
                    "domain": c.domain,
                    "path": c.path,
                    "secure": c.secure,
                    "expires": c.expires,
                    "rest": c._rest,
                }
                for c in self.session.cookies
            ],
        }
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return path

    def restore_state(self, path):
        """恢复原 Cookie 属性；不访问首页、不下载新验证码，避免换掉原题目。"""
        state = json.loads(Path(path).read_text(encoding="utf-8"))
        if state.get("version") != 1 or state.get("homepage") != DEFAULT_URL:
            raise QueryError("会话文件不属于当前海关查询流程")
        profile = CipherProfile.from_dict(state["profile"])
        cookies = []
        for cookie in state["cookies"]:
            if cookie["domain"].lstrip(".") != HOST:
                raise QueryError("会话文件包含其他域名的 Cookie")
            cookies.append(requests.cookies.create_cookie(**cookie))
        self.session.cookies.clear()
        for cookie in cookies:
            self.session.cookies.set_cookie(cookie)
        self.profile = profile
        self.captcha_metadata = state["captcha"]
        self.ready = True
        return self
