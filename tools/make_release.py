"""打包给同学用的发行版：不含运行记录、本机设置和可再生成的 P5/P6/P7 测试点。"""
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "CO-Card"
SKIP_DIRS = {"runs", "submissions", "__pycache__", "assets_old", ".git", "results", "_trash"}
SKIP_TOP = {"docs", "dist"}
SKIP_SUB = {("p5", "tests"), ("p6", "tests"), ("p7", "tests"), ("p4", "runs"), ("p5", "runs"), ("p7", "runs"),
            ("examples", "P6错误样例")}  # 错误样例是作者本人的 CPU，不放进公开发行包
SKIP_FILES = {"judge_config.json", "server.stdout.log", "server.stderr.log", "验证记录.json"}


def wanted(rel: Path):
    parts = rel.parts
    if any(p in SKIP_DIRS for p in parts) or rel.name in SKIP_FILES or rel.suffix == ".pyc":
        return False
    if parts[0] in SKIP_TOP:
        return False
    if len(parts) > 1 and (parts[0], parts[1]) in SKIP_SUB:
        return False
    return True


def main(out_dir=None, python_dir=None, node_exe=None):
    portable = bool(python_dir and node_exe)
    out = Path(out_dir or ROOT.parent) / (f"{NAME}-portable.zip" if portable else f"{NAME}.zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            if path.is_file() and wanted(rel):
                z.write(path, (Path(NAME) / rel).as_posix())
                count += 1
        if portable:
            pyroot = Path(python_dir)
            for path in sorted(pyroot.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    z.write(path, (Path(NAME) / "runtime" / "python" / path.relative_to(pyroot)).as_posix())
                    count += 1
            z.write(node_exe, (Path(NAME) / "runtime" / "node" / "node.exe").as_posix())
            z.writestr(f"{NAME}/runtime/node/README.txt",
                       "Node.js (win-x64) runtime, MIT License, https://github.com/nodejs/node/blob/main/LICENSE\n"
                       "Taken from the npm package node-win-x64; used to run the bundled Icarus Verilog WebAssembly build.\n")
            z.writestr(f"{NAME}/runtime/python/README.txt",
                       "CPython for Windows x64 from python-build-standalone (https://github.com/astral-sh/python-build-standalone),\n"
                       "Python Software Foundation License, see LICENSE.txt. tkinter/test/idlelib removed to save space.\n")
            count += 3
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
    print(f"{out}  {count} 个文件  {out.stat().st_size / 1e6:.1f} MB")
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="打包发行版；同时给 --python 和 --node 时打免安装版")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--python", help="Windows 版 Python 目录（含 python.exe）")
    ap.add_argument("--node", help="Windows 版 node.exe")
    a = ap.parse_args()
    main(a.out, a.python, a.node)
