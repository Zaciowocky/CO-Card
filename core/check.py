"""独立的 ISE 兼容检查（不跑测试点）：静态规则 + ISE fuse（若可用）+ Icarus 告警。"""
from __future__ import annotations

from pathlib import Path
import tempfile

from . import toolchain, lint
from .sources import prepare_sources

TB = {
    "P4": (toolchain.ROOT / "p4" / "p4_judge_tb.v", "p4_judge_tb"),
    "P5": (toolchain.ROOT / "p5" / "p5_judge_tb.v", "p5_judge_tb"),
    "P6": (toolchain.ROOT / "p6" / "p6_judge_tb.v", "p6_judge_tb"),
    "P7": (toolchain.ROOT / "p7" / "protocol" / "port_capture_tb.v", "p7_capture"),
}


def check(stage, source, use_ise=True, use_icarus=True):
    if stage not in TB:
        raise ValueError("ISE 兼容检查支持 P4–P7（P3 是 Logisim 电路）")
    tb, top = TB[stage]
    root = toolchain.ascii_work_root()
    root.mkdir(parents=True, exist_ok=True)
    tools = []
    with tempfile.TemporaryDirectory(prefix="check_", dir=str(root)) as temp:
        work = Path(temp)
        sources = work / "src"
        sources.mkdir()
        units, ignored = prepare_sources(stage, source, sources)
        report = lint.lint_files(units, sources, stage)
        errors = []
        ise = toolchain.detect_ise()
        if use_ise and ise["ok"]:
            d = work / "ise"
            d.mkdir()
            try:
                ok, log, _ = toolchain.ise_fuse(d, sources, units, tb, top, ())
                report = lint.merge_fuse(report, log, sources)
                tools.append(dict(tool="ISE fuse", ok=ok, message="ISE 编译通过" if ok else "ISE 编译失败"))
                if not ok:
                    errors += lint.compile_errors(log, sources)
            except Exception as error:
                tools.append(dict(tool="ISE fuse", ok=False, message=f"调用 ISE 失败：{error}"))
        elif use_ise:
            tools.append(dict(tool="ISE fuse", ok=None, message=ise["message"] + "（只做了静态规则检查）"))
        if use_icarus and toolchain.detect_node():
            d = work / "icarus"
            d.mkdir()
            try:
                build = toolchain.compile_design("icarus", d, sources, units, tb, top)
                report = lint.merge_icarus(report, build.warnings, sources)
                tools.append(dict(tool="Icarus", ok=build.ok, message="Icarus 编译通过" if build.ok else "Icarus 编译失败"))
                if not build.ok:
                    errors += lint.compile_errors(build.diagnostics, sources)
            except Exception as error:
                tools.append(dict(tool="Icarus", ok=False, message=str(error)))
        files = [u.relative_to(sources).as_posix() for u in units]
    report.update(tools=tools, compile_errors=errors[:20], files=files, ignored=ignored, stage=stage)
    return report
