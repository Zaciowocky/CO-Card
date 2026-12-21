"""新指令测试生成器：只需要编码 + 语义，就按题库同款模板自动生成 24 个测试程序。

做法：
1. 探测：在参考模型里用随机/边界值把语义函数跑几百次，推断它读哪些寄存器字段、可能写哪些寄存器、
   是否访存 / 跳转 / 写 HI、LO，以及哪个寄存器操作数要当地址用。
2. 生成：每个测试点按模板安排若干“片段”：先用不同方式（立即数、运算、load、mflo）在 0–3 条指令之前
   产生源操作数，然后执行新指令，再立即用加法 / sw / beq 读取它实际写回的寄存器。
3. 校验：每加一个片段就用参考模型把程序跑一遍，非法（越界、除零、跳飞）就换一组数重来。
"""
from __future__ import annotations

import random
import re

from .asm import Assembler, AsmError, _operand_kinds, layout
from .isa_sim import Machine, Unsupported, Trap, MASK, signed
from . import hazard

MEM = 0x200            # 数据区基址（$28）
REGION = 0x100         # 新指令访存区域：MEM .. MEM+REGION
POOL = list(range(1, 17))
FILL = [17, 18, 19, 20, 21]
OBS = [22, 23, 24, 25]
TMP = [26, 27]
BASE_REG = 28
EDGE = [0, 1, 0xffffffff, 0x80000000, 0x7fffffff, 0x0000ffff, 0xffff0000, 0xaaaaaaaa, 0x55555555,
        0x00000002, 0x80000001, 0x0000001f]
IMM_EDGE = [0, 1, 0x7fff, 0x8000, 0xffff, 0x0004, 0xfffc]

TEMPLATE = (
    [("far", None, "功能与边界值", 6)] * 4
    + [("alu", d, f"源操作数由运算产生（间隔 {d} 条）", 6) for d in range(4)]
    + [("load", d, f"源操作数由 load 产生（间隔 {d} 条）", 6) for d in range(4)]
    + [("alias", 0, "源与源、源与目的为同一寄存器", 6), ("alias", 1, "源与源、源与目的为同一寄存器", 6),
       ("zero", 0, "目的或源为 $0", 6), ("r31", 0, "涉及 $31", 6),
       ("mdu", 0, "源操作数由 mflo 产生（紧邻）", 6), ("mdu", 1, "源操作数由 mflo 产生（间隔 1 条）", 6),
       ("use_sw", 0, "结果马上被 sw 存储", 6), ("use_beq", 0, "结果马上被分支比较", 6),
       ("slot", 1, "位于分支延迟槽（跳转）", 6), ("slot", 0, "位于分支延迟槽（不跳转）", 6),
       ("mix", None, "随机组合", 10), ("regress", None, "与基础指令混合回归", 6)]
)


class GenError(ValueError):
    pass


def encode(custom, fields):
    word = custom.fixed_value
    for name, pos, width in custom.fields:
        word |= (fields.get(name, 0) & ((1 << width) - 1)) << pos
    return word


# ---------------------------------------------------------------- 探测

class Profile:
    def __init__(self):
        self.reg_fields = []          # 语法里的寄存器操作数字段（rs/rt/rd）
        self.read_fields = set()      # 实际读到的字段
        self.write_fields = set()     # 写到的寄存器 == 某字段
        self.write_consts = set()     # 写到的固定寄存器号
        self.write_any = False        # 写到的寄存器不等于任何字段（由数据决定）
        self.stores = self.loads = self.jumps = self.hilo = self.annul = False
        self.jump_from = None         # 跳转目标等于哪个字段的寄存器值
        self.label = False            # 有 label 操作数
        self.target = False           # 有 j 型 target 操作数
        self.addr_fields = set()      # 需要当地址用的寄存器字段
        self.offset_base = False
        self.samples = 0
        self.failures = 0
        self.writes_declared = None

    def summary(self, custom):
        reads = "、".join(sorted(self.read_fields)) or "无"
        writes = sorted(self.write_fields) + [f"${r}" for r in sorted(self.write_consts)]
        if self.write_any:
            writes.append("由数据决定的寄存器")
        kinds = []
        if self.loads:
            kinds.append("读内存")
        if self.stores:
            kinds.append("写内存")
        if self.jumps:
            kinds.append("跳转" + ("（目标来自寄存器 " + self.jump_from + "）" if self.jump_from else ""))
        if self.hilo:
            kinds.append("写 HI/LO")
        if self.annul:
            kinds.append("可能不执行延迟槽")
        return dict(name=custom.name, syntax=custom.syntax, reads=reads, writes="、".join(writes) or "不写寄存器",
                    kinds="、".join(kinds) or "运算", samples=self.samples, failures=self.failures,
                    declared=custom.writes_text)


def _scratch(stage, custom, rng):
    m = Machine(stage, {}, [custom])
    for r in range(1, 32):
        m.r[r] = rng.getrandbits(32)
    m.mem[:] = rng.getrandbits(0x3000 * 8).to_bytes(0x3000, "little")     # 一次生成整块随机内存
    m.hi, m.lo = rng.getrandbits(32), rng.getrandbits(32)
    return m


def _pick_value(rng, role, lanes=(0,), consts=()):
    if role == "data" and consts and rng.random() < 0.25:
        return rng.choice(consts)
    if role == "addr":
        return MEM + 4 * rng.randrange(REGION // 4) + rng.choice(lanes)
    if role == "small":
        return rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 0xffffffff, 0xfffffffe, 0xfffffffc])
    return rng.choice(EDGE) if rng.random() < 0.4 else rng.choice([rng.getrandbits(32), rng.getrandbits(8), rng.getrandbits(16)])


class Config:
    """一组取值策略：每个寄存器字段的角色、地址可用的字节偏移、隐式地址寄存器。"""

    def __init__(self, roles=None, lanes=(0, 1, 2, 3), implicit=(), small_label=False, consts=()):
        self.consts = tuple(consts)
        self.roles = dict(roles or {})
        self.lanes = tuple(lanes)
        self.implicit = tuple(implicit)
        self.small_label = small_label

    def describe(self):
        return f"roles={self.roles} lanes={self.lanes} implicit={self.implicit}"


def _choose_fields(custom, kinds, rng, cfg, regs=None):
    """为一次执行选字段值与寄存器值。返回 (fields, regvalues)。"""
    fields, values = {}, {}
    used = set()
    pool = [x for x in (regs or POOL) if x not in cfg.implicit]
    for kind in kinds:
        f = {"base": "rs"}.get(kind, kind)
        if f in ("rs", "rt", "rd") and f not in fields:
            r = rng.choice([x for x in pool if x not in used] or pool)
            used.add(r)
            fields[f] = r
    for kind in kinds:
        if kind in ("imm", "offset", "uimm", "simm") and getattr(custom, "imm_label", False):
            fields["imm"] = 0x3408 + 4 * rng.randrange(24)     # 探测时：imm 就是一个落在代码区的地址
        elif kind in ("imm", "offset", "uimm", "simm"):
            fields["imm"] = rng.choice(IMM_EDGE) if rng.random() < 0.4 else rng.getrandbits(16)
        elif kind == "shamt":
            fields["shamt"] = rng.randrange(32)
        elif kind == "label":
            fields["imm"] = 3          # 生成时目标标签紧跟在后面
    for f in ("rs", "rt", "rd"):
        if f in fields:
            values[fields[f]] = _pick_value(rng, cfg.roles.get(f, "data"), cfg.lanes, cfg.consts)
    data_regs = [fields[f] for f in ("rs", "rt", "rd") if f in fields and cfg.roles.get(f, "data") == "data"]
    if len(set(data_regs)) >= 2 and rng.random() < 0.2:          # 制造“两个操作数相等”
        a, b = rng.sample(sorted(set(data_regs)), 2)
        values[b] = values[a]
    if "offset" in kinds and "rs" in fields:      # offset(base)：让地址落在数据区
        off = signed(fields.get("imm", 0), 16)
        if abs(off) > 0x7f00 or rng.random() < 0.3:
            fields["imm"] = rng.choice([0, 4, 8, 2, 0xfffc])
            off = signed(fields["imm"], 16)
        values[fields["rs"]] = (MEM + 4 * rng.randrange(REGION // 4) + rng.choice(cfg.lanes) - off) & MASK
    return fields, values


def _probe_once(stage, custom, kinds, rng, cfg, jump_window=False):
    m = _scratch(stage, custom, rng)
    for r in cfg.implicit:
        m.r[r] = 0x1000 + 4 * rng.randrange(64)
    fields, values = _choose_fields(custom, kinds, rng, cfg)
    for r, v in values.items():
        m.r[r] = v
    pc = 0x3400
    word = encode(custom, fields)
    try:
        m.execute_custom(custom, pc, word)
    except (Unsupported, Trap):
        return None, fields, values, m.failed_reads
    t = m.last_custom
    if jump_window and t["jump"] is not None and not 0 <= t["jump"] - (pc + 8) <= 0x60:
        return None, fields, values, t["reads"]
    return t, fields, values, t["reads"]


def _score(stage, custom, kinds, rng, cfg, n=50, jump_window=False):
    ok = 0
    behaviours = set()
    implicit = set()
    for _ in range(n):
        t, fields, values, reads = _probe_once(stage, custom, kinds, rng, cfg, jump_window)
        field_regs = set(fields.get(f) for f in ("rs", "rt", "rd") if f in fields)
        implicit |= {r for r in reads if r and r not in field_regs}
        if t is None:
            continue
        ok += 1
        behaviours.add((bool(t["writes"]), bool(t["stores"]), t["jump"] is not None, t["hilo"] is not None))
    return ok, len(behaviours), implicit


def semantic_constants(custom):
    """语义代码里出现的常数及其 ±1，作为边界值候选。"""
    src = getattr(custom, "source", "") or ""
    if not src:
        import inspect
        try:
            src = inspect.getsource(custom.func)
        except (OSError, TypeError):
            src = ""
    body = src.split(":", 1)[-1] if "def " in src else src
    values = set()
    for tok in re.findall(r"\b0[xX][0-9a-fA-F]+\b|\b\d+\b", body):
        v = int(tok, 16) if tok.lower().startswith("0x") else int(tok)
        if v in (0, 1, 2, 3, 4, 8, 16, 31, 32):
            continue
        for d in (-1, 0, 1):
            values.add((v + d) & MASK)
    return tuple(sorted(values))[:24]


def profile(stage, custom, seed=1, trials=300):
    rng = random.Random(seed)
    consts = semantic_constants(custom)
    kinds = _operand_kinds(custom.operands)
    p = Profile()
    p.reg_fields = [{"base": "rs"}.get(k, k) for k in kinds if k in ("rs", "rt", "rd", "base")]
    p.label = "label" in kinds
    p.target = "target" in kinds
    p.offset_base = "offset" in kinds and "base" in kinds
    candidates = [f for f in dict.fromkeys(p.reg_fields) if not (p.offset_base and f == "rs")]
    # 先粗探一次：有没有隐式读的寄存器、是否会跳转
    _, _, implicit = _score(stage, custom, kinds, rng, Config(consts=consts), 80)
    implicit = tuple(sorted(r for r in implicit if r not in (0,)))[:3]
    role_options = [{}]
    for f in candidates:
        role_options = [dict(o, **{f: r}) for o in role_options for r in ("data", "small", "addr")]
    configs = []
    for roles in role_options:
        for lanes in ((0, 1, 2, 3), (0, 2), (0,)):
            for imp in ((), implicit) if implicit else ((),):
                configs.append(Config(roles, lanes, imp, consts=consts))
    probe_jump = None
    best = None
    pref = {"data": 0, "small": 1, "addr": 2}
    for cfg in configs:
        ok, beh, _ = _score(stage, custom, kinds, rng, cfg, 40, jump_window=False)
        okj = ok
        if p.label or p.target or True:
            okj, beh, _ = _score(stage, custom, kinds, rng, cfg, 40, jump_window=True)
        # 优先：行为种类多 > 成功率高 > 角色更“普通” > 字节偏移更多样
        key = (beh, okj, -sum(pref[r] for r in cfg.roles.values()), len(cfg.lanes), len(cfg.implicit))
        if best is None or key > best[0]:
            best = (key, cfg)
    cfg = best[1]
    p.config = cfg
    p.roles = cfg.roles
    p.addr_fields = {f for f, r in cfg.roles.items() if r == "addr"} | ({"rs"} if p.offset_base else set())
    declared = []
    jump_votes, jump_total = {}, 0
    for _ in range(trials):
        trace, fields, values, _ = _probe_once(stage, custom, kinds, rng, cfg, jump_window=False)
        if trace is None:
            p.failures += 1
            continue
        p.samples += 1
        regs_of = {}
        for f in ("rs", "rt", "rd"):
            if f in fields:
                regs_of.setdefault(fields[f], f)
        for r in trace["reads"]:
            if r in regs_of:
                p.read_fields.add(regs_of[r])
        written = {r for r, v in trace["writes"] if r}
        for r in written:
            if r in regs_of:
                p.write_fields.add(regs_of[r])
            elif r == 31 or r in cfg.implicit:
                p.write_consts.add(r)
            else:
                p.write_any = True
        if custom.writes is not None:
            from .custom import resolve_writes
            allowed = resolve_writes(custom, fields)
            extra = written - allowed
            if extra:
                declared.append((sorted(extra), dict(fields)))
        p.loads |= bool(trace["loads"])
        p.stores |= bool(trace["stores"])
        p.hilo |= trace["hilo"] is not None
        p.annul |= trace["annul"]
        if trace["jump"] is not None:
            p.jumps = True
            for f in ("rs", "rt", "rd"):
                if f in fields and (values.get(fields[f], -1) & ~3) == (trace["jump"] & ~3):
                    jump_votes[f] = jump_votes.get(f, 0) + 1
            jump_total += 1
    if p.samples == 0:
        raise GenError(f"新指令 {custom.name}：随机试了 {trials} 组输入，语义函数都执行失败（越界、未对齐或代码出错），"
                       "请先在“预览期望”里用一个小程序检查语义")
    if declared:
        regs, fields = declared[0]
        raise GenError(f"新指令 {custom.name}：语义写了 writes 没有声明的寄存器 {['$%d' % r for r in regs]}"
                       f"（字段取值 {fields}，声明 writes=\"{custom.writes_text}\"）。请检查语义或 writes 声明")
    if jump_votes:
        f, votes = max(jump_votes.items(), key=lambda x: x[1])
        if votes >= 0.8 * jump_total:
            p.jump_from = f
    p.implicit = cfg.implicit
    return p


# ---------------------------------------------------------------- 程序构造

class Builder:
    def __init__(self, stage, custom, prof, rng, customs):
        self.stage, self.custom, self.p, self.rng = stage, custom, prof, rng
        self.customs = customs
        self.delay = stage != "P4"
        self.has_mdu = stage in ("P6", "P7")
        self.lines = []
        self.n = 0
        self.slot = 0
        self.examples = []
        self.focus = 0
        self.force = None          # 定向测试：dict(fields, values, mem, hilo)，由 quality 的分支覆盖搜索给出

    def label(self):
        self.n += 1
        return f"G{self.n}"

    def init(self):
        L = [f"    li ${BASE_REG}, 0x{MEM:x}"]
        for r in POOL + FILL:
            L.append(f"    li ${r}, 0x{self.rng.getrandbits(32):08x}")
        for r in self.p.implicit:
            L.append(f"    li ${r}, 0x{0x1000 + 4 * self.rng.randrange(64):08x}")
        for k in range(0, REGION + 0x40, 4):
            L.append(f"    li ${TMP[0]}, 0x{self.rng.getrandbits(32):08x}")
            L.append(f"    sw ${TMP[0]}, {k}(${BASE_REG})")
        if self.has_mdu and self.p.hilo:
            # 新指令会读 / 写 HI、LO 时，先放上非零值：否则“条件不成立时 HI/LO 不变”和“写成 0”分不出来
            L.append(f"    li ${TMP[0]}, 0x{self.rng.getrandbits(32):08x}")
            L.append(f"    mthi ${TMP[0]}")
            L.append(f"    li ${TMP[0]}, 0x{self.rng.getrandbits(32):08x}")
            L.append(f"    mtlo ${TMP[0]}")
        self.lines += L

    # 汇编 + 参考模型跑一遍
    def simulate(self, lines):
        text = "\n".join(lines) + "\n"
        code, listing, labels, rows = Assembler(self.customs, delay_slot=self.delay).assemble(text)
        _, finish = layout(code)
        m = Machine(self.stage, code, self.customs)
        m.trace_custom = []
        m.run(finish)
        return m

    def fillers(self, n, avoid):
        out = []
        for _ in range(n):
            d = self.rng.choice(FILL)
            a = self.rng.choice([r for r in POOL + FILL if r not in avoid and r not in self.p.implicit])
            out.append(f"    ori ${d}, ${a}, 0x{self.rng.getrandbits(16):04x}")
        return out

    def produce(self, reg, value, mode, label=None):
        """生成把 value（或标签地址）放进 reg 的指令，最后一条是真正的“生产者”。"""
        t = TMP[0]
        src = f"{label}" if label else None
        if mode == "far" or reg == 0:
            if label:
                return [f"    ori ${reg}, $0, {label}"]
            return [f"    li ${reg}, 0x{value:08x}"]
        if label:
            first = [f"    ori ${t}, $0, {label}"]
        else:
            first = [f"    li ${t}, 0x{value:08x}"]
        if mode == "alu":
            return first + [f"    add ${reg}, ${t}, $0"]
        if mode == "load":
            self.slot = (self.slot + 1) % 8
            off = REGION + 4 * self.slot
            return first + [f"    sw ${t}, {off}(${BASE_REG})", f"    lw ${reg}, {off}(${BASE_REG})"]
        if mode == "mdu":
            return first + [f"    mtlo ${t}", f"    mflo ${reg}"]
        raise ValueError(mode)

    def operand_text(self, kinds, fields, target_label):
        out = []
        for k in kinds:
            if k in ("rs", "rt", "rd"):
                out.append(f"${fields[k]}")
            elif k == "base":
                out.append(f"(${fields['rs']})")
            elif k in ("imm", "uimm", "simm"):
                out.append(target_label if getattr(self.custom, "imm_label", False) else str(fields.get("imm", 0)))
            elif k == "offset":
                out.append(str(signed(fields.get("imm", 0), 16)))
            elif k == "shamt":
                out.append(str(fields.get("shamt", 0)))
            elif k in ("label", "target"):
                out.append(target_label)
        text = ", ".join(out)
        return text.replace(", (", "(")

    def snippet(self, mode, distance, special, consumer):
        """尝试生成一个片段（可能失败，由调用者重试）。返回片段行列表与观察信息。"""
        rng, p, c = self.rng, self.p, self.custom
        kinds = _operand_kinds(c.operands)
        regs = list(POOL)
        regs = [r for r in regs if r not in p.implicit]
        if self.force:
            fields, values = dict(self.force["fields"]), dict(self.force["values"])
            special = None
        else:
            fields, values = _choose_fields(c, kinds, rng, p.config, regs)
        dst_fields = [f for f in ("rd", "rt", "rs") if f in fields and (f in p.write_fields)]
        src_fields = [f for f in ("rs", "rt", "rd") if f in fields and f in p.read_fields]
        reg_fs = [f for f in ("rs", "rt", "rd") if f in fields]
        if special == "alias" and len(reg_fs) < 2:
            special = None
        if special == "alias":
            fs = [f for f in ("rs", "rt", "rd") if f in fields]
            a, b = rng.sample(fs, 2)
            fields[b] = fields[a]
            if p.offset_base or a in p.addr_fields or b in p.addr_fields:
                pass
            values = {fields[f]: values.get(fields[f], _pick_value(rng, p.roles.get(f, "data"), p.config.lanes)) for f in fs}
            if p.offset_base and "rs" in fields:
                off = signed(fields.get("imm", 0), 16)
                values[fields["rs"]] = (MEM + 4 * rng.randrange(REGION // 4) - off) & MASK
        elif special == "zero" and fields:
            f = rng.choice(dst_fields or [f for f in ("rs", "rt", "rd") if f in fields] or [None])
            if f and not (f in p.addr_fields):
                fields[f] = 0
                values.pop(0, None)
        elif special == "r31" and fields:
            f = rng.choice(dst_fields or src_fields or [f for f in ("rs", "rt", "rd") if f in fields] or [None])
            if f:
                old = fields[f]
                fields[f] = 31
                if old in values:
                    values[31] = values.pop(old)
        # 目标由数据算出的跳转（既不是寄存器值、也不是标签）：先用参考模型快速试一下，目标落不进后面的落脚点就换一组数
        if p.jumps and not p.jump_from and not (p.label or p.target) and not getattr(c, "imm_label", False):
            probe = _scratch(self.stage, c, rng)
            for f, r in ((f, fields[f]) for f in ("rs", "rt", "rd") if f in fields):
                if r in values:
                    probe.r[r] = values[r]
            for r in p.implicit:
                probe.r[r] = 0x1000
            try:
                probe.execute_custom(c, 0x3400, encode(c, fields))
            except (Unsupported, Trap):
                raise ValueError("快速试跳失败")
            jt = probe.last_custom["jump"]
            if jt is not None and not 0 <= jt - (0x3400 + 8) <= 0x58:
                raise ValueError("跳转目标不在落脚点范围")
        target = self.label()
        jump_label = target if (p.jumps and p.jump_from) else None
        poke = []
        if self.force:
            for addr, word in sorted(self.force.get("mem", {}).items()):
                if MEM <= addr < MEM + REGION + 4:
                    poke += [f"    li ${TMP[1]}, 0x{word & MASK:08x}", f"    sw ${TMP[1]}, {addr - MEM}(${BASE_REG})"]
            if self.has_mdu and self.force.get("hilo"):
                hi, lo = self.force["hilo"]
                poke += [f"    li ${TMP[1]}, 0x{hi & MASK:08x}", f"    mthi ${TMP[1]}", f"    li ${TMP[1]}, 0x{lo & MASK:08x}", f"    mtlo ${TMP[1]}"]
        elif p.loads and rng.random() < 0.6:
            addr = None
            if p.offset_base and "rs" in fields:
                addr = (values.get(fields["rs"], 0) + signed(fields.get("imm", 0), 16)) & MASK
            else:
                for f in p.addr_fields:
                    if f in fields:
                        addr = values.get(fields[f])
            if addr is not None and MEM <= addr < MEM + REGION + 4:
                others = [v for r, v in values.items() if r != fields.get("rs")]
                choice = rng.random()
                if others and choice < 0.4:
                    v = rng.choice(others) + rng.choice([0, 0, 1, -1])
                elif p.config.consts and choice < 0.7:
                    v = rng.choice(p.config.consts)
                else:
                    v = rng.choice(EDGE)
                poke = [f"    li ${TMP[1]}, 0x{v & MASK:08x}", f"    sw ${TMP[1]}, {(addr & ~3) - MEM}(${BASE_REG})"]
        # 1. 源操作数：除最近的那个外都提前很远放好
        order = [f for f in ("rs", "rt", "rd") if f in fields]
        rng.shuffle(order)
        near = order[-1] if order else None
        L = list(poke)
        done = set()
        for f in order:
            r = fields[f]
            if r in done or r == 0:
                continue
            done.add(r)
            lab = jump_label if f == p.jump_from else None
            if f != near:
                L += self.produce(r, values.get(r, 0), "far", lab)
        if near and fields[near] != 0 and fields[near] not in (done - {fields[near]}):
            r = fields[near]
            lab = jump_label if near == p.jump_from else None
            m = mode if mode in ("alu", "load", "mdu") else "far"
            if m == "mdu" and not self.has_mdu:
                m = "alu"
            if m == "far":
                L += self.produce(r, values.get(r, 0), "far", lab)
                L += self.fillers(3 if mode == "far" else 0, set(fields.values()))
            else:
                L += self.produce(r, values.get(r, 0), m, lab)
                L += self.fillers(distance or 0, set(fields.values()))
        ins = f"    {c.name} {self.operand_text(kinds, fields, target)}".rstrip()
        obs = rng.choice(OBS)
        after = []
        if special == "slot" and self.delay and not p.jumps:
            skip = self.label()
            taken = distance == 1
            L.append(f"    beq $0, ${'0' if taken else BASE_REG}, {skip}")
            L.append(ins)
            L.append(f"    ori ${obs}, $0, 0x7001")
            L.append(f"{skip}:")
            L.append(f"{target}:")
        elif p.jumps or p.label or p.target:
            L.append(ins)
            L.append(f"    ori ${obs}, $0, 0x{rng.getrandbits(12):03x}")      # 延迟槽（P4 中只是顺序执行）
            L.append(f"    ori ${OBS[(OBS.index(obs) + 1) % 4]}, $0, 0x7bad")  # 跳转时应被跳过
            L.append(f"{target}:")
            if p.jumps and not p.jump_from:
                L += [f"    ori ${obs}, $0, {i}" for i in range(1, 25)]         # 目标由数据算出：放一段落脚点
        else:
            L.append(ins)
            L.append(f"{target}:")
        return L, dict(fields=fields, values=values, consumer=consumer, obs=obs)

    def observe(self, trace, consumer):
        out = []
        written = [r for r, v in trace["writes"] if r]
        rng = self.rng
        for i, r in enumerate(dict.fromkeys(written)):
            o = OBS[i % 4]
            if consumer == "use_sw" or (consumer is None and i % 3 == 1):
                out.append(f"    sw ${r}, {REGION + 0x40 + 4 * rng.randrange(8)}(${BASE_REG})")
            elif consumer == "use_beq" or (consumer is None and i % 3 == 2):
                skip = self.label()
                out += [f"    beq ${r}, $0, {skip}", f"    ori ${o}, $0, 0x11", f"    ori ${o}, $0, 0x22", f"{skip}:"]
            else:
                out.append(f"    add ${o}, ${r}, $0")
            out.append(f"    sw ${r}, {REGION + 0x60 + 4 * rng.randrange(8)}(${BASE_REG})")
        for addr, size, value in trace["stores"]:
            a = (addr & ~3) - MEM
            if -32768 <= a < 32768:
                out.append(f"    lw ${OBS[0]}, {a}(${BASE_REG})")
        # 会写 HI/LO 的指令：这一次没写也要读出来看，否则“该不写却写了”的错误发现不了
        if self.has_mdu and (trace["hilo"] is not None or self.p.hilo):
            out += [f"    mfhi ${OBS[1]}", f"    mflo ${OBS[2]}"]
        return out

    def add_snippet(self, mode, distance, special, consumer, tries=40):
        if self.p.jumps and not self.p.jump_from and not (self.p.label or self.p.target) and not getattr(self.custom, "imm_label", False):
            tries = max(tries, 400)           # 这类题每次尝试很便宜，多试几次
        if self.force:
            tries = min(tries, 3)             # 定向测试的输入是固定的，多试也一样
        for _ in range(tries):
            try:
                L, info = self.snippet(mode, distance, special, consumer)
            except (KeyError, IndexError, ValueError):
                continue
            try:
                m = self.simulate(self.lines + L)
            except (Unsupported, AsmError, Trap, ValueError):
                continue
            if not m.trace_custom or len(m.trace_custom) <= self.focus:
                continue
            trace = m.trace_custom[-1]
            tail = self.observe(trace, consumer)
            written = {r for r, v in trace["writes"]}
            if BASE_REG in written or written & set(TMP):
                tail.append(f"    li ${BASE_REG}, 0x{MEM:x}")
            for r in self.p.implicit:
                if r in written and not (r in self.p.write_consts):
                    tail.append(f"    li ${r}, 0x{0x1000 + 4 * self.rng.randrange(64):08x}")
            trial = self.lines + L + tail
            try:
                m2 = self.simulate(trial)
            except (Unsupported, AsmError, Trap, ValueError):
                continue
            self.lines = trial
            self.focus = len(m2.trace_custom)
            self.examples.append(trace)
            return True
        return False

    def record_example(self, trace, info):
        if len(self.examples) >= 12:
            return
        regs_in = {}
        for r in dict.fromkeys(trace["reads"]):
            regs_in[r] = None
        self.examples.append(trace)


def _example_text(custom, trace, before_regs):
    f = trace["fields"]
    parts = []
    for name in ("rs", "rt", "rd"):
        if name in f and name in [k if k != "base" else "rs" for k in _operand_kinds(custom.operands)]:
            pass
    ins = []
    kinds = _operand_kinds(custom.operands)
    for k in kinds:
        if k in ("rs", "rt", "rd"):
            ins.append(f"${f.get(k, 0)}")
        elif k == "base":
            ins.append(f"(${f.get('rs', 0)})")
        elif k in ("imm", "uimm", "simm", "offset"):
            v = f.get("imm", 0)
            ins.append(str(signed(v, 16)) if k == "offset" else f"0x{v:04x}")
        elif k == "shamt":
            ins.append(str(f.get("shamt", 0)))
        elif k in ("label", "target"):
            ins.append("目标")
    text = (custom.name + " " + ", ".join(ins)).replace(", (", "(")
    reads = [f"${r}=0x{before_regs.get(r, 0):08x}" for r in dict.fromkeys(trace["reads"]) if r]
    outs = [f"${r}←0x{v:08x}" for r, v in trace["writes"] if r]
    outs += [f"mem[0x{a:04x}]←0x{v & ((1 << (8 * s)) - 1):0{2 * s}x}（{s} 字节）" for a, s, v in trace["stores"]]
    if trace["hilo"] is not None:
        outs.append(f"HI←0x{trace['hilo'][0]:08x} LO←0x{trace['hilo'][1]:08x}")
    if trace["jump"] is not None:
        outs.append("跳转")
    if not outs:
        outs.append("无写入")
    return f"{text}　　{'，'.join(reads) or '（不读寄存器）'}　→　{'，'.join(outs)}"


def generate(stage, customs, name=None, seed=2026, points=24):
    """为 customs 中名为 name（默认第一条）的新指令生成测试。返回 (programs, report)。"""
    if not customs:
        raise GenError("请先在“新指令声明”里写好要测试的指令")
    custom = next((c for c in customs if c.name == name), customs[0]) if name else customs[0]
    prof = profile(stage, custom, seed)
    programs = []
    examples = []
    rng0 = random.Random(seed)
    hazard_programs = None
    if stage in hazard.STAGE_SET:
        hazard_programs, _ = hazard.generate(stage, seed=seed, points=points)
    for k, (mode, distance, title, count) in enumerate(TEMPLATE[:points]):
        b = Builder(stage, custom, prof, random.Random(rng0.getrandbits(32) ^ k), customs)
        if mode == "regress" and hazard_programs:
            b.lines += [l for l in hazard_programs[k % len(hazard_programs)][1].splitlines()]
            # 语义里固定读写的寄存器（如栈顶 $29）也要先赋合法值，和其他测试点一致
            for r in prof.implicit:
                b.lines.append(f"    li ${r}, 0x{0x1000 + 4 * b.rng.randrange(64):08x}")
        else:
            b.init()
        made = 0
        for i in range(count):
            m, d, special, consumer = mode, distance, None, None
            if mode in ("alias", "zero", "r31"):
                special = mode
                m, d = b.rng.choice(["far", "alu", "load"]), b.rng.randrange(2)
            elif mode in ("use_sw", "use_beq"):
                consumer = mode
                m, d = "alu", 0
            elif mode == "slot":
                special = "slot"
                m = "far"
            elif mode in ("mix", "regress"):
                m = b.rng.choice(["far", "alu", "load", "mdu"])
                d = b.rng.randrange(4)
            if b.add_snippet(m, d, special, consumer):
                made += 1
        if made == 0:
            for i in range(count):
                if b.add_snippet(b.rng.choice(["far", "alu", "load"]), b.rng.randrange(4), None, None):
                    made += 1
        if made == 0:
            raise GenError(f"第 {k + 1} 个测试点生成失败：语义函数在这些输入下总是执行失败")
        # 给样例找寄存器初值：重新跑一遍，记录每次执行前的寄存器
        final = b.simulate(b.lines)
        if len(examples) < 8 and mode == "far":
            examples += _examples_from(b, final)
        programs.append((f"{k + 1:02d} {title}", "\n".join(b.lines) + "\n", made))
    report = dict(profile=prof.summary(custom), examples=examples[:8],
                  points=[dict(name=n, snippets=m) for n, _, m in programs])
    return [(n, a) for n, a, _ in programs], report


def _examples_from(builder, machine):
    """为样例补上执行前的源寄存器值：用逐条执行的方式重放。"""
    texts = []
    code, listing, labels, rows = Assembler(builder.customs, delay_slot=builder.delay).assemble("\n".join(builder.lines) + "\n")
    _, finish = layout(code)
    m = Machine(builder.stage, code, builder.customs)
    m.trace_custom = []
    snapshots = []
    original = m.execute_custom

    def wrapped(custom, pc, ins):
        snapshots.append(list(m.r))
        return original(custom, pc, ins)
    m.execute_custom = wrapped
    m.run(finish)
    for trace, regs in zip(m.trace_custom, snapshots):
        texts.append(_example_text(builder.custom, trace, dict(enumerate(regs))))
        if len(texts) >= 3:
            break
    return texts
