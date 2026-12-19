"""P1 Verilog 评测：按题目端口自动生成 testbench，用随包 Icarus 仿真，逐周期和 Python 参考模型比较。"""
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
import importlib.util as _ilu  # noqa: E402
_spec = _ilu.spec_from_file_location("cocard_p1_problems", ROOT / "problems.py")
P = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(P)
from core import toolchain  # noqa: E402
from core.sources import copy_sources, normalize_copy, read_text, strip_comments  # noqa: E402

SEED = 2026
TB_NAME = re.compile(r"(^tb_|_tb\.v$|tb\.v$|test|_debug)", re.I)


def hexw(v, w):
    return f"{v:0{(w + 3) // 4}x}"


def cases_of(pid, seed=SEED):
    prob = P.BY_ID[pid]
    rng = random.Random(f"P1-{pid}-{seed}")
    out = []
    for cid, title, vecs in prob["gen"](rng):
        if "comb" not in prob and prob.get("reset"):
            # 每个用例第一个周期先复位（复位期间输入全 0）
            first = {n: 0 for n, _ in prob["inputs"]}
            first["_rst"] = "level"
            vecs = [first] + list(vecs)
        out.append(dict(id=cid, title=title, vectors=vecs))
    return out


def expected_lines(prob, vectors):
    outs = prob["outputs"]
    lines = []
    if "comb" in prob:
        for v in vectors:
            o = prob["comb"](v)
            lines.append(" ".join(hexw(o[n], w) for n, w in outs))
        return lines
    state = prob["init"]()
    for v in vectors:
        if v.get("_rst") == "level":
            state = prob["init"]()
        else:
            if v.get("_rst") == "pulse":
                state = prob["init"]()
            state = prob["step"](state, v)
        o = prob["out"](state)
        lines.append(" ".join(hexw(o[n], w) for n, w in outs))
    return lines


def ports_text(prob):
    rows = []
    if prob.get("clock"):
        rows.append(f"{prob['clock']}  输入  1 位  时钟")
    if prob.get("reset"):
        name, kind = prob["reset"]
        rows.append(f"{name}  输入  1 位  {'异步' if kind == 'async' else '同步'}复位，高电平有效")
    for n, w in prob["inputs"]:
        rows.append(f"{n}  输入  {w} 位" if w == 1 else f"{n}[{w - 1}:0]  输入")
    for n, w in prob["outputs"]:
        rows.append(f"{n}  输出  {w} 位" if w == 1 else f"{n}[{w - 1}:0]  输出")
    return "\n".join(rows)


def manifest():
    data = {}
    for p in P.PROBLEMS:
        seq = "comb" not in p
        note = ("时序约定：每个周期先在时钟低电平给出输入，上升沿之后立即检查输出（输出反映读入本周期输入之后的状态，"
                "即 Moore 型写法）。" + ("异步复位题还会在低电平期间打复位脉冲，检查是不是真的异步。" if p.get("reset", ("", ""))[1] == "async" else "")) if seq else ""
        cases = cases_of(p["id"])
        data[p["id"]] = {
            "id": p["id"], "name": p["name"], "title": p["title"], "stage": "P1", "group": p["group"], "kind": "verilog",
            "format": f"module {p['module']}", "description": p["description"], "io": "端口：\n" + ports_text(p),
            "other": "\n".join(x for x in (p.get("other", ""), note) if x), "source": p["source"],
            "cases": [{"id": c["id"], "title": c["title"], "cycles": len(c["vectors"])} for c in cases],
        }
    return data


MODULE_RE = re.compile(r"\bmodule\s+(\w+)\s*(?:#\s*\((?:[^()]|\([^()]*\))*\)\s*)?\(((?:[^()]|\([^()]*\))*)\)\s*;", re.S)


def find_modules(units):
    found = {}
    for path in units:
        text = strip_comments(read_text(path))
        for m in MODULE_RE.finditer(text):
            names = set(re.findall(r"\b([A-Za-z_]\w*)\b", m.group(2)))
            found[m.group(1)] = (path, names)
    return found


def collect(source, dest):
    copy_sources(source, dest)
    units, ignored = [], []
    for path in sorted(dest.rglob("*.v")):
        normalize_copy(path)
        text = strip_comments(read_text(path))
        if TB_NAME.search(path.name) or (re.search(r"\bmodule\s+\w+\s*;", text) and not MODULE_RE.search(text)):
            ignored.append(path.name)
            continue
        units.append(path)
    for path in dest.rglob("*.vh"):
        normalize_copy(path)
    if not units:
        raise ValueError("没有找到 .v 源文件" + (f"（{len(ignored)} 个像 testbench 的文件已忽略）" if ignored else ""))
    return units, ignored


def all_ports(prob):
    names = [n for n, _ in prob["inputs"]] + [n for n, _ in prob["outputs"]]
    if prob.get("clock"):
        names.append(prob["clock"])
    if prob.get("reset"):
        names.append(prob["reset"][0])
    return names


def pick_module(prob, units):
    mods = find_modules(units)
    want = prob["module"]
    if want in mods:
        return want, None
    need = set(all_ports(prob))
    fits = [m for m, (_, names) in mods.items() if need <= names]
    if len(fits) == 1:
        return fits[0], f"没有找到 module {want}，按端口名匹配到 module {fits[0]}（课程平台要求模块名必须是 {want}）"
    if not mods:
        raise ValueError("源码里没有找到 module 定义")
    lower = {m.lower(): m for m in mods}
    if want.lower() in lower:
        raise ValueError(f"模块名大小写不对：题目要求 module {want}，你写的是 module {lower[want.lower()]}")
    raise ValueError(f"没有找到 module {want}，也没有哪个模块的端口包含 " + "、".join(sorted(need)) +
                     "（找到的模块：" + "、".join(mods) + "）")


def make_tb(prob, module, n_vectors):
    ins = list(prob["inputs"])
    outs = prob["outputs"]
    seq = "comb" not in prob
    rst = prob.get("reset")
    fields = []                     # 打包顺序（高位在前）：pulse, reset, 各输入
    if seq and rst:
        fields.append(("__pulse", 1))
        fields.append((rst[0], 1))
    fields += ins
    width = sum(w for _, w in fields)
    decl = []
    conns = []
    for n, w in fields:
        if n == "__pulse":
            decl.append("reg __pulse;")
            continue
        decl.append(f"reg {'[%d:0] ' % (w - 1) if w > 1 else ''}{n};")
        conns.append(f".{n}({n})")
    if seq:
        decl.append(f"reg {prob['clock']};")
        conns.append(f".{prob['clock']}({prob['clock']})")
    for n, w in outs:
        decl.append(f"wire {'[%d:0] ' % (w - 1) if w > 1 else ''}{n};")
        conns.append(f".{n}({n})")
    unpack = "{" + ", ".join(n for n, _ in fields) + "}"
    show = " ".join("%h" for _ in outs)
    args = ", ".join(n for n, _ in outs)
    lines = ["`timescale 1ns/1ps", "module cocard_p1_tb;"] + ["  " + d for d in decl]
    lines += [f"  reg [{width - 1}:0] vec [0:{max(n_vectors - 1, 0)}];", "  integer i;",
              f"  {module} dut({', '.join(conns)});", "  initial begin", '    $readmemh("code.txt", vec);']
    if seq:
        clk = prob["clock"]
        lines += [f"    {clk} = 0;", f"    for (i = 0; i < {n_vectors}; i = i + 1) begin",
                  f"      #1 {unpack} = vec[i];"]
        if rst:
            lines += [f"      if (__pulse) begin #1 {rst[0]} = 1; #1 {rst[0]} = 0; #2; end else #4;"]
        else:
            lines += ["      #4;"]
        lines += [f"      {clk} = 1;", "      #1;", f'      $display("{show}", {args});', f"      #4 {clk} = 0;", "    end"]
    else:
        lines += [f"    for (i = 0; i < {n_vectors}; i = i + 1) begin", f"      {unpack} = vec[i];", "      #1;",
                  f'      $display("{show}", {args});', "      #1;", "    end"]
    lines += ['    $display("COCARD_END");', "    $finish;", "  end", "endmodule", ""]
    return "\n".join(lines), fields


def vector_file(prob, fields, vectors):
    out = []
    for v in vectors:
        value = 0
        for n, w in fields:
            if n == "__pulse":
                bit = int(v.get("_rst") == "pulse")
            elif prob.get("reset") and n == prob["reset"][0]:
                bit = int(v.get("_rst") == "level")
            else:
                bit = v[n] & ((1 << w) - 1)
            value = value << w | bit
        out.append(f"{value:x}")
    return "\n".join(out) + "\n"


def describe_inputs(prob, v):
    parts = []
    for n, w in prob["inputs"]:
        val = v[n]
        if n == "in" and w == 8 and 32 <= val < 127:
            parts.append(f"in='{chr(val)}'")
        else:
            parts.append(f"{n}={hexw(val, w)}")
    if v.get("_rst") == "level":
        parts.append(prob["reset"][0] + "=1")
    if v.get("_rst") == "pulse":
        parts.append(prob["reset"][0] + " 脉冲")
    return " ".join(parts)


def evaluate(prob, case, output, rc, timed):
    want = expected_lines(prob, case["vectors"])
    got = [l.strip() for l in output.splitlines() if re.fullmatch(r"[0-9a-fA-FxXzZ ]+", l.strip() or "#")]
    names = [n for n, _ in prob["outputs"]]
    for k, w in enumerate(want):
        if k >= len(got):
            if timed:
                return dict(status="TLE", message="仿真超时")
            return dict(status="RE", message=f"仿真在第 {k + 1} 步提前结束", detail=output[-3000:])
        g = got[k].lower()
        if g != w:
            context = case["vectors"][max(0, k - 5):k + 1]
            history = ""
            if len(prob["inputs"]) == 1 and prob["inputs"][0][0] == "in":
                seen = "".join(chr(v["in"]) if prob["inputs"][0][1] == 8 else str(v["in"]) for v in case["vectors"][:k + 1])
                history = f"　已读入：{seen[-40:]!r}"
            label = lambda s: "  ".join(f"{n}={x}" for n, x in zip(names, s.split()))
            unknown = "（出现 x/z：有输出没有被赋值或没有复位）" if re.search("[xz]", g) else ""
            return dict(status="WA", message=f"第 {k + 1} {'周期' if 'comb' not in prob else '组输入'}输出不一致{unknown}",
                        index=k + 1, expected=label(w), actual=label(g),
                        detail="本步输入：" + describe_inputs(prob, case["vectors"][k]) + history + "\n\n前几步输入：\n" +
                        "\n".join(describe_inputs(prob, v) for v in context))
    if timed:
        return dict(status="TLE", message="仿真超时")
    return dict(status="AC", message="Accepted.", **({} if "comb" in prob else {"cycles": len(want)}))


def judge(problem, source, on_result=None, backend=None, seed=SEED):
    pid = problem.upper()
    if pid not in P.BY_ID:
        raise ValueError("题号不存在")
    prob = P.BY_ID[pid]
    started = time.time()
    cases = cases_of(pid, seed)
    results = []
    root = toolchain.ascii_work_root()
    root.mkdir(parents=True, exist_ok=True)
    note = None
    with tempfile.TemporaryDirectory(prefix="p1_", dir=str(root)) as temp:
        work = Path(temp)
        src = work / "src"
        src.mkdir()

        def fail_all(status, message, detail=""):
            for c in cases:
                item = dict(id=c["id"], title=c["title"], status=status, message=message, detail=detail[-6000:])
                results.append(item)
                if on_result:
                    on_result(item)
        try:
            units, ignored = collect(source, src)
            module, note = pick_module(prob, units)
            if prob.get("forbid"):
                for path in units:
                    text = strip_comments(read_text(path))
                    text = re.sub(r"`timescale[^\n]*", "", text)
                    m = re.search(prob["forbid"], text)
                    if m:
                        line = text[:m.start()].count("\n") + 1
                        raise ValueError(f"{path.name} 第 {line} 行用了 {m.group(0)!r}：这道题不允许直接用 < 或 >（也不要用 <=）")
            longest = max(len(c["vectors"]) for c in cases)
            tb_text, fields = make_tb(prob, module, longest)
            tb = work / "cocard_p1_tb.v"
            tb.write_text(tb_text, encoding="utf-8")
            build = toolchain.compile_design("icarus", work, src, units, tb, "cocard_p1_tb")
        except ValueError as error:
            fail_all("CE", str(error))
            build = None
        except RuntimeError as error:
            fail_all("RE", str(error))
            build = None
        if build is not None and not build.ok:
            diag = [l for l in build.diagnostics.splitlines() if "system.vpi" not in l and "dynamic linking" not in l]
            build.diagnostics = "\n".join(diag)
            first = next((l for l in diag if "error" in l.lower()), "编译失败")
            if "cocard_p1_tb" in first and "nest" in first or "inside a module" in first:
                first = "有 module 没有 endmodule 结尾（评测用的 testbench 被当成了它的一部分）"
            fail_all("CE", "编译失败：" + first.replace(str(src) + "/", "").replace(str(src) + "\\", "")[:300],
                     build.diagnostics)
        elif build is not None:
            local = threading.local()
            counter = iter(range(10 ** 6))
            lock = threading.Lock()

            def one(c):
                if not hasattr(local, "slot"):
                    with lock:
                        local.slot = next(counter)
                # 向量文件补齐到统一长度（TB 按最长的用例生成）
                vecs = c["vectors"] + [c["vectors"][-1]] * (longest - len(c["vectors"]))
                path = work / f"vec_{c['id']}.txt"
                path.write_text(vector_file(prob, fields, vecs), encoding="utf-8")
                out, rc, timed = build.run(path, [], 30, local.slot)
                r = evaluate(prob, c, out, rc, timed)
                if note and r["status"] == "AC":
                    r["message"] = "Accepted.（" + note + "）"
                return dict(r, id=c["id"], title=c["title"], **({} if "comb" in prob else {"budget": len(c["vectors"])}))

            with ThreadPoolExecutor(max_workers=max(1, min(toolchain.worker_count("icarus"), len(cases)))) as pool:
                for item in pool.map(one, cases):
                    results.append(item)
                    if on_result:
                        on_result(item)
    passed = sum(r["status"] == "AC" for r in results)
    return dict(problem=pid, encoding="practice", backend="icarus", results=results, passed=passed,
                total=len(results), seconds=round(time.time() - started, 3), record="", note=note)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="P1 Verilog 评测")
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
    for c in cases_of(pid):
        if c["id"] == cid:
            if kind == "expected":
                names = [n for n, _ in prob["outputs"]]
                return "\n".join(f"{k + 1:>4}  " + "  ".join(f"{n}={x}" for n, x in zip(names, line.split()))
                                 for k, line in enumerate(expected_lines(prob, c["vectors"]))) + "\n"
            return "\n".join(f"{k + 1:>4}  " + describe_inputs(prob, v) for k, v in enumerate(c["vectors"])) + "\n"
    raise KeyError(cid)
