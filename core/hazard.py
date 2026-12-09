"""冒险矩阵测试生成器：生产者 × 消费者 × 距离(0–3)，全部组合各出现一次。

只生成汇编；期望结果由参考模型（core/isa_sim.py）算出，因此换随机种子即可得到新的一套。
生成器内部维护一份“影子寄存器”，只用于保证地址合法、除数非零、P7 不触发溢出等前提。
"""
from __future__ import annotations

import random

MASK = 0xffffffff
POOL = list(range(1, 17))          # 生产者 / 消费者用的寄存器
FILL = [17, 18, 19, 20, 21]        # 填充指令的目的寄存器
OBS = [22, 23, 24, 25]             # 观察用
TMP = 26
BASE_REG = 28                      # 内存基址，固定 0x200
MEM = 0x200

P5_PRODUCERS = ["add", "sub", "ori", "lui", "lw", "jal"]
P6_PRODUCERS = ["add", "sub", "and", "or", "slt", "sltu", "addi", "andi", "ori", "lui", "lw", "lb", "lh",
                "mfhi", "mflo", "jal"]
P5_CONSUMERS = ["add.rs", "add.rt", "sub.rt", "ori.rs", "lw.base", "sw.base", "sw.rt", "beq.rs", "beq.rt", "jr"]
P6_CONSUMERS = ["add.rs", "add.rt", "slt.rt", "andi.rs", "lw.base", "sw.base", "sw.rt", "sb.rt", "sh.rt",
                "beq.rs", "bne.rt", "jr", "mult.rs", "div.rt", "mthi.rs", "mtlo.rs"]
STAGE_SET = {
    "P5": dict(producers=P5_PRODUCERS, consumers=P5_CONSUMERS),
    "P6": dict(producers=P6_PRODUCERS, consumers=P6_CONSUMERS),
    "P7": dict(producers=P6_PRODUCERS + ["mfc0"], consumers=P6_CONSUMERS + ["mtc0.rt"]),
}


def s32(x):
    x &= MASK
    return x - (1 << 32) if x >> 31 else x


def fits(v):
    return -(1 << 31) <= v < (1 << 31)


class Gen:
    def __init__(self, stage, seed):
        self.stage = stage
        self.p7 = stage == "P7"
        self.rng = random.Random(seed)
        self.lines = []
        self.regs = {r: 0 for r in range(32)}
        self.mem = {}
        self.n = 0
        self.hi = self.lo = 0

    def emit(self, text):
        self.lines.append("    " + text)

    def put_label(self, name):
        self.lines.append(name + ":")

    def label(self):
        self.n += 1
        return f"L{self.n}"

    def value(self):
        r = self.rng
        return r.choice([r.getrandbits(16), r.getrandbits(28), -r.getrandbits(20), 0, 1, -1, r.getrandbits(32)]) & MASK

    def li(self, reg, value):
        self.emit(f"li ${reg}, 0x{value & MASK:08x}")
        self.regs[reg] = value & MASK

    def init(self):
        self.li(BASE_REG, MEM)
        for r in POOL + FILL:
            self.li(r, self.value())
        for k in range(8):
            self.li(TMP, self.value())
            self.emit(f"sw ${TMP}, {4 * k}(${BASE_REG})")
            self.mem[4 * k] = self.regs[TMP]

    def fillers(self, n, avoid):
        """n 条与 avoid 无关的指令，把生产者与消费者拉开距离。"""
        for _ in range(n):
            dst = self.rng.choice(FILL)
            a = self.rng.choice([r for r in POOL + FILL if r not in avoid])
            imm = self.rng.getrandbits(16)
            self.emit(f"ori ${dst}, ${a}, 0x{imm:04x}")
            self.regs[dst] = self.regs[a] | imm

    def pick(self, exclude=()):
        return self.rng.choice([r for r in POOL if r not in exclude])

    # ------------------------------------------------ 生产者
    def produce(self, name, dst, want=None):
        """生成一条写 dst 的生产者指令（以及它需要的准备指令，准备指令放在前面足够远处无所谓）。
        want: None 任意值；('addr', 地址)；('label', 标签) —— 消费者需要的精确值。"""
        r = self.rng
        if want and want[0] == "label" and name not in ("ori", "lw"):
            name = r.choice(["ori", "lw"])
        if want and want[0] == "addr" and name not in ("ori", "addi", "add", "lw"):
            name = r.choice([x for x in ("ori", "addi", "add", "lw") if x in STAGE_SET[self.stage]["producers"]])
        a, b = self.pick([dst]), self.pick([dst])
        if want and want[0] == "addr":
            addr = want[1]
            if name == "ori":
                self.emit(f"ori ${dst}, $0, 0x{addr:04x}")
            elif name == "addi":
                self.li(a, addr - 12)
                self.emit(f"addi ${dst}, ${a}, 12")
            elif name == "add":
                self.li(a, addr - 0x40); self.li(b, 0x40)
                self.emit(f"add ${dst}, ${a}, ${b}")
            else:
                self.li(TMP, addr); self.emit(f"sw ${TMP}, 28(${BASE_REG})"); self.mem[28] = addr
                self.emit(f"lw ${dst}, 28(${BASE_REG})")
            self.regs[dst] = addr
            return name
        if want and want[0] == "label":
            if name == "ori":
                self.emit(f"ori ${dst}, $0, {want[1]}")
            else:
                self.emit(f"ori ${TMP}, $0, {want[1]}")
                self.emit(f"sw ${TMP}, 28(${BASE_REG})")
                self.emit(f"lw ${dst}, 28(${BASE_REG})")
            self.regs[dst] = 0x3000   # 实际是代码地址（0x3000 附近），只用于溢出/除零判断
            return name
        va, vb = self.regs[a], self.regs[b]
        if name in ("add", "sub"):
            full = s32(va) + s32(vb) if name == "add" else s32(va) - s32(vb)
            if self.p7 and not fits(full):
                self.li(b, r.getrandbits(12)); vb = self.regs[b]
                full = s32(va) + s32(vb) if name == "add" else s32(va) - s32(vb)
                if not fits(full):
                    self.li(a, r.getrandbits(12)); va = self.regs[a]
                    full = s32(va) + s32(vb) if name == "add" else s32(va) - s32(vb)
            self.emit(f"{name} ${dst}, ${a}, ${b}"); v = full
        elif name in ("and", "or"):
            self.emit(f"{name} ${dst}, ${a}, ${b}"); v = va & vb if name == "and" else va | vb
        elif name == "slt":
            self.emit(f"slt ${dst}, ${a}, ${b}"); v = int(s32(va) < s32(vb))
        elif name == "sltu":
            self.emit(f"sltu ${dst}, ${a}, ${b}"); v = int(va < vb)
        elif name == "addi":
            imm = r.randrange(-32768, 32768)
            if self.p7 and not fits(s32(va) + imm):
                imm = -imm if fits(s32(va) - imm) else 0
            self.emit(f"addi ${dst}, ${a}, {imm}"); v = s32(va) + imm
        elif name in ("andi", "ori"):
            imm = r.getrandbits(16)
            self.emit(f"{name} ${dst}, ${a}, 0x{imm:04x}"); v = va & imm if name == "andi" else va | imm
        elif name == "lui":
            imm = r.getrandbits(16); self.emit(f"lui ${dst}, 0x{imm:04x}"); v = imm << 16
        elif name in ("lw", "lh", "lb"):
            size = {"lw": 4, "lh": 2, "lb": 1}[name]
            off = r.randrange(0, 28 // size) * size
            word = self.mem.get(off & ~3, 0)
            part = (word >> (8 * (off & 3))) & ((1 << (8 * size)) - 1)
            v = part if size == 4 else (part - (1 << (8 * size)) if part >> (8 * size - 1) else part)
            self.emit(f"{name} ${dst}, {off}(${BASE_REG})")
        elif name in ("mfhi", "mflo"):
            if r.random() < 0.5:
                self.emit(f"mult ${a}, ${b}")
                p = s32(va) * s32(vb); self.hi, self.lo = (p >> 32) & MASK, p & MASK
            else:
                self.emit(f"{'mthi' if name == 'mfhi' else 'mtlo'} ${a}")
                if name == "mfhi": self.hi = va
                else: self.lo = va
            self.emit(f"{name} ${dst}"); v = self.hi if name == "mfhi" else self.lo
        elif name == "mfc0":
            val = r.getrandbits(30) & ~3
            self.li(TMP, val); self.emit(f"mtc0 ${TMP}, $14")
            self.emit(f"mfc0 ${dst}, $14"); v = val
        else:
            raise ValueError(name)
        self.regs[dst] = v & MASK
        return name

    # ------------------------------------------------ 一组 (生产者, 消费者, 距离)
    def case(self, producer, consumer, distance):
        r = self.rng
        cname, _, operand = consumer.partition(".")
        end = self.label()
        obs = r.choice(OBS)
        if producer == "jal":
            # jal 写 $31：消费者读 $31
            func, after = self.label(), self.label()
            self.emit(f"jal {func}")
            self.emit("nop")
            self.emit(f"beq $0, $0, {after}")
            self.emit("nop")
            self.put_label(func)
            self.fillers(distance, [31])
            if cname == "jr":
                self.emit("jr $31")
                self.emit("nop")
            else:
                # 用 $31 做普通运算 / 存储，再返回
                if cname in ("sw", "sb", "sh") and operand == "rt":
                    self.emit(f"{cname} $31, {64 + 4 * r.randrange(0, 8)}(${BASE_REG})")
                elif cname in ("beq", "bne"):
                    self.emit(f"{cname} $31, $0, {end}")
                    self.emit(f"ori ${obs}, $0, 0x11")
                    self.emit(f"ori ${obs}, $0, 0x22")
                    self.put_label(end)
                else:
                    self.emit(f"or ${obs}, $31, $0" if self.stage != "P5" else f"add ${obs}, $31, $0")
                self.emit("jr $31")
                self.emit("nop")
            self.put_label(after)
            return
        dst = self.pick()
        if cname == "jr":
            target = self.label()
            self.produce(producer, dst, ("label", target))
            self.fillers(distance, [dst])
            self.emit(f"jr ${dst}")
            self.emit("nop")
            self.emit(f"ori ${obs}, $0, 0xbad")        # 必须被跳过
            self.put_label(target)
            return
        if operand == "base":
            addr = MEM + 32 + 4 * r.randrange(0, 8)
            self.produce(producer, dst, ("addr", addr))
            self.fillers(distance, [dst])
            if cname == "lw":
                self.emit(f"lw ${obs}, 0(${dst})")
            else:
                self.emit(f"sw ${self.pick([dst])}, 0(${dst})")
            return
        self.produce(producer, dst)
        self.fillers(distance, [dst])
        other = self.pick([dst])
        if cname in ("add", "sub", "slt"):
            a, b = (dst, other) if operand == "rs" else (other, dst)
            if self.p7 and cname in ("add", "sub"):
                full = s32(self.regs[a]) + s32(self.regs[b]) if cname == "add" else s32(self.regs[a]) - s32(self.regs[b])
                if not fits(full):
                    cname = "slt"   # 避免 Ov 异常
            self.emit(f"{cname} ${obs}, ${a}, ${b}")
        elif cname in ("ori", "andi"):
            self.emit(f"{cname} ${obs}, ${dst}, 0x{r.getrandbits(16):04x}")
        elif cname == "sw":
            self.emit(f"sw ${dst}, {64 + 4 * r.randrange(0, 8)}(${BASE_REG})")
        elif cname == "sb":
            self.emit(f"sb ${dst}, {96 + r.randrange(0, 4)}(${BASE_REG})")
        elif cname == "sh":
            self.emit(f"sh ${dst}, {100 + 2 * r.randrange(0, 2)}(${BASE_REG})")
        elif cname in ("beq", "bne"):
            a, b = (dst, other) if operand == "rs" else (other, dst)
            self.emit(f"{cname} ${a}, ${b}, {end}")
            self.emit(f"ori ${obs}, $0, 0x{r.getrandbits(12):03x}")   # 延迟槽
            self.emit(f"ori ${obs}, ${obs}, 0x7000")                     # 不跳转时才执行
            self.put_label(end)
        elif cname in ("mult", "div"):
            a, b = (dst, other) if operand == "rs" else (other, dst)
            if cname == "div" and not self.regs[b]:
                cname = "mult"
            self.emit(f"{cname} ${a}, ${b}")
            self.emit(f"mflo ${obs}")
            self.emit(f"mfhi ${obs}")
        elif cname in ("mthi", "mtlo"):
            self.emit(f"{cname} ${dst}")
            self.emit(f"{'mfhi' if cname == 'mthi' else 'mflo'} ${obs}")
        elif cname == "mtc0":
            self.emit(f"mtc0 ${dst}, $14")
            self.emit(f"mfc0 ${obs}, $14")
        self.emit(f"sw ${obs}, {128 + 4 * r.randrange(0, 8)}(${BASE_REG})")


def generate(stage, seed=2026, points=24):
    """返回 ([(名称, 汇编)], 组合总数)。所有点合起来恰好覆盖完整矩阵一次。"""
    spec = STAGE_SET[stage]
    combos = [(p, c, d) for p in spec["producers"] for c in spec["consumers"] for d in range(4)]
    random.Random(seed).shuffle(combos)
    chunks = [combos[i::points] for i in range(points)]
    programs = []
    for index, chunk in enumerate(chunks, 1):
        g = Gen(stage, seed * 1000 + index)
        g.init()
        for p, c, d in chunk:
            g.lines.append(f"# {p} -> {c}，距离 {d}")
            g.case(p, c, d)
        programs.append((f"冒险矩阵 {index:02d}", "\n".join(g.lines) + "\n"))
    return programs, len(combos)
