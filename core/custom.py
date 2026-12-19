"""自定义测试：汇编（或 code.txt）+ 新指令声明 → 参考模型期望 → 用阶段评测 TB 跑你的 CPU。"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import tempfile
import time

from .asm import Assembler, AsmError, Custom, layout, BASE, mark_interrupts
from .isa_sim import Machine, Unsupported, HELPERS, signed
from . import toolchain

ROOT = toolchain.ROOT
STAGE_DIR = {"P4": ROOT / "p4", "P5": ROOT / "p5", "P6": ROOT / "p6", "P7": ROOT / "p7"}

TEMPLATE = '''# 声明新指令（照抄题目册的编码），评测机会据此算期望，并能自动生成 24 个测试点。
#   @instr("汇编写法", "32 位编码：0/1 常量 + 字段 rs rt rd shamt imm/offset(16) target(26)", writes="可选")
#   def 名字(cpu, 需要的字段...):  语义
# 字段参数：rs rt rd shamt（寄存器号）、imm/uimm（零扩展）、simm/offset（符号扩展）、base（同 rs）、
#          label（分支目标地址）、target（j 型跳转地址）
# 读写：R[rs] 读寄存器（读到的是执行前的旧值）、cpu.set_reg(i, v)、cpu.hi / cpu.lo、cpu.set_hilo(hi, lo)、
#       cpu.load(addr, size, sign=False)、cpu.store(addr, size, value)、cpu.jump(addr)、cpu.link(31)、
#       cpu.annul()、cpu.exception(code)（仅 P7）、cpu.pc
# 工具：bits(x, 31, 16) 即 x[31:16]，bits(x, 31) 即 x[31]；sext(x, 16) 符号扩展；zext(x, 16)；
#       cat(a, 16, b, 16) 即 {a[15:0], b[15:0]}；signed(x)；u32(x)；ones(x)；clz(x)；ctz(x)
# writes（可选）：目的寄存器由数据决定时声明所有可能，如 writes="rt|31"、writes="0..31"

# 例 1：R 型运算
@instr("clz rd, rs", "000000 rs 00000 rd 00000 110011")
def clz_(cpu, rd, rs):
    cpu.set_reg(rd, clz(R[rs]))

# 例 2：目的寄存器由读到的数据决定
# @instr("lwer rt, offset(base)", "111001 base rt offset16", writes="0..30")
# def lwer(cpu, rt, base, offset):
#     word = cpu.load(u32(R[base] + offset) & ~3, 4)
#     cpu.set_reg((word + R[rt]) & 0x1e, word)

# 例 3：条件跳转并链接
# @instr("blezalc rs, label", "110000 rs 00000 offset16")
# def blezalc(cpu, rs, label):
#     if signed(R[rs]) <= 0:
#         cpu.link(31)
#         cpu.jump(label)

# 例 4：乘除类
# @instr("msub rs, rt", "000000 rs rt 00000 00000 110010")
# def msub(cpu, rs, rt):
#     v = ((cpu.hi << 32) | cpu.lo) - signed(R[rs]) * signed(R[rt])
#     cpu.set_hilo(bits(v, 63, 32), bits(v, 31, 0))
'''

SAMPLE_ASM = '''# 自定义测试程序：从 0x3000 开始执行，程序结尾会自动追加结束标记。
# 支持 li / la / move / b / beqz / bnez / nop 等伪指令；P7 可以用 .ktext 0x4180 写异常处理程序。
.text
    li   $1, 0x7fffffff
    li   $2, 1
    add  $3, $1, $2
    sw   $3, 0($0)
    lw   $4, 0($0)
    beq  $4, $3, ok
    nop
    ori  $5, $0, 0xbad
ok:
    jal  func
    nop
    j    end
    nop
func:
    add  $6, $31, $0
    jr   $31
    nop
end:
'''


def parse_customs(text):
    customs = []

    def instr(syntax, pattern, writes=None, title=None, imm_label=False):
        def wrap(func):
            c = Custom(syntax, pattern, func)
            c.writes = parse_writes(writes, c) if writes else None
            c.writes_text = writes
            c.title = title
            c.imm_label = bool(imm_label)    # imm 字段本身就是一个代码地址（自动出题时写成标签）
            customs.append(c)
            return func
        return wrap
    namespace = dict(HELPERS, instr=instr, __builtins__=__builtins__)
    text = (text or "").strip()
    if text:
        try:
            exec(compile(text, "<新指令声明>", "exec"), namespace)
        except AsmError:
            raise
        except SyntaxError as error:
            raise ValueError(f"新指令声明第 {error.lineno} 行有语法错误：{error.msg}")
        except Exception as error:
            raise ValueError(f"新指令声明执行出错：{type(error).__name__}: {error}")
    try:
        import ast
        tree = ast.parse(text)
        funcs = {n.name: ast.get_source_segment(text, n) for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        for c in customs:
            c.source = funcs.get(getattr(c.func, "__name__", ""), "") or ""
    except SyntaxError:
        pass
    names = [c.name for c in customs]
    for c in customs:
        if c.name in BASE:
            raise ValueError(f"新指令 {c.name} 与基础指令重名")
    if len(set(names)) != len(names):
        raise ValueError("新指令重名")
    return customs


def _tests_from(text, var):
    namespace = dict(HELPERS, instr=lambda *a, **k: (lambda f: f), __builtins__=__builtins__)
    try:
        exec(compile((text or "").strip(), "<新指令声明>", "exec"), namespace)
    except Exception:
        return []
    out = []
    for item in namespace.get(var) or []:
        title, asm = item
        out.append((str(title), str(asm)))
    return out


def extra_tests(text):
    """声明里可选的 TESTS = [("标题", "汇编文本"), ...]（出题人手写的定向测试）和 AUTO_TESTS
    （“检查质量”自动补的），依次排在自动生成的 24 个之后。"""
    return _tests_from(text, "TESTS") + _tests_from(text, "AUTO_TESTS")


def auto_tests(text):
    return _tests_from(text, "AUTO_TESTS")


def parse_writes(text, custom):
    """writes="rt|31"、"rd"、"0..15|31"、"none" → [('field','rt'), ('reg',31), ...]。"""
    items = []
    for token in re.split(r"[|,\s]+", str(text).strip()):
        if not token:
            continue
        t = token.lower().lstrip("$")
        if t in ("none", "无"):
            continue
        if t in ("rs", "rt", "rd", "base"):
            items.append(("field", "rs" if t == "base" else t))
        elif re.fullmatch(r"\d+\.\.\d+", t):
            a, b = map(int, t.split(".."))
            items += [("reg", r) for r in range(a, b + 1)]
        elif t.isdigit() and int(t) < 32:
            items.append(("reg", int(t)))
        else:
            raise ValueError(f"新指令 {custom.name} 的 writes 里有看不懂的项：{token}（可写 rs/rt/rd、寄存器号、a..b 区间、none）")
    return items


def resolve_writes(custom, fields):
    if custom.writes is None:
        return None
    regs = set()
    for kind, value in custom.writes:
        regs.add(fields.get(value, 0) if kind == "field" else value)
    regs.discard(0)
    return regs


def disassemble(word, customs=()):
    for c in customs:
        if c.matches(word):
            f = c.decode(word)
            return c.name + " " + ", ".join(f"{k}={v}" for k, v in f.items())
    if word == 0:
        return "nop"
    if word == 0x42000018:
        return "eret"
    op, rs, rt, rd, sh, fn, imm = word >> 26, (word >> 21) & 31, (word >> 16) & 31, (word >> 11) & 31, (word >> 6) & 31, word & 63, word & 0xffff
    for name, (form, o, f, syntax) in BASE.items():
        if form == "R" and op == 0 and f == fn:
            regs = dict(rd=rd, rs=rs, rt=rt, shamt=sh)
            return name + " " + ", ".join((f"${regs[x]}" if x != "shamt" else str(sh)) for x in re.split(r"[ ,]+", syntax) if x)
        if form in ("I", "B") and o == op:
            if "offset" in syntax:
                return f"{name} ${rt}, {signed(imm, 16)}(${rs})"
            if form == "B":
                return f"{name} ${rs}, ${rt}, {signed(imm, 16)}" if "rt" in syntax else f"{name} ${rs}, {signed(imm, 16)}"
            return f"{name} ${rt}, ${rs}, 0x{imm:04x}" if "rs" in syntax else f"{name} ${rt}, 0x{imm:04x}"
        if form == "J" and o == op:
            return f"{name} 0x{(word & 0x3ffffff) << 2:08x}"
        if form == "C0" and op == 0x10 and rs == f:
            return f"{name} ${rt}, ${rd}"
        if form == "B1" and op == 1 and rt == f:
            return f"{name} ${rs}, {signed(imm, 16)}"
    return f".word 0x{word:08x}"


def program_from_asm(stage, asm_text, customs):
    asm_text, irq_names = mark_interrupts(asm_text)
    if irq_names and stage != "P7":
        raise ValueError(".interrupt（注入外部中断）只在 P7 可用")
    if len(irq_names) > 8:
        raise ValueError(".interrupt 最多 8 个（testbench 最多支持 8 个注入点）")
    assembler = Assembler(customs, delay_slot=stage != "P4")
    code, listing, labels, rows = assembler.assemble(asm_text)
    if not any(pc < 0x4180 for pc in code):
        raise ValueError("程序是空的")
    irqs = []
    for name in irq_names:
        pc = labels[name]
        if pc >= 0x4180 or pc not in code:
            raise ValueError(".interrupt 后面要紧跟 .text 里的一条指令")
        if pc not in irqs:
            irqs.append(pc)
            listing = dict(listing)
            listing[pc] = f"{listing.get(pc, '')}   # ← 宏观 PC 到这里时注入外部中断"
    return code, listing, irqs


def program_from_code(stage, code_text, customs):
    words = []
    for number, line in enumerate(code_text.splitlines(), 1):
        line = line.split("#")[0].split("//")[0].strip()
        if not line:
            continue
        if not re.fullmatch(r"(0x)?[0-9a-fA-F]{1,8}", line):
            raise ValueError(f"code.txt 第 {number} 行不是十六进制机器码：{line}")
        words.append(int(line, 16))
    code = {0x3000 + 4 * i: w for i, w in enumerate(words)}
    # 结束标记放在 .text 区域最后一条非零指令之后
    text_pcs = [pc for pc, w in code.items() if pc < 0x4180 and w]
    last = max(text_pcs) if text_pcs else 0x2ffc
    code = {pc: w for pc, w in code.items() if pc <= last or pc >= 0x4180}
    listing = {pc: disassemble(w, customs) for pc, w in code.items()}
    return code, listing, []


def build_case(stage, program, customs, folder, case_id="C01", title="自定义测试"):
    code, listing, irqs = program if len(program) == 3 else (*program, [])
    code = dict(code)
    lines, finish = layout(code)
    listing = dict(listing)
    listing[finish] = "ori $30, $0, 0xcafe   # 评测自动追加的结束标记"
    listing[finish + 4] = "beq $0, $0, -1        # 停机"
    machine = Machine(stage, code, customs, irqs=irqs)
    machine.run(finish)
    if irqs:
        missing = [irqs[i] for i in range(len(irqs)) if i not in machine.irq_fired]
        if missing:
            raise ValueError("这些 .interrupt 注入点程序没有执行到：" + "、".join(f"0x{pc:08x}" for pc in missing))
        irqs = [irqs[i] for i in machine.irq_fired]      # testbench 按触发先后核对，这里按执行顺序排
    cycles = machine.steps * 4 + machine.mdu * 12 + 300
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "code.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "program.lst").write_text("\n".join(f"{pc:08x}  {code.get(pc, 0):08x}  {listing.get(pc, '')}"
                                                   for pc in sorted(listing)) + "\n", encoding="utf-8")
    info = dict(steps=machine.steps, exceptions=machine.exceptions, interrupts=[f"{pc:08x}" for pc in irqs], custom_hits=machine.custom_hits,
                writes=len(machine.grf), stores=len(machine.dm), finish_pc=f"{finish:08x}")
    case = dict(id=case_id, title=title, budget=cycles, code=folder / "code.txt", listing=folder / "program.lst",
                finish_pc=finish)
    if stage == "P7":
        expected = dict(mode="exact", grf=[dict(pc=f"{pc:08x}", reg=r, value=f"{v:08x}") for pc, r, v in machine.grf],
                        dm=machine.dm, int=machine.ints, exceptions=machine.exceptions)
        interrupts = [{"target_pc": f"{pc:08x}", "trigger": "first_negedge_macroscopic_pc_match",
                       "hold_until": "accepted_m_int_write_7f20_7f23"} for pc in irqs]
        spec = dict(id=case_id, title=title, cycles=cycles, finish_pc=f"{finish:08x}", interrupts=interrupts, mid_reset=None,
                    timer=None, labels={"finish": f"{finish:08x}", "handler": "00004180"}, oracle_mode="exact")
        (folder / "expected.json").write_text(json.dumps(expected, indent=1), encoding="utf-8")
        case.update(spec=spec, expected=expected, plusargs=[f"+budget={cycles}", f"+finish_pc={finish:08x}"] +
                    ([f"+irq_count={len(irqs)}"] + [f"+irq{i}={pc:08x}" for i, pc in enumerate(irqs)] if irqs else []),
                    expected_lines=[f"@{pc:08x}: ${r} <= {v:08x}" for pc, r, v in machine.grf])
    else:
        order = _merge_in_execution_order(machine)
        (folder / "expected.log").write_text("\n".join(order) + "\n", encoding="utf-8")
        case.update(expected_lines=order, plusargs=[f"+budget={cycles}"] +
                    ([f"+finish_pc={finish:x}"] if stage == "P6" else []))
    return case, info, listing


def _merge_in_execution_order(machine):
    return [text for _, text in machine.seq]


def stage_module(stage):
    path = STAGE_DIR[stage] / "judge.py"
    spec = importlib.util.spec_from_file_location(f"{stage.lower()}_judge_mod", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(stage, programs, customs_text=""):
    """programs: [{name, asm?|code?}] → (cases, infos)；出错时抛 ValueError（带行号）。"""
    if stage not in STAGE_DIR:
        raise ValueError("自定义测试支持 P4 / P5 / P6 / P7")
    customs = parse_customs(customs_text)
    root = toolchain.ascii_work_root() / "custom"
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d_%H%M%S_"), dir=str(root)))
    cases, infos = [], []
    for index, item in enumerate(programs, 1):
        name = item.get("name") or f"程序{index}"
        try:
            if item.get("asm") is not None:
                program = program_from_asm(stage, item["asm"], customs)
            else:
                program = program_from_code(stage, item.get("code", ""), customs)
            case, info, listing = build_case(stage, program, customs, folder / f"C{index:02d}", f"C{index:02d}", name)
        except (AsmError, Unsupported, ValueError) as error:
            raise ValueError(f"{name}：{error}")
        info["name"] = name
        info["listing"] = [dict(pc=f"{pc:08x}", asm=text) for pc, text in sorted(listing.items())][:600]
        info["expected"] = case["expected_lines"][:400]
        cases.append(case)
        infos.append(info)
    return cases, infos, folder


def run(stage, source, programs, customs_text="", backend=None, on_result=None, save=True):
    cases, infos, folder = prepare(stage, programs, customs_text)
    module = stage_module(stage)
    summary = module.judge("CUSTOM", source, cases=cases, backend=backend, on_result=on_result, save=save, label="自定义测试")
    summary["custom"] = infos
    return summary
