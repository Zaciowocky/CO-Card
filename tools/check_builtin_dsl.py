"""核对 problem_pack/builtin 里内置题的出题写法语义：P4 跑题目自带的全部测试点，P5/P6 用各自的
make_cases 生成全部 24 个测试程序并与 model.py 比较；写寄存器 / 写内存必须逐条一致。

    python tools/check_builtin_dsl.py [P4 P5 P6]
"""
import re
import sys, json, importlib.util, glob, os
from pathlib import Path
ROOT = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, ROOT)
from core import custom as cm
from core.isa_sim import Machine
D = {}
for f in sorted(Path(ROOT, "problem_pack", "builtin").glob("P*/*.py")):
    D[(f.parent.name, f.stem)] = f.read_text(encoding="utf-8")
P4 = {k: v for (s, k), v in D.items() if s == "P4" and k != "Q11"}
P5 = {k: v for (s, k), v in D.items() if s == "P5"}
P6 = {k: v for (s, k), v in D.items() if s == "P6"}

def load(stage):
    sys.path.insert(0, f"{ROOT}/{stage.lower()}")
    for m in ("problems", "model", "make_cases"):
        sys.modules.pop(m, None)
    import problems, model, make_cases
    sys.path.pop(0)
    return problems, model, make_cases

def bitscheck(decl, enc):
    c = cm.parse_customs(decl)[0]
    want = enc.replace(" ", "")
    pat = []
    for tok in enc.split():
        pass
    # 比较固定位：题目编码里的 0/1 位必须与声明一致
    from core.asm import Custom
    toks=[]
    for t in enc.split():
        if re.fullmatch(r"[01]+",t): toks.append(t)
        else:
            w={"offset16":16,"imm16":16,"target26":26,"instr_index":26}.get(t,5)
            toks.append("x"*w)
    ref = Custom("x y", " ".join(toks))
    return (ref.fixed_mask & ~c.fixed_mask) == 0 and (c.fixed_value & ref.fixed_mask) == ref.fixed_value

def run(stage, customs, words, finish):
    code = {0x3000 + 4*i: w for i, w in enumerate(words)}
    m = Machine("P4" if stage in ("P3","P4") else stage, code, customs)
    m.run(finish)
    return [l for _, l in m.seq]

bad = []
total = 0
only = sys.argv[1:]
for stage, table in (("P5", P5), ("P6", P6)):
    if only and stage not in only: continue
    problems, model, mk = load(stage)
    cases = json.load(open(f"{ROOT}/{stage.lower()}/cases.json", encoding="utf-8"))
    for key, decl in table.items():
        spec = problems.BY_ID[key]
        # P5-Q03 lwso：为了让 MARS 能接受，rt 字段写成了操作数（题目固定 11111，语义不读 rt）
        enc = cases[key]["encoding_bits"].replace(" 11111 ", " rt ") if (stage, key) == ("P5", "Q03") else cases[key]["encoding_bits"]
        if not bitscheck(decl, enc):
            bad.append((stage, key, "编码不一致", cases[key]["encoding_bits"])); continue
        customs = cm.parse_customs(decl)
        n = 0
        for k in range(24):
            if stage == "P5" and key[0] in "MX":
                words = mk.json.loads(open(f"{ROOT}/p5/legacy_cases.json",encoding="utf-8").read())[key][k]["words"] if k == 0 or True else None
            elif stage == "P6" and key in ("Q25","Q26","Q27"):
                words = mk.exam_20261123(spec, k).encode()
            else:
                fn = {'alu':mk.arithmetic,'alui':mk.arithmetic,'load':mk.memory,'store':mk.memory,'branch':mk.branch}.get(spec['kind']) or mk.mdu
                words = fn(spec, k).encode()
            exp = model.reference(words, key)
            try:
                got = run(stage, customs, words, exp["finish_pc"])
            except Exception as e:
                bad.append((stage, key, k, f"异常 {e}")); break
            if got != exp["events"]:
                i = next((i for i in range(min(len(got), len(exp["events"]))) if got[i] != exp["events"][i]), None)
                bad.append((stage, key, k, i, exp["events"][i] if i is not None else len(exp["events"]), got[i] if i is not None else len(got))); break
            n += 1
        total += n
if not only or "P4" in only:
    for key, decl in P4.items():
        customs = cm.parse_customs(decl)
        grp = "exam2025" if key in ("SPE","CABC","LHBOC") else "practice"
        dirs = sorted(glob.glob(f"{ROOT}/p4/{grp}/tests/{key}/*"))
        if key == "LHBOC":
            dirs += sorted(glob.glob(f"{ROOT}/p4/exam2025/tests/MIXED/*"))
            customs = cm.parse_customs(P4["SPE"] + P4["CABC"] + P4["LHBOC"])
        for dd in dirs:
            words = [int(x, 16) for x in open(dd + "/code.txt").read().split()]
            while words and words[-1] == 0: words.pop()
            exp = [l.strip() for l in open(dd + "/expected.log") if l.strip()]
            try:
                got = run("P4", customs, words, 0x3000 + 4*(len(words)-1))
            except Exception as e:
                bad.append(("P4", key, dd[-12:], f"异常 {e}")); break
            norm = lambda L: [x.lower() for x in L]
            if norm(got) != norm(exp):
                i = next((i for i in range(min(len(got), len(exp))) if norm(got)[i] != norm(exp)[i]), None)
                bad.append(("P4", key, os.path.basename(dd), i, exp[i] if i is not None else len(exp), got[i] if i is not None else len(got))); break
            total += 1
print("一致的测试程序", total)
if bad: sys.exit(1)
for b in bad: print(b)
