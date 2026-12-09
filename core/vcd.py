"""精简的 VCD 解析：记录每个信号的变化表，按时钟上升沿采样。"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
import re


class Var:
    __slots__ = ("code", "name", "base", "scope", "width", "times", "values")

    def __init__(self, code, name, scope, width):
        self.code, self.name, self.scope, self.width = code, name, scope, width
        self.base = name.split("[")[0]
        self.times, self.values = [], []

    @property
    def path(self):
        return ".".join(self.scope[1:] + [self.name]) if len(self.scope) > 1 else self.name

    def at(self, t):
        """时刻 t 之前（不含 t）的最后一个值，即时钟沿到来前的稳定值。"""
        i = bisect_left(self.times, t) - 1
        return self.values[i] if i >= 0 else "x"


def parse(text):
    vars_by_code, all_vars = {}, []
    scope = []
    pos = 0
    lines = text.split("\n")
    i = 0
    header_done = False
    while i < len(lines) and not header_done:
        line = lines[i].strip()
        i += 1
        if line.startswith("$scope"):
            parts = line.split()
            scope.append(parts[2])
        elif line.startswith("$upscope"):
            scope.pop()
        elif line.startswith("$var"):
            parts = line.split()
            width, code, name = int(parts[2]), parts[3], parts[4]
            if len(parts) > 6 and parts[5].startswith("["):
                name += parts[5]
            v = Var(code, name, list(scope), width)
            if code in vars_by_code:
                all_vars.append(Var(code, name, list(scope), width))   # 别名：共享同一代码
                all_vars[-1].times = vars_by_code[code].times
                all_vars[-1].values = vars_by_code[code].values
            else:
                vars_by_code[code] = v
                all_vars.append(v)
        elif line.startswith("$enddefinitions"):
            header_done = True
    t = 0
    for line in lines[i:]:
        if not line:
            continue
        c = line[0]
        if c == "#":
            t = int(line[1:])
        elif c in "01xzXZ":
            v = vars_by_code.get(line[1:].strip())
            if v is not None:
                v.times.append(t)
                v.values.append(c.lower())
        elif c in "bB":
            value, _, code = line[1:].partition(" ")
            v = vars_by_code.get(code.strip())
            if v is not None:
                v.times.append(t)
                v.values.append(value.lower())
    return all_vars


def to_int(value):
    if value is None or re.search(r"[xz]", value):
        return None
    try:
        return int(value, 2)
    except ValueError:
        return None


def fmt(value, width):
    if value is None:
        return "x"
    if re.search(r"[xz]", value):
        if set(value) <= set("x"):
            return "x"
        if set(value) <= set("z"):
            return "z"
        return value[:8] + ("…" if len(value) > 8 else "")
    if width == 1:
        return value[-1]
    n = int(value, 2)
    return f"{n:0{(width + 3) // 4}x}"


class Wave:
    def __init__(self, text):
        self.vars = parse(text)
        tb = [v for v in self.vars if len(v.scope) == 1]
        self.clk = next((v for v in tb if v.base == "clk"), None) or next((v for v in self.vars if v.base == "clk"), None)
        self.reset = next((v for v in tb if v.base == "reset"), None)
        if self.clk is None:
            raise ValueError("波形里没有找到时钟 clk")
        self.edges = [t for t, val in zip(self.clk.times, self.clk.values) if val == "1" and t > 0]
        # 与评测日志一致的周期编号：复位释放后的第 1 个上升沿记为 1
        self.cycle_of = []
        n = 0
        for t in self.edges:
            r = self.reset.at(t) if self.reset is not None else "0"
            if r == "0":
                n += 1
                self.cycle_of.append(n)
            else:
                self.cycle_of.append(0)
        self.dut = [v for v in self.vars if len(v.scope) >= 2]

    def index_of_cycle(self, cycle):
        for i, c in enumerate(self.cycle_of):
            if c >= cycle:
                return i
        return len(self.edges) - 1

    def find_pc(self, pc, prefer=("w_inst_addr", "m_inst_addr")):
        """出错的那条指令第一次出现在某个“PC 类”信号里的周期下标。"""
        cands = sorted([v for v in self.dut if v.width == 32 and v.base in prefer], key=lambda v: prefer.index(v.base))
        cands += [v for v in self.dut if v.width == 32 and "pc" in v.base.lower() and v not in cands]
        best = None
        for v in cands:
            for t, val in zip(v.times, v.values):
                if to_int(val) == pc:
                    idx = bisect_right(self.edges, t)    # 在时刻 t 变成该值，下一个上升沿前才稳定
                    if idx < len(self.edges):
                        return idx       # 按优先级：先找 W 级，再找 M 级，最后其他 PC 信号
                    break
        return best

    def sample(self, var, start, end):
        return [fmt(var.at(self.edges[i]), var.width) for i in range(start, min(end, len(self.edges)))]


STAGE_HINTS = {
    "F": ["i_inst_addr", "fpc", "pcf", "ifpc", "pcif", "f_pc", "pc_f"],
    "D": ["dpc", "pcd", "idpc", "pcid", "d_pc", "pc_d", "irdpc"],
    "E": ["epc", "pce", "expc", "pcex", "e_pc", "pc_e"],
    "M": ["m_inst_addr", "mpc", "pcm", "mempc", "pcmem", "m_pc", "pc_m"],
    "W": ["w_inst_addr", "wpc", "pcw", "wbpc", "pcwb", "w_pc", "pc_w"],
}
VALID_HINTS = {"D": ["dvalid", "validd", "d_valid"], "E": ["evalid", "valide", "e_valid"],
               "M": ["mvalid", "validm", "m_valid"], "W": ["wvalid", "validw", "w_valid"]}


def guess_stage_signals(wave):
    """按信号名猜每级的 PC 与有效位；优先顶层 mips 模块里的信号。"""
    out = {}
    pool = sorted([v for v in wave.dut if v.width == 32], key=lambda v: (len(v.scope), v.path))
    for stage, hints in STAGE_HINTS.items():
        for h in hints:
            key = h.replace("_", "")
            hit = next((v for v in pool if v.base.lower().replace("_", "") == key), None)
            if hit:
                out[stage] = hit.path
                break
    valid = {}
    bits = sorted([v for v in wave.dut if v.width == 1], key=lambda v: (len(v.scope), v.path))
    for stage, hints in VALID_HINTS.items():
        for h in hints:
            hit = next((v for v in bits if v.base.lower().replace("_", "") == h.replace("_", "")), None)
            if hit:
                valid[stage] = hit.path
                break
    if "F" not in out:   # 单周期 CPU：只有一个 pc
        hit = next((v for v in pool if v.base.lower() in ("pc", "pc_f")), None)
        if hit:
            out["F"] = hit.path
    return out, valid
