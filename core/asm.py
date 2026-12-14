"""小型 MIPS 汇编器：课程 P4–P7 指令 + 常用伪指令 + 用户声明的新指令。

与 MARS 的差别：li/la 只展开成 lui/ori（不借用 $at），便于在指令集很小的 P4/P5 上运行。
生成的机器码同时喂给参考模型和你的 CPU，因此展开方式不影响对拍结果。
"""
from __future__ import annotations

import re

MASK = 0xffffffff
REG_NAMES = {"zero": 0, "at": 1, "v0": 2, "v1": 3, "a0": 4, "a1": 5, "a2": 6, "a3": 7,
             "t0": 8, "t1": 9, "t2": 10, "t3": 11, "t4": 12, "t5": 13, "t6": 14, "t7": 15,
             "s0": 16, "s1": 17, "s2": 18, "s3": 19, "s4": 20, "s5": 21, "s6": 22, "s7": 23,
             "t8": 24, "t9": 25, "k0": 26, "k1": 27, "gp": 28, "sp": 29, "fp": 30, "s8": 30, "ra": 31}
FIELD_WIDTH = {"imm16": 16, "offset16": 16, "target26": 26, "instr_index": 26, "rs": 5, "rt": 5, "rd": 5, "shamt": 5, "sa": 5, "base": 5, "imm": 16, "offset": 16, "label": 16,
               "target": 26}
FIELD_ALIAS = {"imm16": "imm", "offset16": "imm", "target26": "target", "instr_index": "target", "base": "rs", "sa": "shamt", "offset": "imm", "label": "imm"}


class AsmError(ValueError):
    def __init__(self, line, message):
        super().__init__(f"第 {line} 行：{message}" if line else message)
        self.line = line


# 基础指令：名称 -> (格式, opcode, funct/rt, 操作数语法)
R3 = "rd, rs, rt"
BASE = {
    "add": ("R", 0, 0x20, R3), "addu": ("R", 0, 0x21, R3), "sub": ("R", 0, 0x22, R3), "subu": ("R", 0, 0x23, R3),
    "and": ("R", 0, 0x24, R3), "or": ("R", 0, 0x25, R3), "xor": ("R", 0, 0x26, R3), "nor": ("R", 0, 0x27, R3),
    "slt": ("R", 0, 0x2a, R3), "sltu": ("R", 0, 0x2b, R3),
    "sllv": ("R", 0, 0x04, "rd, rt, rs"), "srlv": ("R", 0, 0x06, "rd, rt, rs"), "srav": ("R", 0, 0x07, "rd, rt, rs"),
    "sll": ("R", 0, 0x00, "rd, rt, shamt"), "srl": ("R", 0, 0x02, "rd, rt, shamt"), "sra": ("R", 0, 0x03, "rd, rt, shamt"),
    "jr": ("R", 0, 0x08, "rs"), "jalr": ("R", 0, 0x09, "rd, rs"),
    "mult": ("R", 0, 0x18, "rs, rt"), "multu": ("R", 0, 0x19, "rs, rt"), "div": ("R", 0, 0x1a, "rs, rt"),
    "divu": ("R", 0, 0x1b, "rs, rt"), "mfhi": ("R", 0, 0x10, "rd"), "mflo": ("R", 0, 0x12, "rd"),
    "mthi": ("R", 0, 0x11, "rs"), "mtlo": ("R", 0, 0x13, "rs"), "syscall": ("R", 0, 0x0c, ""),
    "addi": ("I", 0x08, None, "rt, rs, imm"), "addiu": ("I", 0x09, None, "rt, rs, imm"),
    "andi": ("I", 0x0c, None, "rt, rs, imm"), "ori": ("I", 0x0d, None, "rt, rs, imm"),
    "xori": ("I", 0x0e, None, "rt, rs, imm"), "slti": ("I", 0x0a, None, "rt, rs, imm"),
    "sltiu": ("I", 0x0b, None, "rt, rs, imm"), "lui": ("I", 0x0f, None, "rt, imm"),
    "lb": ("I", 0x20, None, "rt, offset(base)"), "lh": ("I", 0x21, None, "rt, offset(base)"),
    "lw": ("I", 0x23, None, "rt, offset(base)"), "lbu": ("I", 0x24, None, "rt, offset(base)"),
    "lhu": ("I", 0x25, None, "rt, offset(base)"), "sb": ("I", 0x28, None, "rt, offset(base)"),
    "sh": ("I", 0x29, None, "rt, offset(base)"), "sw": ("I", 0x2b, None, "rt, offset(base)"),
    "beq": ("B", 0x04, None, "rs, rt, label"), "bne": ("B", 0x05, None, "rs, rt, label"),
    "blez": ("B", 0x06, None, "rs, label"), "bgtz": ("B", 0x07, None, "rs, label"),
    "bltz": ("B1", 0x01, 0, "rs, label"), "bgez": ("B1", 0x01, 1, "rs, label"),
    "j": ("J", 0x02, None, "target"), "jal": ("J", 0x03, None, "target"),
    "mfc0": ("C0", 0x10, 0, "rt, rd"), "mtc0": ("C0", 0x10, 4, "rt, rd"), "eret": ("ERET", 0x10, None, ""),
}


def parse_int(text, line=None):
    text = text.strip()
    try:
        if re.fullmatch(r"-?0[xX][0-9a-fA-F]+", text):
            return int(text, 16)
        if re.fullmatch(r"-?0[bB][01]+", text):
            return int(text, 2)
        if re.fullmatch(r"'.'", text):
            return ord(text[1])
        return int(text, 10)
    except ValueError:
        raise AsmError(line, f"无法识别的数字 {text}")


def parse_reg(text, line=None):
    t = text.strip().lstrip("$").lower()
    if t.isdigit() and 0 <= int(t) < 32:
        return int(t)
    if t in REG_NAMES:
        return REG_NAMES[t]
    raise AsmError(line, f"无法识别的寄存器 {text}")


class Custom:
    """用户声明的新指令。pattern 形如 '000000 rs rt rd 00000 110000'（与题目册写法一致）。"""

    def __init__(self, syntax, pattern, func=None):
        syntax = syntax.strip()
        self.name, _, operands = syntax.partition(" ")
        self.name = self.name.lower()
        self.operands = operands.strip()
        self.func = func
        fields, pos = [], 32
        self.fixed_mask = self.fixed_value = 0
        for token in pattern.split():
            if re.fullmatch(r"[01xX]+", token):
                width = len(token)
                pos -= width
                if not re.search("[xX]", token):
                    self.fixed_mask |= ((1 << width) - 1) << pos
                    self.fixed_value |= int(token, 2) << pos
            else:
                name = token.lower()
                if name not in FIELD_WIDTH:
                    raise AsmError(None, f"新指令 {self.name}：编码里有不认识的字段 {token}（可用 rs rt rd shamt imm offset target）")
                width = FIELD_WIDTH[name]
                pos -= width
                fields.append((FIELD_ALIAS.get(name, name), pos, width))
        if pos != 0:
            raise AsmError(None, f"新指令 {self.name}：编码总位数是 {32 - pos}，应为 32")
        self.fields = fields
        self.syntax = syntax
        self.writes = None
        self.writes_text = None
        self.title = None
        self.imm_label = False
        self.source = ""

    def matches(self, word):
        return (word & self.fixed_mask) == self.fixed_value

    def decode(self, word):
        return {name: (word >> pos) & ((1 << width) - 1) for name, pos, width in self.fields}

    def kinds(self):
        return {name for name, _, _ in self.fields}


def _operand_kinds(syntax):
    """把 'rt, offset(base)' 变成 ['rt','offset','base']。"""
    return [x for x in re.split(r"[\s,()]+", syntax) if x]


def _split_args(text):
    return [x for x in re.split(r"[\s,()]+", text.strip()) if x]


class Assembler:
    def __init__(self, customs=(), delay_slot=True):
        self.customs = {c.name: c for c in customs}
        self.delay_slot = delay_slot

    def expand(self, name, args, line):
        """伪指令展开，返回 [(name, args)]。"""
        def li(reg, value):
            value &= MASK
            hi, lo = value >> 16, value & 0xffff
            if hi == 0:
                return [("ori", [reg, "$0", str(lo)])]
            if lo == 0:
                return [("lui", [reg, str(hi)])]
            return [("lui", [reg, str(hi)]), ("ori", [reg, reg, str(lo)])]
        if name == "nop":
            return [(".word", ["0"])]
        if name == "li":
            if len(args) != 2:
                raise AsmError(line, "li 需要 2 个操作数")
            return li(args[0], parse_int(args[1], line))
        if name == "la":
            return [("lui", [args[0], "%hi(" + args[1] + ")"]), ("ori", [args[0], args[0], "%lo(" + args[1] + ")"])]
        if name == "move":
            return [("add", [args[0], args[1], "$0"])]
        if name == "b":
            return [("beq", ["$0", "$0", args[0]])]
        if name == "beqz":
            return [("beq", [args[0], "$0", args[1]])]
        if name == "bnez":
            return [("bne", [args[0], "$0", args[1]])]
        if name == "not":
            return [("nor", [args[0], args[1], "$0"])]
        if name in ("neg", "negu"):
            return [("sub", [args[0], "$0", args[1]])]
        return [(name, args)]

    def assemble(self, source):
        sections = {"text": 0x3000, "ktext": 0x4180}
        section = "text"
        pcs = dict(sections)
        rows = []  # (pc, name, args, line, text)
        labels = {}
        for number, raw in enumerate(source.splitlines(), 1):
            text = raw.split("#", 1)[0].strip()
            while True:
                m = re.match(r"^([A-Za-z_.$][\w.$]*)\s*:\s*", text)
                if not m:
                    break
                if m.group(1) in labels:
                    raise AsmError(number, f"标签 {m.group(1)} 重复定义")
                labels[m.group(1)] = pcs[section]
                text = text[m.end():]
            if not text:
                continue
            m = re.match(r"^(\.\w+)\s*(.*)$", text)
            if m:
                directive, rest = m.group(1).lower(), m.group(2)
                if directive in (".text", ".ktext"):
                    section = directive[1:]
                    if rest.strip():
                        pcs[section] = parse_int(rest, number)
                    continue
                if directive in (".globl", ".global", ".align", ".set", ".ent", ".end"):
                    continue
                if directive == ".data":
                    raise AsmError(number, "自定义测试不支持 .data 段：评测时 DM 初值全为 0，请在程序里用 sw 写入初值")
                if directive == ".word":
                    for item in _split_args(rest):
                        rows.append((pcs[section], ".word", [item], number, raw.strip()))
                        pcs[section] += 4
                    continue
                raise AsmError(number, f"不支持的伪指令 {directive}")
            parts = text.split(None, 1)
            name = parts[0].lower()
            args = [a.strip() for a in parts[1].split(",")] if len(parts) > 1 else []
            # offset(base) 保持在一个参数里
            for exp_name, exp_args in self.expand(name, args, number):
                rows.append((pcs[section], exp_name, exp_args, number, raw.strip()))
                pcs[section] += 4
        code = {}
        listing = {}
        for pc, name, args, line, text in rows:
            word = self.encode(pc, name, args, labels, line)
            if pc in code:
                raise AsmError(line, f"地址 0x{pc:08x} 被重复占用（.text 太长，和 .ktext 重叠了？）")
            code[pc] = word
            listing[pc] = (name + " " + ", ".join(args)).strip() if name != ".word" else text
        return code, listing, labels, rows

    def _value(self, text, labels, line, pc=None, kind="imm"):
        t = text.strip()
        m = re.fullmatch(r"%(hi|lo)\((.+)\)", t)
        if m:
            value = self._value(m.group(2), labels, line)
            return (value >> 16) & 0xffff if m.group(1) == "hi" else value & 0xffff
        if t in labels:
            return labels[t]
        return parse_int(t, line)

    def encode(self, pc, name, args, labels, line):
        if name == ".word":
            return self._value(args[0], labels, line) & MASK
        if name in self.customs:
            return self.encode_custom(self.customs[name], pc, args, labels, line)
        if name not in BASE:
            raise AsmError(line, f"不认识的指令 {name}；如果是新指令，请在“新指令”里声明它的编码和语义")
        form, op, fn, syntax = BASE[name]
        kinds = _operand_kinds(syntax)
        flat = _split_args(", ".join(args))
        if len(flat) != len(kinds):
            raise AsmError(line, f"{name} 的操作数应为：{syntax or '（无）'}")
        val = {}
        for kind, item in zip(kinds, flat):
            if kind in ("rs", "rt", "rd", "base"):
                val[FIELD_ALIAS.get(kind, kind)] = parse_reg(item, line)
            elif kind == "label":
                target = self._value(item, labels, line)
                offset = (target - pc - 4) >> 2 if item in labels else target
                if not -32768 <= offset <= 32767:
                    raise AsmError(line, "分支偏移超出 16 位范围")
                val["imm"] = offset & 0xffff
            elif kind == "target":
                target = self._value(item, labels, line)
                val["target"] = (target >> 2) & 0x3ffffff
            elif kind == "shamt":
                val["shamt"] = self._value(item, labels, line) & 31
            else:
                v = self._value(item, labels, line)
                if not -32768 <= v <= 0xffff:
                    raise AsmError(line, f"立即数 {item} 超出 16 位范围")
                val["imm"] = v & 0xffff
        rs, rt, rd = val.get("rs", 0), val.get("rt", 0), val.get("rd", 0)
        if form == "R":
            return (rs << 21) | (rt << 16) | (rd << 11) | (val.get("shamt", 0) << 6) | fn
        if form in ("I", "B"):
            return (op << 26) | (rs << 21) | (rt << 16) | val.get("imm", 0)
        if form == "B1":
            return (op << 26) | (rs << 21) | (fn << 16) | val.get("imm", 0)
        if form == "J":
            return (op << 26) | val["target"]
        if form == "C0":
            return (op << 26) | (fn << 21) | (rt << 16) | (rd << 11)
        if form == "ERET":
            return 0x42000018
        raise AsmError(line, name)

    def encode_custom(self, custom, pc, args, labels, line):
        kinds = _operand_kinds(custom.operands)
        flat = _split_args(", ".join(args))
        if len(flat) != len(kinds):
            raise AsmError(line, f"{custom.name} 的操作数应为：{custom.operands or '（无）'}")
        word = custom.fixed_value
        positions = {name: (pos, width) for name, pos, width in custom.fields}
        for kind, item in zip(kinds, flat):
            field = FIELD_ALIAS.get(kind, kind)
            if field not in positions:
                raise AsmError(line, f"{custom.name} 的操作数 {kind} 在编码里没有对应字段")
            pos, width = positions[field]
            if kind in ("rs", "rt", "rd", "base"):
                value = parse_reg(item, line)
            elif kind == "label":
                target = self._value(item, labels, line)
                value = ((target - pc - 4) >> 2) if item in labels else target
            elif kind == "target":
                value = self._value(item, labels, line) >> 2
            else:
                value = self._value(item, labels, line)
            word |= (value & ((1 << width) - 1)) << pos
        return word


def layout(code, end_marker=True):
    """把 {pc: word} 排成 code.txt 行（0x3000 起，每行一个字）。返回 (lines, finish_pc)。"""
    text_pcs = [pc for pc in code if pc < 0x4180]
    last = max(text_pcs) if text_pcs else 0x2ffc
    finish = None
    if end_marker:
        finish = last + 4
        marker = [(0x0d << 26) | (30 << 16) | 0xcafe, 0x1000ffff, 0]  # ori $30,$0,0xcafe; beq $0,$0,-1; nop
        for i, word in enumerate(marker):
            pc = finish + 4 * i
            if pc in code:
                raise AsmError(None, ".text 太长，和 .ktext（0x4180）重叠了")
            code[pc] = word
    top = max(code)
    lines = []
    for pc in range(0x3000, top + 4, 4):
        lines.append(f"{code.get(pc, 0):08x}")
    return lines, finish


IRQ_DIRECTIVE = re.compile(r"^(\s*)\.interrupt\b\s*(?:#.*|//.*)?$", re.I)


def mark_interrupts(source):
    """把 `.interrupt` 伪指令换成内部标签。返回 (新源码, 标签名列表)。
    `.interrupt` 表示：宏观 PC 第一次到达它后面那条指令时，外部中断线拉高（仅 P7）。"""
    out, names = [], []
    for line in source.splitlines():
        m = IRQ_DIRECTIVE.match(line)
        if m:
            name = f"__irq{len(names)}"
            names.append(name)
            out.append(f"{m.group(1)}{name}:")
        else:
            out.append(line)
    return "\n".join(out) + "\n", names
