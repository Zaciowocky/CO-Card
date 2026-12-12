"""工具链层：随包 Icarus、ISE 编译检查 + Icarus。

统一接口：
    build = compile_design(backend, work, sources_dir, units, tb_path, top, defines)
    out = build.run(code_path, plusargs, timeout, slot=0)
每个测试点通过 slot 使用独立的运行目录，可以并行。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import string
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "judge_config.json"
IS_WINDOWS = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BACKENDS = {
    "icarus": "Icarus Verilog（随包，免安装）",
    "ise-icarus": "ISE 编译检查 + Icarus 仿真",
}
DEFAULT_CONFIG = {"backend": "icarus", "ise_path": "", "iverilog_path": "", "workers": 0}
_config_lock = threading.Lock()


# ---------------------------------------------------------------- 配置

def load_config() -> dict:
    data = dict(DEFAULT_CONFIG)
    try:
        data.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return data


def save_config(update: dict) -> dict:
    with _config_lock:
        data = load_config()
        for key in DEFAULT_CONFIG:
            if key in update:
                data[key] = update[key]
        if data["backend"] not in BACKENDS:
            data["backend"] = "icarus"
        CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return data


def worker_count(backend: str) -> int:
    configured = int(load_config().get("workers") or 0)
    if configured > 0:
        return configured
    cpus = os.cpu_count() or 2
    # ISim 每个进程启动较重，留一些余量。
    return max(1, min(8 if backend != "isim" else 4, cpus // 2 or 1))


# ---------------------------------------------------------------- 探测

def _ise_candidates(configured: str):
    if configured:
        yield Path(configured)
    env = os.environ.get("XILINX")
    if env:
        yield Path(env).parent  # XILINX 指向 ...\ISE_DS\ISE
    drives = [f"{d}:\\" for d in string.ascii_uppercase] if IS_WINDOWS else []
    patterns = ["Xilinx\\14.7\\ISE_DS", "Xilinx\\14.6\\ISE_DS", "Xilinx\\14.5\\ISE_DS", "Xilinx\\ISE_DS",
                "ISE\\14.7\\ISE_DS", "ISE\\download\\14.7\\ISE_DS", "Program Files\\Xilinx\\14.7\\ISE_DS"]
    for drive in drives:
        if not os.path.exists(drive):
            continue
        for pattern in patterns:
            yield Path(drive) / pattern


def normalize_ise_path(path: Path) -> Path | None:
    """接受 ISE_DS、ISE_DS\\ISE、...\\bin\\nt64 或 fuse.exe 路径，返回 ISE_DS 目录。"""
    path = Path(path)
    if path.is_file():
        path = path.parent
    probe = path
    for _ in range(5):
        if (probe / "ISE" / "bin").is_dir() and (probe / "common").is_dir():
            return probe
        if probe.name.upper() == "ISE" and (probe / "bin").is_dir():
            return probe.parent
        if probe.parent == probe:
            break
        probe = probe.parent
    return None


def detect_ise(configured: str | None = None) -> dict:
    if configured is None:
        configured = load_config().get("ise_path", "")
    for candidate in _ise_candidates(configured):
        try:
            base = normalize_ise_path(candidate)
        except OSError:
            base = None
        if not base:
            continue
        for arch in ("nt64", "nt"):
            fuse = base / "ISE" / "bin" / arch / ("fuse.exe" if IS_WINDOWS else "fuse")
            if fuse.exists():
                return dict(ok=True, path=str(base), fuse=str(fuse), arch=arch,
                            message=f"已找到 ISE：{base}")
    hint = "未找到 ISE。请在“设置”里填写 ISE_DS 目录，例如 C:\\Xilinx\\14.7\\ISE_DS"
    if not IS_WINDOWS:
        hint = "ISE 只能在 Windows 上使用"
    return dict(ok=False, path=configured or "", fuse="", arch="", message=hint)


def detect_node() -> str | None:
    """优先使用免安装包自带的 runtime/node/node.exe，其次系统里装的 Node.js。"""
    bundled = ROOT / "runtime" / "node" / ("node.exe" if IS_WINDOWS else "node")
    if bundled.is_file():
        return str(bundled)
    return shutil.which("node")


def detect_native_iverilog() -> dict:
    configured = load_config().get("iverilog_path", "")
    bundled = ROOT / "runtime" / "iverilog"
    exe_name = "iverilog.exe" if IS_WINDOWS else "iverilog"
    vvp_name = "vvp.exe" if IS_WINDOWS else "vvp"
    for base in [Path(configured)] if configured else []:
        base = base.parent if base.is_file() else base
        if base.name.lower() == "bin":
            base = base.parent
        if (base / "bin" / exe_name).exists():
            return dict(ok=True, iverilog=str(base / "bin" / exe_name), vvp=str(base / "bin" / vvp_name), lib=str(base / "lib" / "ivl"))
    if (bundled / "bin" / exe_name).exists():
        return dict(ok=True, iverilog=str(bundled / "bin" / exe_name), vvp=str(bundled / "bin" / vvp_name), lib=str(bundled / "lib" / "ivl"))
    exe = shutil.which("iverilog")
    if exe and shutil.which("vvp"):
        return dict(ok=True, iverilog=exe, vvp=shutil.which("vvp"), lib="")
    return dict(ok=False, message="没有找到本机 Icarus（iverilog + vvp）")


def status() -> dict:
    ise = detect_ise()
    native = detect_native_iverilog()
    node = detect_node()
    cfg = load_config()
    items = [
        dict(id="icarus", name=BACKENDS["icarus"], available=bool(node),
             detail=("使用免安装包自带的 Node.js 运行随包的 Icarus" if node and "runtime" in node else
                    "使用 Node.js 运行随包的 Icarus") if node else "需要安装 Node.js 20+（或使用免安装版压缩包）"),
        dict(id="ise-icarus", name=BACKENDS["ise-icarus"], available=ise["ok"] and bool(node), detail=ise["message"]),
    ]
    return dict(config=cfg, backends=items, ise=ise, platform=sys.platform)


def resolve_backend(requested: str | None) -> str:
    backend = requested or load_config().get("backend") or "icarus"
    if backend == "isim":          # 旧配置：ISim 仿真已移除，改用 ISE 编译检查 + Icarus
        backend = "ise-icarus"
    if backend in ("icarus-native", "native", "wasm"):   # 旧配置：统一使用随包 Icarus
        backend = "icarus"
    if backend not in BACKENDS:
        raise ValueError("未知的工具链：" + str(backend))
    return backend


# ---------------------------------------------------------------- 进程

def run_process(args, cwd, timeout, env=None):
    """带超时的子进程。超时后在 Windows 上杀掉整棵进程树（ISim 会派生子进程占住输出管道）。"""
    proc = subprocess.Popen([str(x) for x in args], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                            creationflags=NO_WINDOW)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out, err = "", ""
        raise subprocess.TimeoutExpired(proc.args, timeout, output=(out or "") + (err or ""))
    return subprocess.CompletedProcess(proc.args, proc.returncode, drop_noise(out), drop_noise(err))


def drop_noise(text):
    """去掉 Emscripten 的“Invalid UTF-8 leading byte”刷屏告警（源码已统一转成 UTF-8，残留的只是噪声）。"""
    if not text or "Invalid UTF-8" not in text:
        return text
    return "\n".join(l for l in text.split("\n") if "Invalid UTF-8 leading byte" not in l)


def kill_tree(proc):
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    try:
        proc.kill()
    except OSError:
        pass


def ise_env(ise: dict) -> dict:
    base = Path(ise["path"])
    arch = ise.get("arch") or "nt64"
    env = os.environ.copy()
    env["XILINX"] = str(base / "ISE")
    env["XILINX_DSP"] = str(base / "ISE")
    env["XILINX_EDK"] = str(base / "EDK")
    env["XILINX_PLANAHEAD"] = str(base / "PlanAhead")
    extra = [base / "ISE" / "bin" / arch, base / "ISE" / "lib" / arch,
             base / "common" / "bin" / arch, base / "common" / "lib" / arch]
    env["PATH"] = os.pathsep.join(map(str, extra)) + os.pathsep + env.get("PATH", "")
    temp = env.get("TEMP") or env.get("TMP")
    if not temp or not Path(temp).is_dir() or not str(temp).isascii():
        safe = Path(os.environ.get("SystemDrive", "C:") + "\\") / "co_judge_tmp" if IS_WINDOWS else Path("/tmp")
        safe.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = env["TMP"] = str(safe)
    return env


def ascii_work_root() -> Path:
    """ISE 对中文/空格路径不稳定：评测目录必须是纯 ASCII 路径。"""
    preferred = ROOT / "runs"
    if str(preferred).isascii() and " " not in str(preferred):
        return preferred
    if IS_WINDOWS:
        return Path(os.environ.get("SystemDrive", "C:") + "\\") / "co_judge_runs"
    return Path("/tmp/co_judge_runs")


# ---------------------------------------------------------------- 编译与运行

class Build:
    def __init__(self, backend, work, ok, diagnostics, warnings=None, check=None):
        self.backend = backend
        self.work = Path(work)
        self.ok = ok
        self.diagnostics = diagnostics
        self.warnings = warnings or []      # Icarus / ISE 的告警原文
        self.check = check                  # ISE 编译检查（ise-icarus 模式）
        self._slots = {}
        self._lock = threading.Lock()
        self.node = detect_node()
        self.native = None
        self.ise = None
        self.exe = None

    # 每个并行槽位一个独立目录；CPU 内部 $readmemh("code.txt") 依赖当前目录。
    def slot_dir(self, slot: int) -> Path:
        with self._lock:
            if slot in self._slots:
                return self._slots[slot]
            directory = self.work / f"slot{slot}"
            directory.mkdir(exist_ok=True)
            if self.backend == "isim":
                # ISim 可执行文件按“当前目录/isim/<exe>.sim”查找数据库。
                shutil.copy2(self.work / self.exe, directory / self.exe)
                if (self.work / "isim").is_dir() and not (directory / "isim").exists():
                    shutil.copytree(self.work / "isim", directory / "isim")
            self._slots[slot] = directory
            return directory

    def run(self, code_path, plusargs, timeout, slot=0):
        """返回 (output, returncode, timed_out)。"""
        directory = self.slot_dir(slot)
        shutil.copy2(code_path, directory / "code.txt")
        plusargs = [str(x) for x in plusargs]
        if self.backend in ("icarus", "ise-icarus"):
            args = [self.node, ROOT / "tools" / "wasm_runner.mjs", "run", self.work / "submission.vvp",
                    directory / "code.txt", *plusargs]
            env = None
        elif self.backend == "icarus-native":
            args = [self.native["vvp"]]
            if self.native.get("lib"):
                args += ["-M", "-", "-M", self.native["lib"]]
            args += [self.work / "submission.vvp", *plusargs]
            env = os.environ.copy()
            env["PATH"] = str(Path(self.native["vvp"]).parent) + os.pathsep + env.get("PATH", "")
        else:
            args = [directory / self.exe, "-intstyle", "silent", "-tclbatch", self.work / "run.tcl",
                    "-log", directory / "isim_run.log"]
            for item in plusargs:
                args += ["-testplusarg", item.lstrip("+")]
            env = ise_env(self.ise)
            tmp = directory / "tmp"
            tmp.mkdir(exist_ok=True)
            env["TEMP"] = env["TMP"] = str(tmp)
        try:
            proc = run_process(args, directory, timeout, env)
            output = proc.stdout + proc.stderr
            if self.backend == "isim":
                output = clean_isim_output(output)
            return output, proc.returncode, False
        except subprocess.TimeoutExpired as error:
            output = error.stdout or ""
            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            return output, -1, True


ISIM_NOISE = re.compile(r"^(ISim |This is a |Time resolution|Simulator is doing|Finished circuit|WARNING:Security|"
                        r"Your software|-{10,}|# |Stopped at time|\s*$|INFO: Simulator)")


def clean_isim_output(output: str) -> str:
    return "\n".join(line for line in output.splitlines() if not ISIM_NOISE.match(line))


def _icarus_wasm_compile(work, sources, units, tb_path, top, defines, warnings=True):
    node = detect_node()
    if not node:
        raise RuntimeError("未找到 Node.js；请安装 Node.js 20 或更新版本，或改用其他工具链")
    config = dict(work=str(work), files=[str(p) for p in sources.rglob("*") if p.is_file()],
                  units=list(map(str, units)), include=list(map(str, sorted({u.parent for u in units} | {sources}))),
                  defines=list(defines), output=str(work / "submission.vvp"), tb=str(tb_path), top=top,
                  warnings="ips" if warnings else "")
    config_file = work / "compile.json"
    config_file.write_text(json.dumps(config), encoding="utf-8")
    proc = run_process([node, ROOT / "tools" / "wasm_runner.mjs", "compile", config_file], work, 90)
    return proc.returncode, proc.stdout + proc.stderr


def _icarus_native_compile(work, sources, units, tb_path, top, defines):
    native = detect_native_iverilog()
    if not native["ok"]:
        raise RuntimeError(native["message"])
    args = [native["iverilog"]]
    if native.get("lib"):
        args += ["-B", native["lib"]]
    args += ["-g2005", "-Wall", "-Wno-timescale", "-s", top, "-o", "submission.vvp"]
    args += ["-D" + d for d in defines]
    for directory in sorted({u.parent for u in units} | {sources}):
        args += ["-I", directory]
    shutil.copy2(tb_path, work / Path(tb_path).name)
    args += [*units, work / Path(tb_path).name]
    env = os.environ.copy()
    env["PATH"] = str(Path(native["iverilog"]).parent) + os.pathsep + env.get("PATH", "")
    proc = run_process(args, work, 90, env)
    return proc.returncode, proc.stdout + proc.stderr, native


def ise_fuse(work, sources, units, tb_path, top, defines, exe="judge_sim.exe", compile_only=False):
    """用 fuse 编译。compile_only 时 TB 仍参与展开（检查端口连接），但不使用产物。"""
    ise = detect_ise()
    if not ise["ok"]:
        raise RuntimeError(ise["message"])
    work = Path(work)
    tb_copy = work / Path(tb_path).name
    shutil.copy2(tb_path, tb_copy)
    # ISE 用原始字节编译（GBK 中文注释和课上 ISE 看到的一致）；Icarus 用转换成 UTF-8 的副本
    from .sources import original_bytes
    sources = Path(sources)
    mirror = work / "ise_src"
    mapped = []
    for path in sorted(set(Path(u) for u in units) | set(sources.rglob("*.vh"))):
        try:
            target = mirror / path.relative_to(sources)
        except ValueError:
            target = mirror / path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(original_bytes(path))
        if path in set(Path(u) for u in units):
            mapped.append(target)
    units, sources = mapped, mirror
    prj = work / "judge.prj"
    lines = [f'verilog work "{Path(u).as_posix()}"' for u in units] + [f'verilog work "{tb_copy.as_posix()}"']
    prj.write_text("\n".join(lines) + "\n", encoding="utf-8")
    args = [ise["fuse"], "-intstyle", "ise", "-incremental", "-prj", prj, "-o", work / exe]
    for directory in sorted({Path(u).parent for u in units} | {Path(sources)}):
        args += ["-i", directory]
    for define in defines:
        args += ["-d", define]
    args += ["work." + top]
    env = ise_env(ise)
    tmp = work / "tmp"
    tmp.mkdir(exist_ok=True)
    env["TEMP"] = env["TMP"] = str(tmp)
    proc = run_process(args, work, 240, env)
    log = proc.stdout + proc.stderr
    fuse_log = work / "fuse.log"
    if fuse_log.exists():
        try:
            log = fuse_log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    failed = proc.returncode != 0 or bool(re.search(r"^ERROR:", log, re.M)) or not (work / exe).exists()
    return (not failed), log, ise


def compile_design(backend, work, sources, units, tb_path, top, defines=()):
    work = Path(work)
    backend = resolve_backend(backend)
    if backend == "icarus":
        rc, log = _icarus_wasm_compile(work, sources, units, tb_path, top, defines)
        build = Build(backend, work, rc == 0, log, warnings=_icarus_warnings(log))
        if rc and not log.strip():
            build.diagnostics = f"Icarus 编译进程异常退出（退出码 {rc}）"
        return build
    if backend == "icarus-native":
        rc, log, native = _icarus_native_compile(work, sources, units, tb_path, top, defines)
        build = Build(backend, work, rc == 0, log, warnings=_icarus_warnings(log))
        build.native = native
        return build
    if backend == "isim":
        ok, log, ise = ise_fuse(work, sources, units, tb_path, top, defines)
        build = Build(backend, work, ok, log, warnings=[l for l in log.splitlines() if l.startswith("WARNING:")])
        build.ise = ise
        build.exe = "judge_sim.exe"
        (work / "run.tcl").write_text("onerror {resume}\nrun all\nquit -f\n", encoding="utf-8")
        return build
    # ise-icarus：先 ISE 编译检查（不通过即 CE），再 Icarus 仿真。
    check_dir = work / "ise_check"
    check_dir.mkdir(exist_ok=True)
    ok, log, ise = ise_fuse(check_dir, sources, units, tb_path, top, defines)
    if not ok:
        return Build(backend, work, False, "【ISE 编译未通过】\n" + log, check=log)
    rc, ilog = _icarus_wasm_compile(work, sources, units, tb_path, top, defines)
    build = Build(backend, work, rc == 0, ilog, warnings=_icarus_warnings(ilog), check=log)
    return build


def _icarus_warnings(log):
    return [line for line in log.splitlines() if "warning" in line.lower() and "dynamic linking" not in line]
