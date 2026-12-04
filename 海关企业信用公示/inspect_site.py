"""兼容旧入口：启动海关自己的补环境版，不再依赖药监局目录。"""

import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(
        str(Path(__file__).resolve().parent / "补环境版/main.py"),
        run_name="__main__",
    )
