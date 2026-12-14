"""失败程序自动缩短：把指令逐批替换成 nop（地址不变，分支偏移不坏），保留“仍然出同一个错”的替换。

经典 delta debugging（ddmin）：先按大块尝试，不行再细分，直到每条剩下的指令都不能再替换。
每次尝试：参考模型重算期望 → 用同一份编译好的 CPU 跑新的 code.txt → 判定是否还是同一个错误。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time

from . import toolchain, diagnose
from .sources import prepare_sources

MAX_TESTS = 900
MAX_SECONDS = 150
_model_lock = threading.Lock()
_models = {}


# ---------------------------------------------------------------- 题库参考模型（P5/P6/P7）

def _load_isolated(key, folder, filename):
    """各阶段目录里都有同名的 problems.py / model.py，分别隔离加载。"""
    with _model_lock:
        if key in _models:
            return _models[key]
        saved = {k: sys.modules.pop(k) for k in ("problems", "model", "isa", "reference") if k in sys.modules}
        sys.path.insert(0, str(folder))
        try:
            spec = importlib.util.spec_from_file_location(f"_shrink_{key}", folder / filename)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        finally:
            sys.path.remove(str(folder))
            for k in ("problems", "model", "isa", "reference"):
                sys.modules.pop(k, None)
            sys.modules.update(saved)
        _models[key] = module
        return module


def golden_builtin(stage, problem_id, case_spec=None, original=False):
    """返回 golden(words) -> 期望（P5/P6：日志行列表；P7：expected.json 字典）。"""
    root = toolchain.ROOT
    if stage == "P6":
        m = _load_isolated("p6", root / "p6", "model.py")
        return lambda words: m.reference(words, problem_id, original)["events"]
    if stage == "P5":
        m = _load_isolated("p5", root / "p5", "model.py")
        return lambda words: m.reference(words, problem_id, original)["events"]
    if stage == "P7":
        if case_spec.get("oracle_mode") == "timer_contract" or case_spec.get("mid_reset"):
            raise ValueError("这个 P7 测试点检查 Timer 约束或运行中复位，不支持自动缩短")
        m = _load_isolated("p7", root / "p7" / "tools", "reference.py")
        spec = dict(case_spec, problem=problem_id)
        return lambda words: m.reference(words, spec)
    raise ValueError(f"{stage} 题库的测试点没有可用的参考模型，不支持自动缩短（冒险矩阵、新指令出题、自定义测试可以）")


def irqs_of(case):
    """测试点里登记的外部中断注入点（P7 自定义测试 / 随机对拍）。"""
    spec = (case or {}).get("spec") or {}
    return [int(str(x["target_pc"]), 16) for x in spec.get("interrupts") or []]


def golden_isa(stage, customs_text, finish_pc, irqs=()):
    from .custom import parse_customs
    from .isa_sim import Machine
    customs = parse_customs(customs_text)

    def run(words):
        code = {0x3000 + 4 * i: w for i, w in enumerate(words)}
        m = Machine(stage, code, customs, irqs=irqs)
        m.run(finish_pc)
        if stage == "P7":
            return dict(mode="exact", grf=[dict(pc=f"{pc:08x}", reg=r, value=f"{v:08x}") for pc, r, v in m.grf],
                        dm=m.dm, int=m.ints, exceptions=m.exceptions)
        return [text for _, text in m.seq]
    return run


# ---------------------------------------------------------------- 缩短

def read_words(path):
    out = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").split():
        line = line.strip()
        if re.fullmatch(r"(0x)?[0-9a-fA-F]{1,8}", line):
            out.append(int(line, 16))
    return out


def signature(result, listing):
    """“同一个错误”：状态相同，且出错的那条指令助记符相同（没有指令信息时比较报错类型）。"""
    pcs = diagnose._pcs(str(result.get("expected", "")))
    mnem = ""
    if pcs and pcs[0] in listing:
        mnem = diagnose._regs(listing[pcs[0]])[0]
    kind = re.sub(r"\d+", "#", result.get("message", ""))
    return (result.get("status"), mnem or kind)


class Shrinker:
    def __init__(self, stage, source, case, golden, evaluate, listing, finish_pc, tb, top, progress=None,
                 tb_factory=None, workers=None):
        self.stage, self.source, self.case = stage, source, case
        self.golden, self.evaluate, self.listing = golden, evaluate, listing or {}
        self.finish_pc = finish_pc
        self.tb, self.top, self.tb_factory = tb, top, tb_factory
        self.progress = progress or (lambda **k: None)
        self.workers = workers or max(2, toolchain.worker_count("icarus"))
        self.tests = 0
        self.started = time.time()
        self.stop = False

    def protected(self, words):
        keep = set()
        if self.finish_pc is not None:
            base = (self.finish_pc - 0x3000) // 4
            keep |= {base, base + 1, base + 2}
        return keep

    def run_candidate(self, build, words, slot, tmpdir):
        """返回 (是否仍然出同一错误, 结果, 期望, 输出)。"""
        try:
            expected = self.golden(words)
        except Exception:
            return False, None, None, ""
        path = Path(tmpdir) / f"cand_{slot}_{self.tests}_{time.time_ns()}.txt"
        path.write_text("".join(f"{w:08x}\n" for w in words) + "00000000\n" * max(0, 4096 - len(words)), encoding="ascii")
        output, rc, timed_out = build.run(path, self.case.get("plusargs", []), 30, slot)
        try:
            path.unlink()
        except OSError:
            pass
        result = self.evaluate(expected, output, rc, timed_out)
        return signature(result, self.listing) == self.target, result, expected, output

    def run(self):
        root = toolchain.ascii_work_root()
        root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="shrink_", dir=str(root)))
        try:
            src = work / "src"
            src.mkdir()
            units, _ = prepare_sources(self.stage, self.source, src)
            tb, top = self.tb, self.top
            if self.tb_factory:
                tb, top = self.tb_factory(units, work) or (tb, top)
            build = toolchain.compile_design("icarus", work, src, units, tb, top)
            if not build.ok:
                raise ValueError("编译失败，无法缩短：\n" + build.diagnostics[-1200:])
            words = read_words(self.case["code"])
            while words and words[-1] == 0:
                words.pop()
            original = list(words)
            # 先确认原程序确实出错，并记下错误特征
            expected = self.golden(words)
            path = work / "orig.txt"
            path.write_text("".join(f"{w:08x}\n" for w in words), encoding="ascii")
            out, rc, to = build.run(path, self.case.get("plusargs", []), 60, 0)
            first = self.evaluate(expected, out, rc, to)
            if first.get("status") == "AC":
                raise ValueError("这个测试点用当前源码重新跑是 AC，可能代码已经改过了，不需要缩短")
            self.target = signature(first, self.listing)
            keep = self.protected(words)
            cand = [i for i, w in enumerate(words) if w and i not in keep]
            total = len(cand)
            self.progress(tests=0, remaining=total, original=total)
            n = 2
            lock = threading.Lock()
            local = threading.local()
            counter = iter(range(10 ** 6))

            def slot():
                if not hasattr(local, "slot"):
                    with lock:
                        local.slot = next(counter)
                return local.slot

            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                while len(cand) >= 1 and not self.stop:
                    if self.tests >= MAX_TESTS or time.time() - self.started > MAX_SECONDS:
                        break
                    size = max(1, len(cand) // n)
                    chunks = [cand[i:i + size] for i in range(0, len(cand), size)]
                    trials = []
                    for chunk in chunks:
                        removed = set(chunk)
                        trial = list(words)
                        for i in removed:
                            trial[i] = 0
                        trials.append((removed, trial))

                    def attempt(item):
                        removed, trial = item
                        ok, res, exp, out = self.run_candidate(build, trial, slot(), work)
                        return ok, removed, trial

                    found = None
                    for ok, removed, trial in pool.map(attempt, trials):
                        self.tests += 1
                        if ok and found is None:
                            found = (removed, trial)
                    if found:
                        removed, trial = found
                        words = trial
                        cand = [i for i in cand if i not in removed]
                        n = max(n - 1, 2)
                        self.progress(tests=self.tests, remaining=len(cand), original=total)
                        continue
                    if size == 1:
                        break
                    n = min(len(cand), n * 2)
                    self.progress(tests=self.tests, remaining=len(cand), original=total)
            # 最终结果（再跑一遍拿完整报错）
            expected = self.golden(words)
            path = work / "final.txt"
            path.write_text("".join(f"{w:08x}\n" for w in words), encoding="ascii")
            out, rc, to = build.run(path, self.case.get("plusargs", []), 60, 0)
            final = self.evaluate(expected, out, rc, to)
            kept = [i for i, w in enumerate(words) if w]
            return dict(words=words, original_words=original, kept=kept, original_count=total, remaining=len(cand),
                        tests=self.tests, seconds=round(time.time() - self.started, 1), result=final, first=first,
                        expected=expected, output=out, timed_out=(time.time() - self.started > MAX_SECONDS))
        finally:
            shutil.rmtree(work, ignore_errors=True)
