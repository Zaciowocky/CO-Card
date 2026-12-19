"""P0 Logisim 评测：用随包 Logisim 2.7.1 加载电路，按脚本驱动顶层引脚，逐步和 Python 参考模型比较。"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import importlib.util as _ilu  # noqa: E402
_spec = _ilu.spec_from_file_location("cocard_p0_problems", ROOT / "problems.py")
P = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(P)

LIB = ROOT.parent / "p3" / "lib" / "logisim-2.7.1.jar"
RUNNER = ROOT / "p0runner.jar"
SEED = 2026


def find_java():
    import importlib.util
    spec = importlib.util.spec_from_file_location("p3_judge_for_java", ROOT.parent / "p3" / "judge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        return module.find_java()
    except RuntimeError:
        raise RuntimeError("未找到 Java 8 或更高版本；P0 用 Logisim 运行电路，需要 Java。")


def hexw(v, w):
    return f"{v:0{(w + 3) // 4}x}"


def cases_of(pid, seed=SEED):
    prob = P.BY_ID[pid]
    rng = random.Random(f"P0-{pid}-{seed}")
    out = []
    for cid, title, vecs in prob["gen"](rng):
        if prob["mode"] in ("clockpin", "mealy") and prob.get("reset"):
            first = {n: 0 for n, _ in prob["inputs"]}
            first["_rst"] = "level"
            vecs = [first] + list(vecs)
        out.append(dict(id=cid, title=title, vectors=vecs))
    return out


def fmt(prob, o):
    return " ".join(hexw(o[n], w) for n, w in prob["outputs"])


def expected(prob, vectors):
    mode = prob["mode"]
    if mode == "comb":
        return [fmt(prob, prob["comb"](v)) for v in vectors]
    if mode == "settle":
        return [hexw(prob["value"](v["n"]), 32) for v in vectors]
    state = prob["init"]()
    lines = []
    for v in vectors:
        if mode == "mealy":
            if v.get("_rst") == "level":
                state = prob["init"]()
                lines.append(None)
                continue
            lines.append(fmt(prob, prob["mealy"](state, v)))
            state = prob["step"](state, v)
        else:
            if v.get("_rst") in ("level", "pulse"):
                state = prob["init"]()
            if v.get("_rst") != "level":
                state = prob["step"](state, v)
            lines.append(fmt(prob, prob["out"](state, v)))
    return lines


def script(prob, vectors, names):
    """names: 题目引脚名 → 电路里的实际标签。"""
    pin = lambda n: names[n]
    outs = "print " + " ".join(pin(n) for n, _ in prob["outputs"])
    lines = []
    mode = prob["mode"]
    for v in vectors:
        if mode == "settle":
            for n, _ in prob["inputs"]:
                lines.append(f"set {pin(n)} {v[n]:x}")
            for _ in range(prob["cycles"]):
                lines += [outs, "tick"]
            lines.append(outs)
            continue
        for n, _ in prob["inputs"]:
            lines.append(f"set {pin(n)} {v[n]:x}")
        if mode == "comb":
            lines.append(outs)
            continue
        rst = prob.get("reset")
        if mode == "mealy":
            if v.get("_rst") == "level":
                lines += [f"set {pin(rst[0])} 1", "tick", f"set {pin(rst[0])} 0"]
                continue
            lines += [outs, "tick"]
            continue
        clk = pin(prob["clock"])
        if rst:
            if v.get("_rst") == "pulse":
                lines += [f"set {pin(rst[0])} 1", f"set {pin(rst[0])} 0"]
            lines.append(f"set {pin(rst[0])} {1 if v.get('_rst') == 'level' else 0}")
        lines += [f"edge {clk}", outs, f"low {clk}"]
    return lines


def java_run(java, circuit, top, lines, timeout=120):
    env = {k: v for k, v in os.environ.items() if k not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS")}
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        name = f.name
    try:
        proc = subprocess.run([java, "-Djava.awt.headless=true", "-Xmx512m", "-cp", f"{LIB}{os.pathsep}{RUNNER}", "P0Runner",
                               str(circuit), top, name], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env)
        return proc.stdout, False
    except subprocess.TimeoutExpired as error:
        out = error.stdout.decode("utf-8", "replace") if isinstance(error.stdout, bytes) else (error.stdout or "")
        return out, True
    finally:
        os.unlink(name)


def required_pins(prob):
    pins = [(n, w, "in") for n, w in prob["inputs"]] + [(n, w, "out") for n, w in prob["outputs"]]
    if prob.get("clock"):
        pins.append((prob["clock"], 1, "in"))
    if prob.get("reset"):
        pins.append((prob["reset"][0], 1, "in"))
    return pins


def inspect(java, circuit, prob):
    out, _ = java_run(java, circuit, prob["top"], ["info"])
    lines = out.splitlines()
    err = next((l for l in lines if l.startswith("ERROR")), None)
    if err:
        raise ValueError(err[6:])
    head = next((l for l in lines if l.startswith("TOP ")), "")
    top = head.split()[1] if head else "?"
    found = {}
    for l in lines:
        if l.startswith("PIN "):
            _, d, name, w = l.split(" ", 3)
            found[name] = (d, int(w))
    has_clock = any(l.strip() == "CLOCK true" for l in lines)
    names, problems = {}, []
    lower = {k.lower(): k for k in found}
    for n, w, d in required_pins(prob):
        cands = [n] + prob.get("aliases", {}).get(n, [])
        actual = next((c for c in cands if c in found), None) or next((lower[c.lower()] for c in cands if c.lower() in lower), None)
        if actual is None:
            problems.append(f"缺少{'输入' if d == 'in' else '输出'}引脚 {n}")
            continue
        fd, fw = found[actual]
        if fd != d:
            problems.append(f"引脚 {actual} 方向不对（应为{'输入' if d == 'in' else '输出'}）")
        if fw != w:
            problems.append(f"引脚 {actual} 位宽是 {fw}，应为 {w}")
        names[n] = actual
    if prob["mode"] in ("mealy", "settle") and not has_clock:
        problems.append(f"电路 {top} 里没有内置 Clock（这道题要用内置时钟驱动）")
    if problems:
        raise ValueError(f"顶层电路 {top}：" + "；".join(problems) + "。电路里的引脚有：" +
                         ("、".join(f"{k}[{v[1]}]" for k, v in found.items()) or "（没有引脚）"))
    note = None
    if top.lower() != prob["top"].lower():
        note = f"没有找到名为 {prob['top']} 的电路，用的是主电路 {top}"
    return names, note


def evaluate(prob, case, out, timed):
    lines = out.splitlines()
    err = next((l for l in lines if l.startswith("ERROR")), None)
    got = [l[4:].strip() for l in lines if l.startswith("OUT")]
    want = expected(prob, case["vectors"])
    names = [n for n, _ in prob["outputs"]]
    label = lambda s: "  ".join(f"{n}={x}" for n, x in zip(names, s.split()))
    if prob["mode"] == "settle":
        target = want[0]
        vals = [g.split()[0] for g in got]
        if err and not vals:
            return dict(status="RE", message=err[6:])
        norm = lambda x: x if x == "x" else f"{int(x, 16):08x}"
        vals = [norm(x) for x in vals]
        bad = next((k for k, x in enumerate(vals) if x not in ("00000000", target)), None)
        if bad is not None:
            return dict(status="WA", message=f"第 {bad} 个周期输出了既不是 0 也不是答案的值", index=bad,
                        expected=f"out=0 或 {target}", actual=f"out={vals[bad]}", detail="各周期输出：" + " ".join(vals))
        if not vals or vals[-1] != target:
            return dict(status="WA", message=f"跑了 {prob['cycles']} 个周期后输出没有稳定为答案", expected=f"out={target}",
                        actual=f"out={vals[-1] if vals else '?'}", detail="各周期输出：" + " ".join(vals))
        first = vals.index(target) if target in vals else 0
        if any(x != target for x in vals[first:]) and target != "00000000":
            k = next(k for k in range(first, len(vals)) if vals[k] != target)
            return dict(status="WA", message="输出正确值之后没有保持", index=k, expected=f"out={target}",
                        actual=f"out={vals[k]}", detail="各周期输出：" + " ".join(vals))
        return dict(status="AC", message="Accepted.", cycles=first)
    k = 0
    for idx, w in enumerate(want):
        if w is None:
            continue
        if k >= len(got):
            if timed:
                return dict(status="TLE", message="Logisim 仿真超时")
            return dict(status="RE", message=(err[6:] if err else "仿真提前结束"))
        g = got[k]
        k += 1
        norm = " ".join(x if x == "x" else hexw(int(x, 16), wd) for x, (_, wd) in zip(g.split(), prob["outputs"]))
        if norm != w:
            v = case["vectors"][idx]
            show = " ".join(f"{n}={v[n]:x}" for n, _ in prob["inputs"])
            if v.get("_rst"):
                show += f"  {prob['reset'][0]} " + ("脉冲" if v["_rst"] == "pulse" else "=1")
            unknown = "（出现 x：有输出没接上，或者有寄存器没有初始化）" if "x" in norm else ""
            step = "组输入" if prob["mode"] == "comb" else "个周期"
            return dict(status="WA", message=f"第 {idx + 1} {step}输出不一致{unknown}", index=idx + 1,
                        expected=label(w), actual=label(norm), detail="本步输入：" + show)
    if err:
        return dict(status="RE", message=err[6:])
    return dict(status="AC", message="Accepted.", **({} if prob["mode"] == "comb" else {"cycles": len(want)}))


def resolve(source):
    source = Path(source).resolve()
    if source.is_dir():
        files = list(source.glob("*.circ"))
        if len(files) != 1:
            raise ValueError("P0 需要且只需要一个 .circ 文件")
        source = files[0]
    if source.suffix.lower() != ".circ" or not source.is_file():
        raise ValueError("P0 需要 .circ 文件")
    return source


def manifest():
    data = {}
    for p in P.PROBLEMS:
        pins = []
        for n, w, d in required_pins(p):
            role = "时钟" if n == p.get("clock") else ("复位（" + ("异步" if p["reset"][1] == "async" else "同步") + "）"
                                                     if p.get("reset") and n == p["reset"][0] else "")
            pins.append(f"{n}  {'输入' if d == 'in' else '输出'}  {w} 位  {role}".rstrip())
        clock = {"mealy": "\n内置 Clock：需要（用内置时钟驱动状态机）", "settle": "\n内置 Clock：需要"}.get(p["mode"], "")
        data[p["id"]] = {
            "id": p["id"], "name": p["name"], "title": p["title"], "stage": "P0", "group": p["group"], "kind": "logisim",
            "format": f"顶层电路 {p['top']}", "description": p["description"],
            "io": "顶层引脚（按标签识别，大小写不敏感）：\n" + "\n".join(pins) + clock, "other": p.get("other", ""),
            "source": p["source"],
            "cases": [{"id": c["id"], "title": c["title"], "cycles": len(c["vectors"])} for c in cases_of(p["id"])],
        }
    return data


def judge(problem, source, on_result=None, seed=SEED, workers=2):
    pid = problem.upper()
    if pid not in P.BY_ID:
        raise ValueError("题号不存在")
    prob = P.BY_ID[pid]
    started = time.time()
    cases = cases_of(pid, seed)
    results = []

    def emit(item):
        results.append(item)
        if on_result:
            on_result(item)
    try:
        source = resolve(source)
        java = find_java()
        names, note = inspect(java, source, prob)
    except ValueError as error:
        for c in cases:
            emit(dict(id=c["id"], title=c["title"], status="CE", message=str(error)))
        return dict(problem=pid, encoding="practice", backend="logisim", results=results, passed=0, total=len(results),
                    seconds=round(time.time() - started, 3), record="")

    def one(c):
        out, timed = java_run(java, source, prob["top"], script(prob, c["vectors"], names))
        r = evaluate(prob, c, out, timed)
        if note and r["status"] == "AC":
            r["message"] = f"Accepted.（{note}）"
        return dict(r, id=c["id"], title=c["title"], **({} if prob["mode"] in ("comb", "settle") else {"budget": len(c["vectors"])}))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for item in pool.map(one, cases):
            emit(item)
    passed = sum(r["status"] == "AC" for r in results)
    return dict(problem=pid, encoding="practice", backend="logisim", results=results, passed=passed, total=len(results),
                seconds=round(time.time() - started, 3), record="")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="P0 Logisim 评测")
    parser.add_argument("problem")
    parser.add_argument("source")
    args = parser.parse_args()
    r = judge(args.problem, args.source, on_result=lambda x: print(x["id"], x["status"], x.get("message", ""),
                                                                    x.get("expected", ""), "|", x.get("actual", "")))
    print(f"通过 {r['passed']} / {r['total']}，用时 {r['seconds']} 秒")


if __name__ == "__main__":
    main()


def case_text(pid, cid, kind):
    prob = P.BY_ID[pid]
    names = [n for n, _ in prob["outputs"]]
    for c in cases_of(pid):
        if c["id"] != cid:
            continue
        rows = []
        want = expected(prob, c["vectors"])
        for k, v in enumerate(c["vectors"]):
            if kind == "expected":
                w = want[k]
                rows.append(f"{k + 1:>4}  " + ("（清零周期，不检查）" if w is None else "  ".join(f"{n}={x}" for n, x in zip(names, w.split()))))
            else:
                s = "  ".join(f"{n}={v[n]:x}" for n, _ in prob["inputs"])
                if v.get("_rst"):
                    s += f"  {prob['reset'][0]} " + ("脉冲" if v["_rst"] == "pulse" else "=1")
                rows.append(f"{k + 1:>4}  {s}")
        return "\n".join(rows) + "\n"
    raise KeyError(cid)
