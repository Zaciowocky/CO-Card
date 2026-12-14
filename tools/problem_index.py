"""题库管理：生成《题库总表》并检查编码冲突。

    python tools/problem_index.py           # 重新生成 docs/题库总表.md，并检查编码冲突
    python tools/problem_index.py --check   # 只检查，有冲突就以非零状态退出（加题后跑一下）

新增一道题只需要在 problem_pack/ 里放一个 <阶段>_<名字>.py（格式见 problem_pack/README.md）。
这个脚本会读取内置题库（p5/problems.py、p6/problems.py、p7/problems.json）和补充往年题（problem_pack），
列出每道题的编码、类型、来源，并检查同一阶段内有没有两条指令占用同一个操作码 / funct。
"""
from pathlib import Path
import importlib.util
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import asm, custom, userprob  # noqa: E402

KIND = {"alu": "计算", "alui": "立即数计算", "branch": "分支/跳转", "load": "访存（读）", "store": "访存（写）", "mdu": "乘除/HI-LO"}


def load_problems(stage):
    path = ROOT / stage.lower() / "problems.py"
    if not path.is_file():
        return []
    spec = importlib.util.spec_from_file_location(f"{stage}_problems", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.PROBLEMS


def slot_of(form, code):
    """内置题的编码占用：R 型占 funct，I/J 型占 op。"""
    return ("funct", code) if form == "R" else ("op", code)


def slot_of_pattern(pattern):
    bits = "".join(t for t in pattern.split() if re.fullmatch(r"[01xX]+", t))
    tokens = pattern.split()
    op = int(tokens[0], 2) if re.fullmatch(r"[01]{6}", tokens[0]) else None
    if op == 0:
        return ("funct", int(tokens[-1], 2))
    if op == 0x1c:
        return ("funct2", int(tokens[-1], 2))       # SPECIAL2：op=0x1c 再用 funct 区分
    return ("op", op)


def base_slots():
    out = {}
    for name, (form, op, fn, _) in asm.BASE.items():
        if form == "R":
            out[("funct", fn)] = name
        elif form == "B1":
            out[("op", 1)] = "bltz/bgez"
        else:
            out[("op", op)] = name
    return out


def collect():
    rows = []     # dict(stage, id, name, slot, kind, source, desc, pack)
    for stage in ("P5", "P6"):
        for p in load_problems(stage):
            form, code = p["encoding"]
            rows.append(dict(stage=stage, id=p["id"], name=p["name"], form=form, slot=slot_of(form, code), kind=KIND.get(p["kind"], p["kind"]),
                             source=p.get("source") or "模拟题", desc=p["description"], pack=False,
                             enc=f"{'funct' if form == 'R' else 'op'}=0x{code:02x}"))
    p7 = ROOT / "p7" / "problems.json"
    if p7.is_file():
        for name in json.loads(p7.read_text(encoding="utf-8")):
            rows.append(dict(stage="P7", id=name, name=name, form="", slot=None, kind="P7 综合", source="课程 P7 题库", desc="", pack=False, enc=""))
    for key, spec in userprob.load_all().items():
        if not spec.get("pack"):
            continue
        pattern = spec.get("encoding_bits")
        slot = slot_of_pattern(pattern) if pattern else None
        kind = ""
        text = userprob.file_of(spec).read_text(encoding="utf-8-sig")
        rows.append(dict(stage=spec["stage"], id=spec["id"], name=spec["format"].split()[0] if spec.get("format") else spec["name"],
                         form="", slot=slot, kind=kind, source=spec["source"], desc=spec["description"].replace("\n", " "), pack=True,
                         enc=(pattern or ""), title=spec["name"], broken=spec.get("broken"), cases=len(spec["cases"])))
    return rows


P7_ONLY = {"mfc0", "mtc0", "eret", "syscall"}


def conflicts(rows):
    """补充题的编码不能和基础指令、内置题、其他补充题占用同一个 op / funct。
    （内置题里的 Q 题和 M 题是两套互不混用的练习，本来就复用同一批编码，不算冲突。）"""
    bad = []
    base = {slot: name for slot, name in base_slots().items() if name not in P7_ONLY}
    for stage in ("P5", "P6"):
        built = {}
        for r in rows:
            if r["stage"] == stage and not r["pack"] and r["slot"]:
                built.setdefault(r["slot"], []).append(f"{r['name']}（{r['id']}）")
        seen = {}
        for r in rows:
            if r["stage"] != stage or not r["pack"] or not r["slot"]:
                continue
            slot = r["slot"]
            if slot in base:
                bad.append(f"{stage} {r['name']}：{slot[0]}=0x{slot[1]:02x} 与基础指令 {base[slot]} 冲突")
            if slot in built:
                bad.append(f"{stage} {r['name']}：{slot[0]}=0x{slot[1]:02x} 与内置题 {'、'.join(built[slot])} 冲突")
            if slot in seen:
                bad.append(f"{stage} {r['name']}：{slot[0]}=0x{slot[1]:02x} 与补充题 {seen[slot]} 冲突")
            seen[slot] = r["name"]
        ids = [r["id"] for r in rows if r["stage"] == stage]
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            bad.append(f"{stage}：题号 {dup} 重复（problem_pack 里的 ID 和内置题撞了）")
    return bad


def render(rows):
    out = ["# CO Card 题库总表", "",
           "> 由 `tools/problem_index.py` 自动生成，请不要手改；加题后重新运行它。", "",
           "编码一栏：内置题的 `op` / `funct` 是练习编码；补充题给出完整的 32 位编码图样。", ""]
    for stage in ("P5", "P6", "P7"):
        sub = [r for r in rows if r["stage"] == stage]
        if not sub:
            continue
        built = [r for r in sub if not r["pack"]]
        pack = [r for r in sub if r["pack"]]
        out += [f"## {stage}", "", f"内置 {len(built)} 题，补充往年题 {len(pack)} 题。", ""]
        if pack:
            out += ["### 往年题（补充，problem_pack）", "", "| 题 | 指令 | 编码 | 测试点 | 来源 |", "|---|---|---|---|---|"]
            for r in pack:
                out.append(f"| {r['id']} | `{r['name']}` | `{r['enc']}` | {r.get('cases', '')} | {r['source']} |")
            out.append("")
        if stage != "P7":
            out += ["### 内置题库", "", "| 题号 | 指令 | 类型 | 编码 | 来源 |", "|---|---|---|---|---|"]
            for r in built:
                out.append(f"| {r['id']} | `{r['name']}` | {r['kind']} | {r['enc']} | {r['source']} |")
            out.append("")
        else:
            out += ["### 内置题库", ""] + [f"- {r['name']}" for r in built] + [""]
    out += ["## 说明", "",
            "- 补充往年题（problem_pack）是“声明式”的：每个文件包含题目描述、32 位编码和 Python 写的参考语义，测试点由评测机自动生成，"
            "文件里还可以用 `TESTS` 补手写的定向测试。写法见 `problem_pack/README.md`。",
            "- 同一阶段内编码不能冲突；`python tools/problem_index.py --check` 会检查补充题和基础指令、内置题之间有没有重复占用编码或题号。",
            "- 没收录的：`tfsw`（涉及 AdES 异常，P5/P6 参考模型没有异常）；`slt`（已经是基础指令）。"]
    return "\n".join(out) + "\n"


def main(argv):
    rows = collect()
    bad = conflicts(rows)
    broken = [r for r in rows if r.get("broken")]
    for r in broken:
        bad.append(f"{r['stage']} {r['id']}：声明有误：{r['broken']}")
    if "--check" not in argv:
        target = ROOT / "docs" / "题库总表.md"
        target.parent.mkdir(exist_ok=True)
        target.write_text(render(rows), encoding="utf-8")
        print(f"已写出 {target.relative_to(ROOT)}（{len(rows)} 题）")
    if bad:
        print("发现问题：")
        for line in bad:
            print("  -", line)
        return 1
    print("编码检查通过：同一阶段内没有冲突。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
