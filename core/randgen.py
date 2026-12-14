"""随机指令流生成器（无尽模式用）。

生成器一段一段地拼程序；每拼一段就用参考模型（isa_sim）把整段前缀跑一遍，
出现未定义行为（越界、未对齐、死循环、P7 中不想要的异常……）就丢掉这一段重新抽。
因此生成出来的程序一定能被参考模型完整执行，期望结果也就是确定的。

难度影响：程序长度、可用寄存器的多少（越少相关越密）、P7 故意制造异常的比例和注入外部中断的次数。
P7 的外部中断用 `.interrupt` 伪指令标在受害指令前面，评测时按宏观 PC 注入（见 isa_sim.Machine 的 irqs）。
"""
from __future__ import annotations

import random

from .asm import Assembler, AsmError, layout, mark_interrupts
from .isa_sim import Machine, Unsupported

MEM = 0x200            # 数据区基址，存放在 $28
BASE = 28
LEVELS = {
    "easy": dict(name="简单", length=40, regs=list(range(1, 13)), exc=0.0, dense=0.15, irq=(1, 1)),
    "normal": dict(name="普通", length=100, regs=list(range(1, 9)), exc=0.04, dense=0.35, irq=(1, 3)),
    "hard": dict(name="困难", length=220, regs=list(range(1, 6)), exc=0.07, dense=0.6, irq=(2, 5)),
}

ALU_R = {"P4": ["add", "sub"], "P5": ["add", "sub"],
         "P6": ["add", "sub", "and", "or", "slt", "sltu"], "P7": ["add", "sub", "and", "or", "slt", "sltu"]}
ALU_I = {"P4": ["ori", "lui"], "P5": ["ori", "lui"],
         "P6": ["addi", "andi", "ori", "lui"], "P7": ["addi", "andi", "ori", "lui"]}
LOADS = {"P4": ["lw"], "P5": ["lw"], "P6": ["lw", "lh", "lb"], "P7": ["lw", "lh", "lb"]}
STORES = {"P4": ["sw"], "P5": ["sw"], "P6": ["sw", "sh", "sb"], "P7": ["sw", "sh", "sb"]}
BRANCH = {"P4": ["beq"], "P5": ["beq"], "P6": ["beq", "bne"], "P7": ["beq", "bne"]}
WIDTH = {"lw": 4, "sw": 4, "lh": 2, "sh": 2, "lb": 1, "sb": 1}

HANDLER = """
.ktext 0x4180
    mfc0 $26, $13
    andi $27, $26, 0x7c
    beq $27, $0, __int_ack
    nop
    mfc0 $27, $14
    addi $27, $27, 4
    mtc0 $27, $14
    eret
__int_ack:
    sw $0, 0x7f20($0)
    eret
"""
# 中断：ExcCode=0，写 0x7f20 确认后回到受害指令重新执行；异常：EPC+4 跳过出错指令。
NO_IRQ_VICTIM = {"mult", "multu", "div", "divu", "mthi", "mtlo"}   # 乘除槽在 E 级就开始动作，课程不要求这种情况
JUMPS = {"beq", "bne", "blez", "bgtz", "bltz", "bgez", "j", "jal", "jr", "jalr"}


class Gen:
    def __init__(self, stage, seed, level="normal", mods=None):
        """mods（Boss 限制）：regs 覆盖寄存器池，weights 片段权重倍数，scale 长度倍数，exc 异常比例。"""
        self.stage = stage
        self.level = dict(LEVELS.get(level, LEVELS["normal"]))
        self.mods = mods or {}
        if self.mods.get("regs"):
            self.level["regs"] = list(self.mods["regs"])
        if self.mods.get("dense") is not None:
            self.level["dense"] = self.mods["dense"]
        if self.mods.get("exc") is not None and stage == "P7":
            self.level["exc"] = self.mods["exc"]
        self.level["length"] = int(self.level["length"] * self.mods.get("scale", 1.0))
        self.rng = random.Random(seed)
        self.slot = stage != "P4"
        self.p7 = stage == "P7"
        self.n = 0
        self.lines = []
        self.recent = []          # 最近写过的寄存器，用来制造相关
        self.asm = Assembler([], self.slot)

    # ------------------------------------------------------------ 工具
    def label(self):
        self.n += 1
        return f"R{self.n}"

    def reg(self, read=False):
        r = self.rng
        if read and self.recent and r.random() < self.level["dense"] + 0.25:
            return r.choice(self.recent[-3:])
        return r.choice(self.level["regs"])

    def wrote(self, reg):
        self.recent = (self.recent + [reg])[-6:]

    def imm(self):
        r = self.rng
        return r.choice([r.getrandbits(16), r.getrandbits(4), 0xffff, 0x8000, 0, 1])

    def value(self):
        r = self.rng
        return r.choice([r.getrandbits(32), r.getrandbits(16), r.getrandbits(8), 0, 1, 0xffffffff, 0x80000000,
                         0x7fffffff]) & 0xffffffff

    # ------------------------------------------------------------ 基本片段
    def simple(self):
        """一条不会跳转、不会出异常的指令（也用来填延迟槽）。"""
        r, st = self.rng, self.stage
        kind = r.random()
        if kind < 0.45:
            op = r.choice(ALU_R[st])
            d, a, b = self.reg(), self.reg(True), self.reg(True)
            if self.p7 and op in ("add", "sub"):
                op = r.choice(["and", "or", "slt", "sltu"])       # 延迟槽 / 普通位置避免意外溢出
            self.wrote(d)
            return [f"{op} ${d}, ${a}, ${b}"]
        if kind < 0.75:
            op = r.choice(ALU_I[st])
            d = self.reg()
            self.wrote(d)
            if op == "lui":
                return [f"lui ${d}, 0x{self.imm():04x}"]
            a = self.reg(True)
            if op == "addi" and self.p7:
                op = "ori"
            return [f"{op} ${d}, ${a}, 0x{self.imm():04x}"]
        if kind < 0.88:
            op = r.choice(LOADS[st])
            w = WIDTH[op]
            d = self.reg()
            self.wrote(d)
            return [f"{op} ${d}, {r.randrange(0, 0x80 // w) * w}(${BASE})"]
        op = r.choice(STORES[st])
        w = WIDTH[op]
        return [f"{op} ${self.reg(True)}, {r.randrange(0, 0x80 // w) * w}(${BASE})"]

    def snippet(self):
        r, st = self.rng, self.stage
        choices = [("simple", 30), ("loaduse", 10), ("addr", 8), ("branch", 14), ("jal", 5), ("jr", 4)]
        if st in ("P6", "P7"):
            choices += [("mdu", 9), ("hilo", 4)]
        if self.p7:
            choices += [("cp0", 3), ("ovf", 3)]
            if self.level["exc"]:
                choices += [("exc", int(self.level["exc"] * 100))]
        boost = self.mods.get("weights") or {}
        choices = [(k, w * boost.get(k, 1)) for k, w in choices]
        names, weights = zip(*choices)
        kind = r.choices(names, weights)[0]
        return getattr(self, "s_" + kind)()

    def s_simple(self):
        return self.simple()

    def s_loaduse(self):
        r = self.rng
        op = r.choice(LOADS[self.stage])
        w = WIDTH[op]
        d = self.reg()
        out = [f"{op} ${d}, {r.randrange(0, 0x80 // w) * w}(${BASE})"]
        self.wrote(d)
        user = r.random()
        if user < 0.5:
            e, other = self.reg(), self.reg(True)
            out.append(f"{r.choice(['or', 'and'] if self.stage in ('P6', 'P7') else ['add'])} ${e}, ${d}, ${other}")
            self.wrote(e)
        elif user < 0.75:
            out.append(f"sw ${d}, {r.randrange(0, 32) * 4}(${BASE})")
        else:
            out.append(f"ori ${d}, ${d}, 0x{self.imm():04x}")
        return out

    def s_addr(self):
        """先算出地址再立即用作基址：考验 base 操作数的转发。"""
        r = self.rng
        a = self.reg()
        off = r.randrange(0, 32) * 4
        out = [f"ori ${a}, $0, 0x{MEM + off:x}"]
        self.wrote(a)
        if r.random() < 0.5:
            out.append(f"sw ${self.reg(True)}, 0(${a})")
        else:
            d = self.reg()
            out.append(f"lw ${d}, 0(${a})")
            self.wrote(d)
        return out

    def body(self, k):
        out = []
        for _ in range(k):
            out += self.simple()
        return out

    def s_branch(self):
        r = self.rng
        op = r.choice(BRANCH[self.stage])
        a = self.reg(True)
        b = a if r.random() < 0.35 else self.reg(True)
        end = self.label()
        out = []
        if r.random() < 0.4:                       # 比较数刚算出来：考验 D 级的转发/阻塞
            out += self.simple()
            if self.recent:
                a = self.recent[-1]
        out.append(f"{op} ${a}, ${b}, {end}")
        if self.slot:
            out += self.simple()
        out += self.body(r.randrange(0, 4))
        out.append(f"{end}:")
        return out

    def s_jal(self):
        r = self.rng
        end = self.label()
        out = [f"jal {end}"]
        if self.slot:
            out += self.simple()
        out += self.body(r.randrange(0, 3))
        out.append(f"{end}:")
        d = self.reg()
        alu = "add" if self.stage in ("P4", "P5") else r.choice(["or", "add"])
        out.append(f"{alu} ${d}, $31, $0")
        self.wrote(d)
        return out

    def s_jr(self):
        r = self.rng
        end = self.label()
        a = self.reg()
        out = [f"la ${a}, {end}"]
        if r.random() < 0.5:
            out += self.simple()
        out.append(f"jr ${a}")
        if self.slot:
            out += self.simple()
        out += self.body(r.randrange(1, 3))
        out.append(f"{end}:")
        return out

    def s_mdu(self):
        r = self.rng
        op = r.choice(["mult", "multu", "div", "divu"])
        a, b = self.reg(True), self.reg(True)
        out = []
        if op.startswith("div"):
            out.append(f"ori ${b}, ${b}, 1")
        out.append(f"{op} ${a}, ${b}")
        for _ in range(r.randrange(0, 3)):
            out += self.simple()
        for _ in range(r.randrange(1, 3)):
            d = self.reg()
            out.append(f"{r.choice(['mfhi', 'mflo'])} ${d}")
            self.wrote(d)
        return out

    def s_hilo(self):
        r = self.rng
        a = self.reg(True)
        out = [f"{r.choice(['mthi', 'mtlo'])} ${a}"]
        if r.random() < 0.5:
            out += self.simple()
        d = self.reg()
        out.append(f"{r.choice(['mfhi', 'mflo'])} ${d}")
        self.wrote(d)
        return out

    def s_cp0(self):
        a, d = self.reg(True), self.reg()
        self.wrote(d)
        return [f"mtc0 ${a}, $14", f"mfc0 ${d}, $14"]

    def s_ovf(self):
        """add/sub/addi 但保证不溢出（P7 的 add 会检查溢出）。"""
        r = self.rng
        a, b, d = self.reg(), self.reg(), self.reg()
        self.wrote(d)
        op = r.choice(["add", "sub", "addi"])
        x, y = r.getrandbits(20), r.getrandbits(20)
        out = [f"ori ${a}, $0, 0x{x & 0xffff:x}", f"ori ${b}, $0, 0x{y & 0xffff:x}"]
        out.append(f"addi ${d}, ${a}, 0x{r.getrandbits(14):x}" if op == "addi" else f"{op} ${d}, ${a}, ${b}")
        return out

    def s_exc(self):
        """P7：故意制造一次异常（不放在延迟槽里），处理程序把 EPC+4 后返回。"""
        r = self.rng
        kind = r.choice(["syscall", "ov", "adel", "ades", "ri", "adel_range"])
        a, d = self.reg(), self.reg()
        if kind == "syscall":
            return ["syscall"]
        if kind == "ov":
            return [f"lui ${a}, 0x7fff", f"ori ${a}, ${a}, 0xffff",
                    f"add ${d}, ${a}, ${a}" if r.random() < 0.5 else f"addi ${d}, ${a}, 0x7fff"]
        if kind == "adel":
            return [f"lw ${d}, {r.choice([1, 2, 3])}(${BASE})"]
        if kind == "ades":
            return [f"sw ${a}, {r.choice([1, 2, 3])}(${BASE})"]
        if kind == "adel_range":
            return [f"lui ${a}, 0x{r.choice([0x7000, 0x0001, 0xffff]):x}", f"lw ${d}, 0(${a})"]
        return [".word 0xfc000000"]

    # ------------------------------------------------------------ 组装
    def prologue(self):
        r = self.rng
        out = [".text", f"    li ${BASE}, 0x{MEM:x}"]
        if self.p7:
            out += ["    li $9, 0x1001", "    mtc0 $9, $12      # SR：IE=1、IM[2]=1，允许外部中断"]
        for reg in sorted(set(self.level["regs"]) | {1, 2, 3, 4, 5, 6, 7, 8}):
            out.append(f"    li ${reg}, 0x{self.value():08x}")
        for k in range(0, 0x80, 4):
            if r.random() < 0.5:
                out.append(f"    li $9, 0x{self.value():08x}")
                out.append(f"    sw $9, {k}(${BASE})")
        return out

    def text(self, body):
        prog = self.prologue() + ["    " + x if not x.endswith(":") else x for x in body]
        if self.p7:
            prog += HANDLER.strip("\n").splitlines()
        return "\n".join(prog) + "\n"

    def check(self, body):
        try:
            code, _, _, _ = self.asm.assemble(self.text(body))
            _, finish = layout(code)
            m = Machine(self.stage, code, max_steps=20000)
            m.run(finish)
            return m
        except (AsmError, Unsupported, ValueError):
            return None

    def build(self):
        target = self.level["length"]
        body, count, fails = [], 0, 0
        while count < target and fails < 200:
            piece = self.snippet()
            trial = body + piece
            # 每段都验证一次；程序很短，参考模型跑一遍是毫秒级
            if self.check(trial) is None:
                fails += 1
                continue
            body = trial
            count += sum(1 for x in piece if not x.endswith(":"))
        text = self.text(body)
        if self.p7:
            text = self.add_interrupts(text)
        return text

    def add_interrupts(self, text):
        """按执行轨迹挑几条正文里的指令，在前面加 .interrupt；约三分之一挑延迟槽里的指令。"""
        r = self.rng
        lo, hi = self.mods.get("irq") or self.level.get("irq", (1, 2))
        want = r.randint(lo, hi)
        if want <= 0:
            return text
        try:
            code, _, _, rows = self.asm.assemble(text)
            _, finish = layout(code)
            m = Machine(self.stage, code, max_steps=20000)
            m.run(finish)
        except (AsmError, Unsupported, ValueError):
            return text
        lines = text.splitlines()
        start = next(i for i, x in enumerate(lines) if x.strip().startswith("mtc0 $9, $12")) + 1
        prev, slots, pick = None, set(), {}
        for pc, name, args, line, _ in rows:
            if pc >= 0x4180:
                continue
            if prev in JUMPS:
                slots.add(pc)
            prev = name
            if line - 1 > start and pc in m.first_visit and name not in NO_IRQ_VICTIM and pc not in pick.values():
                pick.setdefault(line - 1, pc)
        cands = sorted(pick.items(), key=lambda kv: m.first_visit[kv[1]])
        if not cands:
            return text
        in_slot = [c for c in cands if c[1] in slots]
        chosen = set()
        for _ in range(want):
            pool = in_slot if in_slot and r.random() < 0.35 else cands
            left = [c for c in pool if c not in chosen]
            if left:
                chosen.add(r.choice(left))
        for line, _ in sorted(chosen, reverse=True):
            indent = lines[line][:len(lines[line]) - len(lines[line].lstrip())]
            lines.insert(line, indent + ".interrupt")
        marked = "\n".join(lines) + "\n"
        # 带中断再完整跑一遍，确认处理程序能正确确认、返回并跑到结束
        try:
            src, names = mark_interrupts(marked)
            code, _, labels, _ = self.asm.assemble(src)
            _, finish = layout(code)
            mm = Machine(self.stage, code, max_steps=40000, irqs=[labels[n] for n in names])
            mm.run(finish)
            if len(mm.irq_fired) != len(names) or len(mm.ints) != len(names):
                return text
        except (AsmError, Unsupported, ValueError):
            return text
        return marked


def generate(stage, seed, level="normal", mods=None):
    """返回 (名称, 汇编文本)。"""
    g = Gen(stage, seed, level, mods)
    return f"随机指令流 #{seed}", g.build()
