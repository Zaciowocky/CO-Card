"""自定义测试的指令级参考模型（P4 无延迟槽；P5/P6 有延迟槽；P7 另有 CP0 与异常）。

新指令的语义由用户用 Python 描述，见 core/custom.py 的模板。
"""
from __future__ import annotations

from .asm import BASE

MASK = 0xffffffff


class Unsupported(ValueError):
    """测试程序本身有问题（未对齐、越界、读 Timer 计数等无法预测的行为）。"""


class Trap(Exception):
    def __init__(self, code):
        self.code = code


def signed(x, bits=32):
    x &= (1 << bits) - 1
    return x - (1 << bits) if x >> (bits - 1) else x


def u32(x):
    return x & MASK


def ones(x):
    return bin(x & MASK).count("1")


def clz(x):
    return 32 - (x & MASK).bit_length()


def ctz(x):
    x &= MASK
    return 32 if not x else (x & -x).bit_length() - 1


def bits(x, hi, lo=None):
    """Verilog 的 x[hi:lo]；只给 hi 时取单个位 x[hi]。"""
    if lo is None:
        lo = hi
    return (x >> lo) & ((1 << (hi - lo + 1)) - 1)


def sext(x, width):
    """把 width 位的 x 符号扩展成 32 位（结果按 32 位无符号表示）。"""
    return signed(x, width) & MASK


def zext(x, width):
    return x & ((1 << width) - 1)


def cat(*parts):
    """Verilog 的拼接：cat(a, 16, b, 16) 相当于 {a[15:0], b[15:0]}。"""
    if len(parts) % 2:
        raise ValueError("cat 的参数应成对出现：值, 位宽, 值, 位宽, ...")
    value = 0
    for i in range(0, len(parts), 2):
        v, w = parts[i], parts[i + 1]
        value = (value << w) | (v & ((1 << w) - 1))
    return value & MASK


import threading as _threading
_active = _threading.local()


class _RegView:
    """语义函数里用 R[rs] 读通用寄存器（读到的是本条指令执行前的值）。"""

    def __getitem__(self, index):
        cpu = getattr(_active, "cpu", None)
        if cpu is None:
            raise RuntimeError("R[...] 只能在新指令的语义函数里使用")
        return cpu.reg(index)

    def __setitem__(self, index, value):
        cpu = getattr(_active, "cpu", None)
        if cpu is None:
            raise RuntimeError("R[...] 只能在新指令的语义函数里使用")
        cpu.set_reg(index, value)


R = _RegView()
HELPERS = dict(signed=signed, u32=u32, ones=ones, clz=clz, ctz=ctz, MASK=MASK, bits=bits, sext=sext, zext=zext,
               cat=cat, R=R)


class CPU:
    """传给新指令语义函数的对象。所有写操作先缓存，指令无异常完成后才生效。"""

    def __init__(self, machine, pc):
        self._m = machine
        self.pc = pc
        self._regs = []
        self._stores = []
        self._jump = None
        self._annul = False
        self._hilo = None
        self._reads = []
        self._loads = []

    # 读
    @property
    def r(self):
        return list(self._m.r)

    def reg(self, index):
        index &= 31
        self._reads.append(index)
        return self._m.r[index]

    @property
    def hi(self):
        return self._m.hi

    @property
    def lo(self):
        return self._m.lo

    def load(self, addr, size=4, sign=False):
        self._loads.append((addr & MASK, size))
        value = self._m.load(addr & MASK, size)
        return signed(value, 8 * size) & MASK if sign and size < 4 else value

    # 写
    def set_reg(self, index, value):
        self._regs.append((index & 31, value & MASK))

    write_reg = set_reg

    def set_hilo(self, hi, lo):
        self._hilo = (hi & MASK, lo & MASK)

    def store(self, addr, size, value):
        self._m.check_store(addr & MASK, size)
        self._stores.append((addr & MASK, size, value))

    def jump(self, target):
        self._jump = target & MASK

    branch = jump

    def link(self, reg=31):
        self.set_reg(reg, self.pc + (4 if not self._m.delay_slot else 8))

    def annul(self):
        """likely 类分支：不执行延迟槽。"""
        self._annul = True

    def exception(self, code):
        if not self._m.p7:
            raise Unsupported("只有 P7 支持 cpu.exception")
        raise Trap(code)


class Machine:
    def __init__(self, stage, code, customs=(), max_steps=200000, irqs=()):
        """irqs：外部中断注入点（P7）。宏观 PC 第一次到达某个注入点时中断线拉高，
        直到处理程序写 0x7f20 确认才撤销；与 p7/protocol/port_capture_tb.v 的注入协议一致。"""
        self.stage = stage
        self.irqs = [int(x) for x in irqs] if stage == "P7" else []
        self.irq_fired = []          # 按触发先后记录的注入点下标
        self.irq_active = False
        self.first_visit = {}        # pc → 第一次执行到它的先后序号（随机对拍挑中断注入点用）
        self.code = code
        self.customs = list(customs)
        self.delay_slot = stage != "P4"
        self.p7 = stage == "P7"
        self.max_steps = max_steps
        self.r = [0] * 32
        self.hi = self.lo = 0
        self.mem = bytearray(0x3000)
        self.cp0 = {12: 0, 13: 0, 14: 0}
        self.timers = {}
        self.grf, self.dm, self.ints = [], [], []
        self.exceptions = []
        self.seq = []
        self.last_custom = None
        self.trace_custom = None
        self.steps = self.mdu = 0
        self.custom_hits = {}

    # ---------------------------------------------------------- 存储
    def _region_ok(self, addr, size):
        end = addr + size
        return (end <= 0x3000) or (self.p7 and (0x7f00 <= addr and end <= 0x7f0c or 0x7f10 <= addr and end <= 0x7f1c
                                                 or 0x7f20 <= addr and end <= 0x7f24))

    def load(self, addr, size):
        if size > 1 and addr % size:
            if self.p7:
                raise Trap(4)
            raise Unsupported(f"未对齐的读：地址 0x{addr:08x}，宽度 {size}")
        if not self._region_ok(addr, size):
            if self.p7:
                raise Trap(4)
            raise Unsupported(f"读地址 0x{addr:08x} 超出 DM 范围（0x0000–0x2fff）")
        if addr >= 0x7f00:
            if size != 4:
                raise Trap(4)
            if addr & 15 == 8:
                raise Unsupported("程序读取了 Timer 的 Count，它与时钟周期有关，参考模型无法预测")
            if addr >= 0x7f20:
                return 0
            return self.timers.get(addr, 0)
        return int.from_bytes(self.mem[addr:addr + size], "little")

    def check_store(self, addr, size):
        if size > 1 and addr % size:
            if self.p7:
                raise Trap(5)
            raise Unsupported(f"未对齐的写：地址 0x{addr:08x}，宽度 {size}")
        if not self._region_ok(addr, size):
            if self.p7:
                raise Trap(5)
            raise Unsupported(f"写地址 0x{addr:08x} 超出 DM 范围（0x0000–0x2fff）")
        if 0x7f00 <= addr < 0x7f1c and (size != 4 or addr & 15 == 8):
            raise Trap(5)

    def do_store(self, pc, addr, size, value):
        lane = addr & 3
        bits = (value & ((1 << (8 * size)) - 1)) << (8 * lane)
        vmask = ((1 << (8 * size)) - 1) << (8 * lane)
        byteen = ((1 << size) - 1) << lane
        if addr < 0x3000:
            self.mem[addr:addr + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
            merged = int.from_bytes(self.mem[addr & ~3:(addr & ~3) + 4], "little")
            self.dm.append(dict(pc=f"{pc:08x}", address=f"{addr:08x}", aligned_address=f"{addr & ~3:08x}",
                                byteen=byteen, value_mask=f"{vmask:08x}", write_bits=f"{bits:08x}",
                                merged_word=f"{merged:08x}"))
            self.seq.append((len(self.seq), f"@{pc:08x}: *{addr & ~3:08x} <= {merged:08x}"))
        elif addr >= 0x7f20:
            self.ints.append(dict(pc=f"{pc:08x}", address=f"{addr:08x}", byteen=byteen))
            self.irq_active = False
        else:
            value &= MASK
            if addr & 15 == 0:
                value &= 15
                if value & 8 and value & 1:
                    raise Unsupported("程序打开了 Timer 中断，触发时刻与周期有关，参考模型无法预测")
            self.timers[addr] = value

    def set_reg(self, pc, index, value):
        if index:
            self.r[index] = value & MASK
            self.grf.append((pc, index, value & MASK))
            self.seq.append((len(self.seq), f"@{pc:08x}: ${index} <= {value & MASK:08x}"))

    # ---------------------------------------------------------- 执行
    def fetch(self, pc):
        if pc & 3 or not 0x3000 <= pc <= 0x6ffc:
            if self.p7:
                raise Trap(4)
            raise Unsupported(f"取指地址 0x{pc:08x} 无效")
        if pc not in self.code:
            raise Unsupported(f"程序执行到了 0x{pc:08x}，那里没有指令（跳出了程序？）")
        return self.code[pc]

    def trap(self, pc, code, bd):
        if self.cp0[12] & 2:
            raise Unsupported(f"异常处理程序内部又发生了异常（ExcCode={code}，PC=0x{pc:08x}）")
        self.cp0[12] |= 2
        self.cp0[13] = (self.cp0[13] & 0x0000fc00) | (int(bd) << 31) | (code << 2)
        self.cp0[14] = (pc - 4 if bd else pc) & MASK
        self.exceptions.append(dict(victim_pc=f"{pc:08x}", epc=f"{self.cp0[14]:08x}", bd=int(bd), code=code))
        if 0x4180 not in self.code:
            raise Unsupported("发生了异常，但程序没有 .ktext 0x4180 异常处理程序")
        return 0x4180

    def run(self, finish_pc):
        pc, pending = 0x3000, None
        for _ in range(self.max_steps):
            bd = pending is not None
            next_target, pending = pending, None
            self.steps += 1
            if pc not in self.first_visit:
                self.first_visit[pc] = len(self.first_visit)
            if self.irqs:
                for i, t in enumerate(self.irqs):
                    if pc == t and i not in self.irq_fired:
                        self.irq_fired.append(i)
                        self.irq_active = True
                self.cp0[13] = (self.cp0[13] & ~0xfc00) | (0x1000 if self.irq_active else 0)
                sr = self.cp0[12]
                if self.irq_active and sr & 1 and not sr & 2 and sr & 0x1000:
                    pc = self.trap(pc, 0, bd)       # 受害指令不执行，EPC 指向它（延迟槽里则指向跳转）
                    continue
            try:
                word = self.fetch(pc)
                target, direct, annul = self.execute(pc, word)
            except Trap as trap:
                pc = self.trap(pc, trap.code, bd)
                continue
            if pc == finish_pc:
                return
            if direct is not None:
                pc = direct
            elif not self.delay_slot:
                pc = target if target is not None else (pc + 4) & MASK
            else:
                if target is not None and bd:
                    raise Unsupported(f"0x{pc:08x}：跳转指令位于另一条跳转的延迟槽里")
                if annul:
                    # likely 类：条件不成立时丢弃延迟槽；若同时给了跳转目标（取消槽的跳转），直接跳过去
                    pc = target if target is not None else (pc + 8) & MASK
                else:
                    pc = next_target if bd else (pc + 4) & MASK
                    pending = target
        raise Unsupported(f"程序执行超过 {self.max_steps} 条指令仍未结束（死循环？）")

    def execute(self, pc, ins):
        op, rs, rt, rd, sh, fn = ins >> 26, (ins >> 21) & 31, (ins >> 16) & 31, (ins >> 11) & 31, (ins >> 6) & 31, ins & 63
        a, b = self.r[rs], self.r[rt]
        imm = ins & 0xffff
        simm = signed(imm, 16)
        link = pc + (8 if self.delay_slot else 4)
        for custom in self.customs:
            if custom.matches(ins):
                return self.execute_custom(custom, pc, ins)
        if ins == 0:
            return None, None, False
        target = direct = None
        writes = []
        if op == 0:
            if fn in (0x20, 0x22) and self.p7:
                full = signed(a) + signed(b) if fn == 0x20 else signed(a) - signed(b)
                if not -(1 << 31) <= full < (1 << 31):
                    raise Trap(12)
                writes.append((rd, full))
            elif fn in (0x20, 0x21):
                writes.append((rd, a + b))
            elif fn in (0x22, 0x23):
                writes.append((rd, a - b))
            elif fn == 0x24:
                writes.append((rd, a & b))
            elif fn == 0x25:
                writes.append((rd, a | b))
            elif fn == 0x26:
                writes.append((rd, a ^ b))
            elif fn == 0x27:
                writes.append((rd, ~(a | b)))
            elif fn == 0x2a:
                writes.append((rd, int(signed(a) < signed(b))))
            elif fn == 0x2b:
                writes.append((rd, int(a < b)))
            elif fn == 0x00:
                writes.append((rd, b << sh))
            elif fn == 0x02:
                writes.append((rd, b >> sh))
            elif fn == 0x03:
                writes.append((rd, signed(b) >> sh))
            elif fn == 0x04:
                writes.append((rd, b << (a & 31)))
            elif fn == 0x06:
                writes.append((rd, b >> (a & 31)))
            elif fn == 0x07:
                writes.append((rd, signed(b) >> (a & 31)))
            elif fn == 0x08:
                target = a
            elif fn == 0x09:
                target = a
                writes.append((rd, link))
            elif fn == 0x10:
                writes.append((rd, self.hi))
            elif fn == 0x12:
                writes.append((rd, self.lo))
            elif fn == 0x11:
                self.hi = a
            elif fn == 0x13:
                self.lo = a
            elif fn in (0x18, 0x19):
                product = signed(a) * signed(b) if fn == 0x18 else a * b
                self.hi, self.lo = (product >> 32) & MASK, product & MASK
                self.mdu += 1
            elif fn in (0x1a, 0x1b):
                aa, bb = (signed(a), signed(b)) if fn == 0x1a else (a, b)
                if bb == 0:
                    raise Unsupported(f"0x{pc:08x}：除数为 0，课程规定结果未定义，测试里请避免")
                q = (abs(aa) // abs(bb)) * (-1 if (aa < 0) != (bb < 0) else 1)
                self.hi, self.lo = (aa - q * bb) & MASK, q & MASK
                self.mdu += 1
            elif fn == 0x0c and self.p7:
                raise Trap(8)
            else:
                return self._unknown(pc, ins)
        elif op == 0x0f:
            writes.append((rt, imm << 16))
        elif op == 0x08:
            if self.p7 and not -(1 << 31) <= signed(a) + simm < (1 << 31):
                raise Trap(12)
            writes.append((rt, a + simm))
        elif op == 0x09:
            writes.append((rt, a + simm))
        elif op == 0x0c:
            writes.append((rt, a & imm))
        elif op == 0x0d:
            writes.append((rt, a | imm))
        elif op == 0x0e:
            writes.append((rt, a ^ imm))
        elif op == 0x0a:
            writes.append((rt, int(signed(a) < simm)))
        elif op == 0x0b:
            writes.append((rt, int(a < (simm & MASK))))
        elif op in (0x20, 0x21, 0x23, 0x24, 0x25):
            size = {0x20: 1, 0x21: 2, 0x23: 4, 0x24: 1, 0x25: 2}[op]
            if self.p7 and not -(1 << 31) <= signed(a) + simm < (1 << 31):
                raise Trap(4)
            addr = (a + simm) & MASK
            value = self.load(addr, size)
            if op in (0x20, 0x21):
                value = signed(value, 8 * size)
            writes.append((rt, value))
        elif op in (0x28, 0x29, 0x2b):
            size = {0x28: 1, 0x29: 2, 0x2b: 4}[op]
            if self.p7 and not -(1 << 31) <= signed(a) + simm < (1 << 31):
                raise Trap(5)
            addr = (a + simm) & MASK
            self.check_store(addr, size)
            self.do_store(pc, addr, size, b)
        elif op in (0x04, 0x05, 0x06, 0x07):
            taken = {4: a == b, 5: a != b, 6: signed(a) <= 0, 7: signed(a) > 0}[op]
            target = (pc + 4 + 4 * simm) & MASK if taken else None
            if not taken and self.delay_slot:
                target = (pc + 8) & MASK
        elif op == 0x01 and rt in (0, 1):
            taken = signed(a) < 0 if rt == 0 else signed(a) >= 0
            target = (pc + 4 + 4 * simm) & MASK if taken else ((pc + 8) & MASK if self.delay_slot else None)
        elif op in (0x02, 0x03):
            target = ((pc + 4) & 0xf0000000) | ((ins & 0x3ffffff) << 2)
            if op == 0x03:
                writes.append((31, link))
        elif op == 0x10 and self.p7:
            if ins == 0x42000018:
                self.cp0[12] &= ~2
                direct = self.cp0[14]
            elif rs == 0:
                if rd not in self.cp0:
                    raise Unsupported(f"0x{pc:08x}：mfc0 读取了 CP0 ${rd}，课程只定义 SR(12)/Cause(13)/EPC(14)")
                writes.append((rt, self.cp0[rd]))
            elif rs == 4:
                if rd == 12:
                    self.cp0[12] = b & 0xfc03
                elif rd == 14:
                    self.cp0[14] = b
            else:
                return self._unknown(pc, ins)
        else:
            return self._unknown(pc, ins)
        for index, value in writes:
            self.set_reg(pc, index, value)
        return target, direct, False

    def _unknown(self, pc, ins):
        if self.p7:
            raise Trap(10)
        raise Unsupported(f"0x{pc:08x}：参考模型不认识指令 0x{ins:08x}；如果是新指令，请在“新指令”里声明")

    def execute_custom(self, custom, pc, ins):
        fields = custom.decode(ins)
        cpu = CPU(self, pc)
        args = {}
        imm = fields.get("imm", 0)
        values = dict(rs=fields.get("rs", 0), rt=fields.get("rt", 0), rd=fields.get("rd", 0),
                      shamt=fields.get("shamt", 0), sa=fields.get("shamt", 0), base=fields.get("rs", 0),
                      imm=imm, uimm=imm, simm=signed(imm, 16), offset=signed(imm, 16),
                      label=(pc + 4 + 4 * signed(imm, 16)) & MASK,
                      target=((pc + 4) & 0xf0000000) | (fields.get("target", 0) << 2), index=fields.get("target", 0))
        import inspect
        for name in list(inspect.signature(custom.func).parameters)[1:]:
            if name not in values:
                raise Unsupported(f"新指令 {custom.name} 的函数参数 {name} 无法识别（可用 rs rt rd shamt imm simm uimm offset base label target）")
            args[name] = values[name]
        self.custom_hits[custom.name] = self.custom_hits.get(custom.name, 0) + 1
        previous = getattr(_active, "cpu", None)
        _active.cpu = cpu
        self.failed_reads = []
        try:
            custom.func(cpu, **args)
        except (Trap, Unsupported):
            self.failed_reads = list(cpu._reads)
            raise
        except Exception as error:
            raise Unsupported(f"新指令 {custom.name} 的语义函数在 0x{pc:08x} 出错：{type(error).__name__}: {error}")
        finally:
            _active.cpu = previous
        self.last_custom = dict(pc=pc, fields=fields, reads=list(cpu._reads), loads=list(cpu._loads),
                                writes=[(i, v & MASK) for i, v in cpu._regs], stores=list(cpu._stores),
                                jump=cpu._jump, annul=cpu._annul, hilo=cpu._hilo)
        if self.trace_custom is not None:
            self.trace_custom.append(self.last_custom)
        for addr, size, value in cpu._stores:
            self.do_store(pc, addr, size, value)
        if cpu._hilo:
            self.hi, self.lo = cpu._hilo
            self.mdu += 1
        for index, value in cpu._regs:
            self.set_reg(pc, index, value)
        return cpu._jump, None, cpu._annul


def simulate(stage, code, finish_pc, customs=()):
    machine = Machine(stage, code, customs)
    machine.run(finish_pc)
    return machine
