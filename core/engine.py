"""统一的评测流程：整理源码 → 工具链编译 → 并行逐点仿真 → 阶段自带的判定函数。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import shutil
import tempfile
import threading
import time

from . import toolchain
from .sources import prepare_sources
from . import lint as lint_mod
from . import diagnose

NAMES = {"AC": "ACCEPTED", "WA": "WRONG ANSWER", "TLE": "TIME LIMIT EXCEEDED", "CE": "COMPILE ERROR", "RE": "RUNTIME ERROR"}


def run_suite(stage, problem, source, cases, tb_path, top, evaluate, *, backend=None, on_result=None,
              save=True, record_root=None, timeout=20, defines=(), tb_factory=None, encoding="practice",
              listing_for=None):
    """cases: [{id,title,budget,code,plusargs,expected,(case)}]；evaluate(case, output, rc, timed_out)->dict。

    tb_factory(units, work) 可返回 (tb_path, top) 以按源码选择 TB（例如 P4 探针 TB）。
    listing_for(case) 返回 {pc: 汇编文本}，用于报错定位。
    """
    backend = toolchain.resolve_backend(backend)
    started = time.time()
    record = None
    if save:
        root = Path(record_root or toolchain.ROOT / "runs")
        root.mkdir(parents=True, exist_ok=True)
        record = root / (time.strftime("%Y%m%d_%H%M%S") + "_" + stage + "_" + problem + "_" + str(time.time_ns() % 1000000))
        record.mkdir()
    work_root = toolchain.ascii_work_root()
    work_root.mkdir(parents=True, exist_ok=True)
    reports = {}
    lint_report = None
    compile_info = dict(backend=backend, backend_name=toolchain.BACKENDS[backend])
    with tempfile.TemporaryDirectory(prefix="job_", dir=str(work_root)) as temp:
        work = Path(temp)
        sources = work / "src"
        sources.mkdir()
        build = None
        status, diagnostics = "CE", ""
        try:
            units, ignored = prepare_sources(stage, source, sources)
            compile_info["ignored"] = ignored
            lint_report = lint_mod.lint_files(units, sources, stage)
            tb, tb_top = tb_path, top
            if tb_factory:
                tb, tb_top = tb_factory(units, work) or (tb_path, top)
            build = toolchain.compile_design(backend, work, sources, units, tb, tb_top, defines)
            diagnostics = build.diagnostics
            if build.check is not None:
                lint_report = lint_mod.merge_fuse(lint_report, build.check, sources)
            elif backend == "isim":
                lint_report = lint_mod.merge_fuse(lint_report, build.diagnostics, sources)
            lint_report = lint_mod.merge_icarus(lint_report, build.warnings, sources)
        except (ValueError, RuntimeError, OSError) as error:
            diagnostics = str(error)
            if isinstance(error, (RuntimeError, OSError)):
                status = "RE"
        compile_ok = bool(build and build.ok)
        compile_info["ok"] = compile_ok
        compile_info["diagnostics"] = diagnostics[-8000:]
        compile_info["errors"] = lint_mod.compile_errors(diagnostics, sources) if not compile_ok else []
        if save:
            (record / "compile.log").write_text(diagnostics, encoding="utf-8")

        def finish(case, result, output=""):
            result = {**result, "id": case["id"], "title": case.get("title", case["id"]), "budget": case.get("budget")}
            if result["status"] not in ("AC", "CE") and listing_for:
                try:
                    diagnose.enrich(stage, result, case, output, listing_for(case))
                except Exception as error:  # 提示增强失败不能影响判题
                    result.setdefault("hints", []).append(f"（报错增强失败：{error}）")
            reports[case["id"]] = result
            if save and output:
                (record / (case["id"] + ".log")).write_text(output, encoding="utf-8")
            if on_result:
                on_result(result)

        if not compile_ok:
            message = "编译器或环境异常，请先检查工具链" if status == "RE" else "编译或接口检查失败"
            for case in cases:
                finish(case, dict(status=status, message=message, detail=diagnostics[-6000:]))
        else:
            workers = max(1, min(toolchain.worker_count(backend), len(cases)))
            local = threading.local()
            counter = iter(range(10 ** 6))
            counter_lock = threading.Lock()

            def slot():
                if not hasattr(local, "slot"):
                    with counter_lock:
                        local.slot = next(counter)
                return local.slot

            def one(case):
                output, rc, timed_out = build.run(case["code"], case.get("plusargs", []), timeout, slot())
                try:
                    result = evaluate(case, output, rc, timed_out)
                except Exception as error:
                    result = dict(status="RE", message="判定异常：" + str(error))
                return case, result, output

            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(one, case) for case in cases]
                for future in as_completed(futures):
                    case, result, output = future.result()
                    finish(case, result, output)
    ordered = [reports[c["id"]] for c in cases if c["id"] in reports]
    summary = dict(problem=problem, stage=stage, encoding=encoding, backend=backend, results=ordered,
                   passed=sum(r["status"] == "AC" for r in ordered), total=len(ordered),
                   seconds=round(time.time() - started, 3), record=str(record) if record else None,
                   compile=compile_info, lint=lint_report)
    if save:
        (record / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def print_result(item):
    print(f"测试点 {item['id']}   {item['status']} / {NAMES.get(item['status'], '')}", flush=True)
    print(item.get("message", ""), flush=True)
    if "expected" in item:
        print("Expected: " + str(item["expected"]) + "\nActual:   " + str(item["actual"]), flush=True)
    for hint in item.get("hints", []):
        print("提示：" + hint, flush=True)
