"""同步兰大两版源码到各自 skill，保留现有说明并重新导出 ZIP。"""

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    for version, name in (("纯算版", "lzu-rs-python"), ("补环境版", "lzu-rs-node-env")):
        source = ROOT / version
        skill = source / "skills" / name
        paths = [
            Path(n)
            for n in (
                "main.py",
                "requirements.txt",
                "test_main.py",
                "THIRD_PARTY_NOTICES.md",
            )
        ]
        if version == "纯算版":
            paths.append(Path("test_rs_python.py"))
            paths.extend(
                p.relative_to(source)
                for p in sorted((source / "rs_python").glob("*.py"))
            )
        else:
            paths.extend(
                Path(n)
                for n in (
                    "rs_cookie.cjs",
                    "package.json",
                    "package-lock.json",
                    ".npmrc",
                )
            )
        for relative in paths:
            target = skill / "scripts" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, target)
            if (source / relative).read_bytes() != target.read_bytes():
                raise AssertionError(f"源码快照不一致：{relative}")
        archive = source / "dist" / f"{name}.zip"
        archive.parent.mkdir(exist_ok=True)
        excluded = {"__pycache__", "node_modules", ".npm-cache", "output", ".venv"}
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(skill.rglob("*")):
                relative = path.relative_to(skill)
                if (
                    path.is_file()
                    and not set(relative.parts) & excluded
                    and path.suffix != ".pyc"
                ):
                    bundle.write(path, Path(name) / relative)
        print(f"源码同步并打包完成：{archive}")


if __name__ == "__main__":
    main()
