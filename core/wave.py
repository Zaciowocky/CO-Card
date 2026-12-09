"""对单个测试点重新仿真并记录波形（只用 Icarus），供网页查看流水线时间线和任意信号。"""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
import shutil
import tempfile
import threading

from . import toolchain
from .sources import prepare_sources
from .vcd import Wave, guess_stage_signals, to_int
from .diagnose import load_listing

TB = {
    "P5": (toolchain.ROOT / "p5" / "p5_judge_tb.v", "p5_judge_tb"),
    "P6": (toolchain.ROOT / "p6" / "p6_judge_tb.v", "p6_judge_tb"),
    "P7": (toolchain.ROOT / "p7" / "protocol" / "port_capture_tb.v", "p7_capture"),
    "P4": (toolchain.ROOT / "p4" / "p4_judge_tb.v", "p4_judge_tb"),
}
_cache = OrderedDict()
_lock = threading.Lock()


def capture(key, stage, source, case, tb_factory=None):
    """返回 (Wave, listing)。key 用于缓存（同一提交同一测试点只仿真一次）。"""
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    if stage not in TB:
        raise ValueError("波形查看支持 P4–P7")
    root = toolchain.ascii_work_root()
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="wave_", dir=str(root)))
    try:
        src = work / "src"
        src.mkdir()
        units, _ = prepare_sources(stage, source, src)
        tb, top = TB[stage]
        if tb_factory:
            tb, top = tb_factory(units, work) or (tb, top)
        build = toolchain.compile_design("icarus", work, src, units, tb, top)
        if not build.ok:
            raise ValueError("重新编译失败，无法生成波形：\n" + build.diagnostics[-1500:])
        output, rc, timed_out = build.run(case["code"], list(case.get("plusargs", [])) + ["+vcd"], 120, 0)
        vcd = build.slot_dir(0) / "wave.vcd"
        if not vcd.is_file():
            raise ValueError("仿真没有产生波形文件。\n" + output[-800:])
        wave = Wave(vcd.read_text(encoding="utf-8", errors="replace"))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    listing = load_listing(case.get("listing"))
    with _lock:
        _cache[key] = (wave, listing)
        while len(_cache) > 6:
            _cache.popitem(last=False)
    return wave, listing


def window(wave, listing, start=None, count=40, signals=None, focus_pc=None, stage_map=None):
    total = len(wave.edges)
    focus = None
    if focus_pc is not None:
        focus = wave.find_pc(focus_pc)
    guessed0, _ = guess_stage_signals(wave)
    ran_off = None
    fpath = (stage_map or {}).get("F") or guessed0.get("F")
    fvar = next((v for v in wave.vars if v.path == fpath), None)
    if listing and fvar is not None:
        for i, t in enumerate(wave.edges):
            if wave.cycle_of[i] == 0:
                continue
            n = to_int(fvar.at(t))
            if n is not None and n not in listing:
                ran_off = i
                break
    if focus is None and ran_off is not None:
        focus = ran_off
    if start is None:
        start = max(0, (focus if focus is not None else max(0, total - count)) - 12)
    start = max(0, min(int(start), max(0, total - 1)))
    end = min(total, start + int(count))
    guessed, valid = guess_stage_signals(wave)
    stages = dict(guessed)
    stages.update({k: v for k, v in (stage_map or {}).items() if v})
    by_path = {v.path: v for v in wave.vars}
    pipe = {}
    for st, path in stages.items():
        v = by_path.get(path)
        if v is None:
            continue
        vals = []
        for i in range(start, end):
            raw = v.at(wave.edges[i])
            n = to_int(raw)
            vals.append(None if n is None else n)
        pipe[st] = vals
    valid_vals = {}
    for st, path in valid.items():
        v = by_path.get(path)
        if v is not None:
            valid_vals[st] = [v.at(wave.edges[i]) for i in range(start, end)]
    pcs = {p for vals in pipe.values() for p in vals if p is not None}
    asm = {f"{p:08x}": listing.get(p, "") for p in pcs if p in listing}
    default = [stages.get(s) for s in ("F", "D", "E", "M", "W")]
    default += [v.path for v in wave.dut if v.base in ("w_grf_we", "w_grf_addr", "w_grf_wdata", "m_data_byteen",
                                                        "m_data_addr", "m_data_wdata", "i_inst_rdata", "interrupt")]
    wanted = [s for s in (signals or default) if s]
    values = {}
    for path in wanted:
        v = by_path.get(path)
        if v is not None:
            values[path] = wave.sample(v, start, end)
    sigs = [dict(path=v.path, width=v.width) for v in sorted(wave.vars, key=lambda v: (len(v.scope), v.path))
            if len(v.scope) >= 2]
    return dict(start=start, end=end, total=total, focus=focus, ran_off=ran_off, cycles=wave.cycle_of[start:end],
                stages=stages, valid=valid, pipe=pipe, valid_values=valid_vals, asm=asm,
                signals=sigs, selected=wanted, values=values)
