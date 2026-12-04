"""同步本目录两版源码至各自 skill，并导出不含依赖/缓存/运行结果的 ZIP。

从项目根目录运行 python 国家药监局/sync_skills.py。
修改技能说明及 agents 元数据时直接编辑 skill；维护源码仅编辑版本目录。
"""

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    for version, name in (
        ("纯算版", "nmpa-rs-python"),
        ("补环境版", "nmpa-rs-node-env"),
    ):
        source = ROOT / version
        skill = source / "skills" / name
        common = [
            "main.py",
            "requirements.txt",
            "test_main.py",
            "THIRD_PARTY_NOTICES.md",
        ]
        paths = (
            common
            + ["test_rs_python.py"]
            + [
                str(p.relative_to(source))
                for p in sorted((source / "rs_python").glob("*.py"))
            ]
            if version == "纯算版"
            else common
            + ["rs_cookie.cjs", "package.json", "package-lock.json", ".npmrc"]
        )
        for relative in paths:
            destination = skill / "scripts" / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, destination)
            if (source / relative).read_bytes() != destination.read_bytes():
                raise AssertionError(f"同步失败：{relative}")
        reference = (
            (ROOT / "ADAPTATION.md")
            .read_text(encoding="utf-8")
            .replace(
                "脚本、挑战页和字段参考保留在 `output/diagnostics`，供分析使用。程序运行时始终重新下载本轮挑战和脚本，不依赖这些历史文件。",
                "原项目的诊断样本供开发分析使用，独立 skill 不包含历史挑战或 Cookie。程序运行时始终重新下载本轮挑战和脚本，不依赖历史文件。",
            )
        )
        (skill / "references" / "investigation.md").write_text(
            reference, encoding="utf-8"
        )
        dist = source / "dist"
        dist.mkdir(exist_ok=True)
        archive = dist / f"{name}.zip"
        excluded = {"__pycache__", "node_modules", ".npm-cache", "output", ".venv"}
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(skill.rglob("*")):
                relative = path.relative_to(skill)
                if path.is_file() and not (set(relative.parts) & excluded):
                    bundle.write(path, Path(name) / relative)
        print(f"源码同步并打包完成：{archive}")


if __name__ == "__main__":
    main()
