"""ISE 14.7 在 Windows 10/11 上的一键修复与自检。

ISE 14.7 停在 Windows 7 时代。64 位版本在新系统上一打开文件对话框（新建工程、打开文件、License 管理器）
就闪退，原因是 libPortability.dll 里的 Shell 调用。Xilinx 自己随包带了一个不调 Shell 的版本
libPortabilityNOSH.dll，用它替换 64 位目录下的 libPortability.dll 即可。这里用的就是 ISE 自带的那个文件，
不另外附带任何 Xilinx 的二进制。

另外检查 ISim 常见的环境问题，并能真的编译、运行一个小 testbench 来确认 ISim 可用。
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from . import toolchain

BACKUP_SUFFIX = ".cocard-orig"
# 只替换 64 位目录：32 位目录下的原版没有这个问题（课程助教给的补丁包里 32 位的文件也是原版）
TARGET_DIRS = ["ISE/lib/nt64", "common/lib/nt64", "EDK/lib/nt64", "EDK/lib/nt64/sdk", "PlanAhead/lib/nt64",
               "LabTools/LabTools/lib/nt64"]


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_base(configured: str | None = None):
    ise = toolchain.detect_ise(configured)
    return Path(ise["path"]) if ise["ok"] else None, ise


def nosh_source(base: Path):
    for rel in TARGET_DIRS:
        p = base / rel / "libPortabilityNOSH.dll"
        if p.is_file():
            return p
    return None


def is_ascii(s: str) -> bool:
    return all(ord(c) < 128 for c in s)


def _writable(directory: str) -> tuple[bool, str]:
    try:
        Path(directory).mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=directory, prefix="cocard_")
        os.close(fd)
        os.unlink(name)
        return True, ""
    except OSError as error:
        return False, str(error)


def environment(base: Path | None) -> list[dict]:
    """ISim 相关的环境检查。level: ok / warn / bad。"""
    items = []
    temp = os.environ.get("TEMP") or tempfile.gettempdir()
    ok, err = _writable(temp)
    if not ok:
        items.append(dict(level="bad", title="临时目录无法写入",
                          detail=f"TEMP = {temp}：{err}。ISim 编译仿真要往这里写文件。CO Card 自检时会改用纯英文的临时目录；"
                                 "自己用 ISE 时，可以在“系统属性 → 环境变量”里把用户变量 TEMP、TMP 改成 D:\\Temp 这样的目录。"))
    elif not is_ascii(temp) or " " in temp:
        items.append(dict(level="warn", title="临时目录路径含中文或空格",
                          detail=f"TEMP = {temp}。ISim 遇到这种路径可能编译失败或打不开波形。建议把用户变量 TEMP、TMP 改成 D:\\Temp。"))
    else:
        items.append(dict(level="ok", title="临时目录", detail=temp))
    home = os.environ.get("USERPROFILE") or str(Path.home())
    if not is_ascii(home):
        items.append(dict(level="warn", title="Windows 用户名含中文",
                          detail=f"用户目录 {home}。ISE 的部分工具（ISim、License 管理器）会把配置写到这里，中文路径容易出问题。"
                                 "上面的 TEMP 改到纯英文目录后一般就能用。"))
    else:
        items.append(dict(level="ok", title="用户目录", detail=home))
    if base is not None:
        if not is_ascii(str(base)) or " " in str(base):
            items.append(dict(level="bad", title="ISE 安装路径含中文或空格",
                              detail=f"{base}。ISE 在这种路径下经常无法编译，只能重装到 C:\\Xilinx 这样的纯英文路径。"))
        else:
            items.append(dict(level="ok", title="ISE 安装路径", detail=str(base)))
    items.append(dict(level="info", title="工程路径",
                      detail="ISE 工程放在纯英文、没有空格的路径下，例如 D:\\co\\p5\\cpu。桌面、中文文件夹名、OneDrive 同步目录都容易让 ISim 报错。"))
    return items


def status(configured: str | None = None) -> dict:
    base, ise = find_base(configured)
    data = dict(ok=bool(base), message=ise["message"], path=str(base) if base else "", windows=toolchain.IS_WINDOWS,
                files=[], environment=environment(base), patched=False, nosh=None)
    if not base:
        return data
    src = nosh_source(base)
    data["nosh"] = str(src) if src else None
    good = md5(src) if src else None
    for rel in TARGET_DIRS:
        target = base / rel / "libPortability.dll"
        if not target.is_file():
            continue
        try:
            digest = md5(target)
        except OSError as error:
            data["files"].append(dict(path=rel, state="error", detail=str(error)))
            continue
        backup = target.with_name(target.name + BACKUP_SUFFIX)
        state = "patched" if good and digest == good else "original"
        data["files"].append(dict(path=rel, state=state, backup=backup.is_file()))
    data["patched"] = bool(data["files"]) and all(f["state"] == "patched" for f in data["files"])
    return data


def _plan(base: Path):
    src = nosh_source(base)
    if not src:
        raise ValueError("ISE 安装目录里找不到 libPortabilityNOSH.dll，可能安装不完整。")
    good = md5(src)
    plan = []
    for rel in TARGET_DIRS:
        target = base / rel / "libPortability.dll"
        if target.is_file() and md5(target) != good:
            plan.append(target)
    return src, plan


def _admin_script(lines: list[str]) -> Path:
    folder = toolchain.ascii_work_root()
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / f"ise_fix_{int(time.time())}.cmd"
    body = ["@echo off", "chcp 65001 >nul"] + lines + ["echo.", "echo 完成，可以关闭这个窗口，回到 CO Card 点“重新检测”。", "pause"]
    script.write_text("\r\n".join(body) + "\r\n", encoding="utf-8")
    return script


def apply(configured: str | None = None) -> dict:
    base, ise = find_base(configured)
    if not base:
        raise ValueError(ise["message"])
    src, plan = _plan(base)
    if not plan:
        return dict(done=[], need_admin=False, message="已经修复过了，不需要再改。")
    done, denied = [], []
    for target in plan:
        backup = target.with_name(target.name + BACKUP_SUFFIX)
        try:
            if not backup.exists():
                shutil.copy2(target, backup)
            shutil.copy2(src, target)
            done.append(str(target.relative_to(base)))
        except PermissionError:
            denied.append(target)
        except OSError as error:
            if getattr(error, "winerror", None) == 32:
                raise ValueError(f"{target.name} 正被占用：请先关闭 ISE、ISim 和 License 管理器再修复。")
            raise
    result = dict(done=done, need_admin=bool(denied))
    if denied:
        lines = []
        for target in denied:
            backup = target.with_name(target.name + BACKUP_SUFFIX)
            lines.append(f'if not exist "{backup}" copy /y "{target}" "{backup}" >nul')
            lines.append(f'copy /y "{src}" "{target}" && echo 已替换 {target}')
        result["script"] = str(_admin_script(lines))
        result["message"] = f"有 {len(denied)} 个文件需要管理员权限才能替换。"
    else:
        result["message"] = f"已替换 {len(done)} 个文件，原文件备份为 libPortability.dll{BACKUP_SUFFIX}。"
    return result


def restore(configured: str | None = None) -> dict:
    base, ise = find_base(configured)
    if not base:
        raise ValueError(ise["message"])
    done, denied = [], []
    for rel in TARGET_DIRS:
        target = base / rel / "libPortability.dll"
        backup = target.with_name(target.name + BACKUP_SUFFIX)
        if not backup.is_file():
            continue
        try:
            shutil.copy2(backup, target)
            backup.unlink()
            done.append(rel)
        except PermissionError:
            denied.append((target, backup))
    result = dict(done=done, need_admin=bool(denied))
    if denied:
        lines = [f'copy /y "{b}" "{t}" && del "{b}" && echo 已还原 {t}' for t, b in denied]
        result["script"] = str(_admin_script(lines))
        result["message"] = f"有 {len(denied)} 个文件需要管理员权限才能还原。"
    else:
        result["message"] = f"已还原 {len(done)} 个文件。" if done else "没有找到备份，不需要还原。"
    return result


def elevate(script: str) -> dict:
    """弹出 UAC，用管理员权限运行生成的修复脚本。"""
    if not toolchain.IS_WINDOWS:
        raise ValueError("只能在 Windows 上提权")
    path = Path(script).resolve()
    root = toolchain.ascii_work_root().resolve()
    if path.parent != root or not path.name.startswith("ise_fix_") or path.suffix != ".cmd" or not path.is_file():
        raise ValueError("脚本路径不对")
    subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                      f"Start-Process -FilePath '{path}' -Verb RunAs"],
                     creationflags=toolchain.NO_WINDOW)
    return dict(message="已请求管理员权限：在弹出的窗口里点“是”，等黑色窗口显示“完成”后点“重新检测”。")


TEST_TB = """`timescale 1ns/1ps
module cocard_isim_test;
  reg [3:0] a;
  initial begin
    a = 4'd5;
    #1 $display("COCARD_ISIM_OK %d", a + 4'd1);
    $finish;
  end
endmodule
"""


def selftest(configured: str | None = None) -> dict:
    """用 fuse 编译一个小 testbench 并运行，确认 ISim 真能用。"""
    base, ise = find_base(configured)
    if not base:
        raise ValueError(ise["message"])
    root = toolchain.ascii_work_root()
    root.mkdir(parents=True, exist_ok=True)
    steps = []
    with tempfile.TemporaryDirectory(prefix="isim_", dir=str(root)) as temp:
        work = Path(temp)
        src = work / "src"
        src.mkdir()
        tb = work / "cocard_isim_test.v"
        tb.write_text(TEST_TB, encoding="utf-8")
        try:
            ok, log, ise_info = toolchain.ise_fuse(work, src, [], tb, "cocard_isim_test", (), exe="cocard_isim.exe")
        except (RuntimeError, OSError) as error:
            return dict(ok=False, steps=[dict(name="fuse 编译", ok=False, detail=str(error))],
                        advice="fuse 都启动不了：检查 ISE 是否完整安装，或在“工具链与设置”里重新填写 ISE_DS 目录。")
        tail = "\n".join(l for l in log.splitlines() if l.startswith(("ERROR", "WARNING:Simulator", "FATAL")))[-1500:]
        steps.append(dict(name="fuse 编译", ok=ok, detail=tail or ("编译通过" if ok else log[-1500:])))
        if not ok:
            return dict(ok=False, steps=steps,
                        advice="fuse 编译失败。最常见的原因是 ISE 安装路径或工程路径含中文/空格，或者杀毒软件拦截了 ISE 生成的程序。")
        (work / "run.tcl").write_text("run all\nquit -f\n", encoding="utf-8")
        exe = work / "cocard_isim.exe"

        def run(env_temp):
            env = toolchain.ise_env(ise_info)
            if env_temp:
                env["TEMP"] = env["TMP"] = env_temp
            try:
                proc = toolchain.run_process([exe, "-intstyle", "silent", "-tclbatch", work / "run.tcl"], work, 60, env)
                out = proc.stdout + proc.stderr
                return "COCARD_ISIM_OK" in out and " 6" in out.split("COCARD_ISIM_OK", 1)[1][:10], out
            except subprocess.TimeoutExpired:
                return False, "运行超时（60 秒）"
            except OSError as error:
                return False, str(error)

        system_temp = os.environ.get("TEMP", "")
        ok1, out1 = run(None)
        steps.append(dict(name="运行仿真（系统临时目录）", ok=ok1, detail=(out1.strip()[-800:] or "没有输出")))
        if ok1:
            return dict(ok=True, steps=steps, advice="ISim 可以正常编译和运行。")
        tmp = work / "tmp"
        tmp.mkdir(exist_ok=True)
        ok2, out2 = run(str(tmp))
        steps.append(dict(name="运行仿真（纯英文临时目录）", ok=ok2, detail=(out2.strip()[-800:] or "没有输出")))
        if ok2:
            return dict(ok=False, steps=steps, temp_issue=True,
                        advice=f"问题出在系统临时目录（{system_temp}）：换成纯英文目录后 ISim 就能运行。"
                               "打开“系统属性 → 高级 → 环境变量”，把用户变量 TEMP 和 TMP 都改成 D:\\Temp（先建好这个文件夹），"
                               "然后重新打开 ISE。")
        return dict(ok=False, steps=steps,
                    advice="编译通过但仿真程序跑不起来。常见原因：杀毒软件拦截了 ISE 生成的 *_isim_beh.exe（去安全中心的保护历史里放行），"
                           "或 ISE 安装不完整。")
