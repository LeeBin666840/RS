"""向 HTTP 层只暴露 Cookie 计算入口与配套 UA，内部模块按计算阶段拆分。"""

from .solver import make_cookie, UA

__all__ = ["make_cookie", "UA"]
