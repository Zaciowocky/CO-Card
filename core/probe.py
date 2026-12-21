"""出题页的两项辅助检查。

mars_warnings：会让同学在课程 MARS 里踩坑的写法（与 MARS 自带指令重名、写法以立即数开头、
              测试程序依赖 $gp/$sp 初值）。
boundary_probe：拿一组典型的边界输入（溢出、符号位、$0、寄存器重合、未对齐地址……）单独跑一次
              新指令，把结果列出来，让出题人确认“这就是我想要的”，顺便把题面该写清的地方逼出来。
"""
import re

from . import custom as custom_mod
from .isa_sim import Machine

# 课程 MARS（Mars-with-BUAA-CO-extension）自带的基本指令和伪指令
MARS_NAMES = set("""
abs add addi addiu addu and andi b beq beqz bge bgeu bgez bgezal bgt bgtu bgtz ble bleu blez blt bltu bltz bltzal
bne bnez break clo clz div divu eret j jal jalr jr la lb lbu ld lh lhu li ll lui lw lwl lwr madd maddu mfc0 mfhi
mflo move movn movz msub msubu mtc0 mthi mtlo mul mulo mulou mult multu mulu neg negu nop nor not or ori rem remu
rol ror sb sc sd seq sge sgeu sgt sgtu sh sle sleu sll sllv slt slti sltiu sltu sne sra srav srl srlv sub subi subiu
subu sw swl swr syscall teq teqi tge tgei tgeiu tgeu tlt tlti tltiu tltu tne tnei ulh ulhu ulw ush usw xor xori
bc1f bc1t ldc1 lwc1 mfc1 mtc1 sdc1 swc1
""".split())

MARS_GP, MARS_SP = 0x1800, 0x2ffc        # 课程 MARS（CompactLargeText）启动时的 $gp / $sp


def _operands(c):
    return [t for t in re.split(r"[\s,()]+", c.syntax.partition(" ")[2]) if t]


def mars_warnings(stage, customs, programs):
    """programs：[(标题, 汇编)]。返回 [提示文字]。"""
    out = []
    for c in customs:
        if c.name.lower() in MARS_NAMES:
            out.append(f"{c.name} 和 MARS 自带的同名指令重名。导入的 .class 排在自带指令后面，MARS 汇编 {c.name} 时仍按自带的那条出码、"
                       f"按自带的语义执行，同学在 MARS 里跑的其实不是你的题。建议换一个名字。")
        ops = _operands(c)
        if ops and ops[0] in ("imm", "simm", "uimm", "offset", "shamt", "index"):
            out.append(f"{c.name} 的第一个操作数是立即数（{c.syntax}）。课程 MARS 的指令模板不支持这种写法，导入 .class 后汇编会报"
                       f"“操作数格式不对”。可以把一个寄存器操作数放到最前面。")
    hit = []
    for title, asm in programs:
        try:
            code, _, _ = custom_mod.program_from_asm(stage, asm, customs)
            a, b = _trace(stage, code, customs, 0, 0), _trace(stage, code, customs, MARS_GP, MARS_SP)
        except Exception:
            continue
        if a != b:
            hit.append(title)
    if hit:
        out.append(f"有 {len(hit)} 个测试点（{'、'.join(hit[:3])}{'…' if len(hit) > 3 else ''}）读了没写过的 $gp 或 $sp。CO Card 里所有寄存器开机都是 0，"
                   f"课程 MARS 里 $gp = 0x1800、$sp = 0x2ffc，同学在 MARS 里跑出的轨迹会和判题对不上。建议在 TESTS 里先给它们赋值再用。")
    return out


def _trace(stage, code, customs, gp, sp):
    m = Machine(stage, code, customs, max_steps=200000)
    m.r[28], m.r[29] = gp, sp
    try:
        m.run(max(code))
    except Exception as e:
        return ["!", str(e)]
    return [l for _, l in m.seq]


# ---------------------------------------------------------------- 边界探测

def _li(reg, v):
    v &= 0xffffffff
    return [f"lui ${reg}, 0x{v >> 16:x}", f"ori ${reg}, ${reg}, 0x{v & 0xffff:x}"]


REG = {"rs": 8, "rt": 9, "rd": 10, "base": 8}
VALUES = [("都是 0", 0, 0), ("最大正数和 1（相加会溢出）", 0x7fffffff, 1),
          ("最小负数和 −1", 0x80000000, 0xffffffff), ("全 1 和全 1", 0xffffffff, 0xffffffff),
          ("符号位不同的小数", 0x00000005, 0xfffffffb)]
IMMS = [("0", 0), ("0x7fff（最大正偏移）", 0x7fff), ("0x8000（符号位为 1）", 0x8000), ("0xffff", 0xffff)]
MEMWORDS = (0x80ff7f01, 0x12345678)       # 放在 0x100 / 0x104，供读内存的指令取
IMPLICIT_INIT = {29: 0x00000200, 31: 0x00003abc, 28: 0x00000180}


def _cases(c, uses_hilo):
    """返回 [(说明, {寄存器名: 值}, {操作数名: 写法})]。"""
    ops = _operands(c)
    src = getattr(c, "source", "") or ""
    regs = [o for o in ops if o in ("rs", "rt", "rd")]
    reads = [o for o in ("rs", "rt") if o in ops and re.search(rf"R\[\s*{o}\s*\]", src)]
    is_mem = "base" in ops
    has_label = "label" in ops
    imm = next((o for o in ops if o in ("imm", "simm", "uimm")), None)
    dest = next((o for o in ("rd", "rt", "rs") if o in regs and re.search(rf"set_reg\(\s*{o}\b|link\(\s*{o}\b", src)), None)
    cases = []
    if is_mem:
        for off in (0, 1, 2, 3):
            cases.append((f"地址 0x{0x100 + off:x}" + ("（对齐）" if off == 0 else "（未对齐）"),
                          {"base": 0x100, "rt": 0xdeadbeef}, {"offset": str(off)}))
        cases.append(("地址 0x104（另一个字）", {"base": 0x100, "rt": 0xdeadbeef}, {"offset": "4"}))
        if "rt" in ops:
            for v in (0x00000000, 0x80000001, 0x7ffffffe, 0x0000ff00):        # 写入值 / 条件看 rt 的题需要不同的 rt
                cases.append((f"地址 0x100，rt = 0x{v:08x}", {"base": 0x100, "rt": v}, {"offset": "0"}))
            cases.append(("rt 和 base 是同一个寄存器", {"base": 0x100}, {"offset": "0", "rt": "$8"}))
    elif imm:
        for label, v in IMMS:
            cases.append((f"rs = 0x7fffffff，立即数 {label}", {"rs": 0x7fffffff}, {imm: str(v if imm != "simm" else (v - 0x10000 if v & 0x8000 else v))}))
        cases.append(("rs = 0x80000000，立即数 0xffff", {"rs": 0x80000000}, {imm: str(0xffff if imm != "simm" else -1)}))
    else:
        for label, a, b in VALUES:
            vals = {}
            if reads:
                vals[reads[0]] = a
            if len(reads) > 1:
                vals[reads[1]] = b
            cases.append((("rs、rt " if len(reads) > 1 else "rs ") + label if reads else label, vals, {}))
            if not reads:
                break
    if len(reads) == 2 and not is_mem:
        cases.append(("rs 和 rt 是同一个寄存器（值 0x80000001）", {"rs": 0x80000001}, {"rt": "$8"}))
    if dest and dest != "rs" and "rs" in reads:
        cases.append((f"目的 {dest} 和 rs 是同一个寄存器", {"rs": 0x7fffffff, "rt": 1}, {dest: "$8"}))
    if dest:
        vals = {"base": 0x100, "rt": 0x0f0f0f0f} if is_mem else {"rs": 0x12345678, "rt": 0x0f0f0f0f}
        cases.append(("目的寄存器是 $0", vals, {dest: "$0", "offset": "0"}))
    return cases


def boundary_probe(stage, customs):
    """对第一条新指令跑边界输入。返回 [dict(case, result)]。"""
    if not customs:
        return []
    c = customs[0]
    src = getattr(c, "source", "") or ""
    uses_hilo = bool(re.search(r"\bcpu\.(hi|lo)\b|set_hilo", src))
    hilo_ok = stage in ("P6", "P7")
    ops = _operands(c)
    rows = []
    for title, vals, override in _cases(c, uses_hilo):
        setup = _li(1, MEMWORDS[0]) + ["sw $1, 0x100($0)"] + _li(1, MEMWORDS[1]) + ["sw $1, 0x104($0)"]
        inputs = []
        for name, v in vals.items():
            setup += _li(REG[name], v)
        for r in sorted(set(int(x) for x in re.findall(r"R\[\s*(\d+)\s*\]", src)) - {0}):
            v = IMPLICIT_INIT.get(r, 0x1234)              # 语义里固定用到的寄存器（栈顶 $29 等）
            setup += _li(r, v)
        for reg, v in sorted({REG[n]: v for n, v in vals.items()}.items()):
            inputs.append(f"${reg} = 0x{v & 0xffffffff:08x}")
        for r in sorted(set(int(x) for x in re.findall(r"R\[\s*(\d+)\s*\]", src)) - {0}):
            inputs.append(f"${r} = 0x{IMPLICIT_INIT.get(r, 0x1234):08x}")
        if uses_hilo and hilo_ok:
            setup += _li(1, 0x80000000) + ["mthi $1"] + _li(1, 0xffffffff) + ["mtlo $1"]
            inputs.append("HI = 0x80000000，LO = 0xffffffff")
        args = []
        for o in ops:
            if o in override:
                args.append(override[o])
            elif o in REG:
                args.append(f"${REG[o]}")
            elif o == "label":
                args.append("PROBE_T")
            elif o == "target":
                args.append("PROBE_T")
            elif o in ("offset", "imm", "simm", "uimm", "shamt", "index"):
                args.append("0")
            else:
                args.append("0")
        line = c.syntax.partition(" ")[0] + " " + _fill(c.syntax, args)
        # 标签后面连放 8 个标记：第一个执行到的标记说明跳到了标签后第几条
        tail = ["nop", "ori $24, $0, 0x11", "ori $24, $0, 0x22", "PROBE_T:"] + [f"ori $25, $0, 0x{0x70 + i:x}" for i in range(8)]
        if uses_hilo and hilo_ok:
            tail += ["mfhi $11", "mflo $12"]
        asm = "\n".join(setup + [line] + tail)
        rows.append(dict(case=title, asm_line=line.strip(), result=_run_probe(stage, customs, asm, len(setup), ops, uses_hilo and hilo_ok),
                         inputs=inputs, pc=0x3000 + 4 * len(setup), mem=any(o == "base" for o in ops)))
    return rows


def _fill(syntax, args):
    """按声明写法的标点把操作数填回去：bcl rs, rt, label → $8, $9, PROBE_T。"""
    rest = syntax.partition(" ")[2]
    it = iter(args)
    return re.sub(r"[A-Za-z_][A-Za-z_0-9]*", lambda m: next(it), rest)


def _run_probe(stage, customs, asm, setup_len, ops, show_hilo):
    try:
        code, _, _ = custom_mod.program_from_asm(stage, asm, customs)
    except Exception as e:
        return f"汇编失败：{e}"
    pcs = sorted(code)
    ipc = pcs[setup_len]
    m = Machine(stage, code, customs, max_steps=5000)
    fail = None
    try:
        m.run(pcs[-1])
    except Exception as e:
        fail = str(e)
    mine = [l.split(": ", 1)[1] for _, l in m.seq if l.startswith(f"@{ipc:08x}:")]
    parts = mine[:] or ["不写任何寄存器或内存"]
    if fail:
        jump = re.search(r"取指地址 (0x[0-9a-f]+)", fail)
        if jump and m.steps > setup_len + 1:
            return "；".join(parts + [f"跳转到 {jump.group(1)}（在程序外，这里不再往下跑）"])
        if "未对齐" in fail:
            fail += "（这种输入题目要保证不出现，或者在语义里写明怎么处理）"
        return f"执行失败：{fail}" if not mine else "；".join(parts + [f"随后执行失败：{fail}"])
    if "label" in ops or "target" in ops:
        later = [l for _, l in m.seq if "$24 <= 00000011" in l]
        marks = [int(l.rsplit(" ", 1)[1], 16) for _, l in m.seq if ": $25 <= 0000007" in l]
        if later:
            parts.append("不跳转")
        elif marks:
            parts.append(f"跳转到 0x{ipc + 16 + 4 * (marks[0] - 0x70):08x}")
        else:
            parts.append("跳转")
    if show_hilo:
        hl = {l.split(": ", 1)[1].split(" <= ")[0]: l.split(" <= ")[1] for _, l in m.seq if "$11 <=" in l or "$12 <=" in l}
        parts.append(f"HI = {hl.get('$11', '?')}，LO = {hl.get('$12', '?')}")
    return "；".join(parts)
