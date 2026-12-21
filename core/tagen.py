"""助教出题：按“类型 + 考点”自动组合出一道新指令题。

一道题由几块“积木”拼成：条件积木（和 0 比较、奇偶、1 的个数、溢出……）和动作积木（链接、清空延迟槽、
跳到寄存器、目的寄存器由数据决定……）。每块积木同时带着四样东西：

    名字片段（按课程命名规律：b + gez + al + l = bgezall）
    出题写法（判题用的语义）
    RTL（题面“操作”一节）
    中文描述（题面“描述”一节）

所以拼出来的题，名字、语义、RTL、描述天然一致；generate() 之后再由 check() 自动出测试点、做质量检查。
"""
import random
import re

from . import asm as asm_mod
from .probe import MARS_NAMES

# ---------------------------------------------------------------- 条件积木

class Cond:
    def __init__(self, key, frag, zh, dsl, rtl, pre_dsl=(), pre_rtl=(), arity=1, level=1, point=None):
        self.key, self.frag, self.zh, self.dsl, self.rtl = key, frag, zh, dsl, rtl
        self.pre_dsl, self.pre_rtl, self.arity, self.level, self.point = list(pre_dsl), list(pre_rtl), arity, level, point

    def render(self, a, b, A, B, za=None, zb=None):
        """a/b：Python 里的两个值；A/B：RTL 里的写法；za/zb：中文描述里的叫法。"""
        f = lambda t, x, y: t.format(a=a, b=b, A=x, B=y)
        za = za or ZH_NAME.get(A, A)
        zb = zb or ZH_NAME.get(B, B)
        return (f(self.zh, za, zb), f(self.dsl, A, B), f(self.rtl, A, B), [f(x, A, B) for x in self.pre_dsl],
                [f(x, A, B) for x in self.pre_rtl])


ZH_NAME = {"GPR[rs]": "rs", "GPR[rt]": "rt", "data": "读出的值", "old": "原来的值"}


# 一元条件：作用在一个 32 位值 x 上（{a} / {A}）
UNARY = [
    Cond("gez", "gez", "{A} 按有符号数大于等于 0", "signed({a}) >= 0", "{A} ≥ 0", level=1, point="符号判断"),
    Cond("gtz", "gtz", "{A} 按有符号数大于 0", "signed({a}) > 0", "{A} > 0", level=1, point="符号判断"),
    Cond("lez", "lez", "{A} 按有符号数小于等于 0", "signed({a}) <= 0", "{A} ≤ 0", level=1, point="符号判断"),
    Cond("ltz", "ltz", "{A} 按有符号数小于 0", "signed({a}) < 0", "{A} < 0", level=1, point="符号判断"),
    Cond("ez", "ez", "{A} 等于 0", "{a} == 0", "{A} = 0", level=1),
    Cond("nz", "nz", "{A} 不等于 0", "{a} != 0", "{A} ≠ 0", level=1),
    Cond("odd", "odd", "{A} 是奇数（最低位为 1）", "({a} & 1) == 1", "{A}_{{0}} = 1", level=1, point="按位判断"),
    Cond("even", "ev", "{A} 是偶数（最低位为 0）", "({a} & 1) == 0", "{A}_{{0}} = 0", level=1, point="按位判断"),
    Cond("po", "po", "{A} 中 1 的个数为奇数", "(ones({a}) & 1) == 1", "popcount({A})_{{0}} = 1", level=2, point="1 的个数"),
    Cond("pe", "pe", "{A} 中 1 的个数为偶数", "(ones({a}) & 1) == 0", "popcount({A})_{{0}} = 0", level=2, point="1 的个数"),
    Cond("mo", "mo", "{A} 中 1 的个数比 0 多", "ones({a}) > 16", "popcount({A}) > 16", level=2, point="1 的个数"),
    Cond("hz", "hz", "{A} 的高 16 位全为 0", "({a} >> 16) == 0", "{A}_{{31..16}} = 0", level=2, point="位段判断"),
    Cond("pw", "pw", "{A} 是 2 的整数次幂（恰好有一个 1）", "ones({a}) == 1", "popcount({A}) = 1", level=2, point="1 的个数"),
    Cond("lzo", "lzo", "{A} 的前导 0 个数为奇数", "(clz({a}) & 1) == 1", "count_leading_zeros({A})_{{0}} = 1", level=3,
         point="前导零"),
    Cond("r6", "six", "{A} 中存在连续 6 个 1", "({a} & ({a} >> 1) & ({a} >> 2) & ({a} >> 3) & ({a} >> 4) & ({a} >> 5)) != 0",
         "({A} & ({A} >> 1) & ({A} >> 2) & ({A} >> 3) & ({A} >> 4) & ({A} >> 5)) ≠ 0", level=3, point="按位判断"),
    Cond("hs", "hs", "{A} 的高 16 位和低 16 位相同", "({a} >> 16) == ({a} & 0xffff)", "{A}_{{31..16}} = {A}_{{15..0}}",
         level=2, point="位段判断"),
]

# 二元条件：作用在两个 32 位值上
BINARY = [
    Cond("eq", "eq", "{A} 等于 {B}", "{a} == {b}", "{A} = {B}", arity=2, level=1),
    Cond("ne", "ne", "{A} 不等于 {B}", "{a} != {b}", "{A} ≠ {B}", arity=2, level=1),
    Cond("lt", "lt", "{A} 按有符号数小于 {B}", "signed({a}) < signed({b})", "{A} < {B}", arity=2, level=1, point="有符号比较"),
    Cond("ge", "ge", "{A} 按有符号数大于等于 {B}", "signed({a}) >= signed({b})", "{A} ≥ {B}", arity=2, level=1, point="有符号比较"),
    Cond("ltu", "ltu", "{A} 按无符号数小于 {B}", "{a} < {b}", "(0 || {A}) < (0 || {B})", arity=2, level=2, point="无符号比较"),
    Cond("geu", "geu", "{A} 按无符号数大于等于 {B}", "{a} >= {b}", "(0 || {A}) ≥ (0 || {B})", arity=2, level=2, point="无符号比较"),
    Cond("ov", "ov", "{A} 与 {B} 按有符号数相加会溢出", "not -0x80000000 <= signed({a}) + signed({b}) <= 0x7fffffff",
         "temp_{{32}} ≠ temp_{{31}}", pre_rtl=["temp ← ({A}_{{31}} || {A}) + ({B}_{{31}} || {B})"], arity=2, level=2, point="溢出判断"),
    Cond("no", "no", "{A} 与 {B} 按有符号数相加不会溢出", "-0x80000000 <= signed({a}) + signed({b}) <= 0x7fffffff",
         "temp_{{32}} = temp_{{31}}", pre_rtl=["temp ← ({A}_{{31}} || {A}) + ({B}_{{31}} || {B})"], arity=2, level=2, point="溢出判断"),
    Cond("on", "on", "{A} 与 {B} 相加的低 32 位为 0", "u32({a} + {b}) == 0", "{A} + {B} = 0", arity=2, level=2),
    Cond("sn", "sn", "{A} 与 {B} 相加的低 32 位按有符号数为负", "signed(u32({a} + {b})) < 0", "temp < 0",
         pre_rtl=["temp ← {A} + {B}"], arity=2, level=2, point="符号判断"),
    Cond("par", "par", "{A} 与 {B} 按位异或后 1 的个数为偶数", "(ones({a} ^ {b}) & 1) == 0", "popcount({A} ⊕ {B})_{{0}} = 0",
         arity=2, level=2, point="1 的个数"),
    Cond("mo2", "mo", "{A} 中 1 的个数比 {B} 中的多", "ones({a}) > ones({b})", "popcount({A}) > popcount({B})", arity=2, level=2,
         point="1 的个数"),
    Cond("tze", "tze", "{A} 与 {B} 末尾连续 0 的个数相同", "ctz({a}) == ctz({b})",
         "count_trailing_zeros({A}) = count_trailing_zeros({B})", arity=2, level=3, point="前导/后导零"),
    Cond("lze", "lze", "{A} 与 {B} 前导 0 的个数相同", "clz({a}) == clz({b})",
         "count_leading_zeros({A}) = count_leading_zeros({B})", arity=2, level=3, point="前导/后导零"),
    Cond("dj", "dj", "{A} 与 {B} 按位与的结果为 0（没有同时为 1 的位）", "({a} & {b}) == 0", "({A} & {B}) = 0", arity=2, level=2,
         point="按位判断"),
    Cond("hle", "hle", "{A} 的低 16 位按无符号数小于等于 {B} 的低 16 位", "({a} & 0xffff) <= ({b} & 0xffff)",
         "(0 || {A}_{{15..0}}) ≤ (0 || {B}_{{15..0}})", arity=2, level=2, point="位段判断"),
    Cond("sub", "sub", "{A} 中为 1 的位在 {B} 中也都为 1", "({a} & {b}) == {a}", "({A} & {B}) = {A}", arity=2, level=2,
         point="按位判断"),
    Cond("lbe", "lbe", "{A} 与 {B} 的最低字节相同", "({a} & 0xff) == ({b} & 0xff)", "{A}_{{7..0}} = {B}_{{7..0}}", arity=2,
         level=1, point="位段判断"),
]

ALL_COND = {c.key: c for c in UNARY + BINARY}

COND_SHORT = {"gez": "x ≥ 0", "gtz": "x > 0", "lez": "x ≤ 0", "ltz": "x < 0", "ez": "x = 0", "nz": "x ≠ 0",
              "odd": "x 是奇数", "even": "x 是偶数", "po": "1 的个数为奇数", "pe": "1 的个数为偶数", "mo": "1 比 0 多",
              "hz": "高半字为 0", "pw": "2 的幂", "lzo": "前导 0 个数为奇数",
              "eq": "rs = rt", "ne": "rs ≠ rt", "lt": "rs < rt（有符号）", "ge": "rs ≥ rt（有符号）",
              "ltu": "rs < rt（无符号）", "geu": "rs ≥ rt（无符号）", "ov": "rs + rt 溢出", "no": "rs + rt 不溢出",
              "on": "rs + rt = 0", "sn": "rs + rt < 0", "par": "rs ⊕ rt 偶校验", "mo2": "rs 的 1 比 rt 多",
              "tze": "末尾 0 个数相同", "lze": "前导 0 个数相同", "dj": "rs & rt = 0", "hle": "低半字 rs ≤ rt（无符号）",
              "r6": "有连续 6 个 1", "hs": "高低半字相同", "sub": "rs 的 1 都在 rt 里", "lbe": "最低字节相同"}

FUNC_DEFS = {
    "popcount": "popcount(x)：x 中 1 的个数",
    "count_leading_zeros": "count_leading_zeros(x)：从最高位开始连续 0 的个数（x 为 0 时为 32）",
    "count_trailing_zeros": "count_trailing_zeros(x)：从最低位开始连续 0 的个数（x 为 0 时为 32）",
}


# ---------------------------------------------------------------- 编码分配

# 课程 MARS 和 CO Card 基础指令都没用到的 opcode / funct：生成的编码避开它们，导入 MARS 也不会撞
FREE_OPS = [0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x1b, 0x1d, 0x1e, 0x1f, 0x27, 0x2f,
            0x32, 0x33, 0x34, 0x36, 0x37, 0x3a, 0x3b, 0x3c, 0x3e, 0x3f]
FREE_FUNCTS = [0x01, 0x05, 0x0e, 0x0f, 0x14, 0x15, 0x16, 0x17, 0x1c, 0x1d, 0x1e, 0x1f, 0x28, 0x29,
               0x2c, 0x2d, 0x2e, 0x2f, 0x35, 0x37, 0x38, 0x39, 0x3a, 0x3b, 0x3c, 0x3d, 0x3e, 0x3f]


def _base_codes():
    ops, fns = set(), set()
    for v in asm_mod.BASE.values():
        if v[0] == "R" and v[1] == 0:
            fns.add(v[2])
        elif v[0] != "R":
            ops.add(v[1])
    return ops, fns


def _taken(existing):
    """existing：已有题的编码模式字符串列表。返回 (已用 opcode, 已用 R 型 funct)。"""
    ops, fns = set(), set()
    for pat in existing:
        bits = pat.replace(" ", "")
        m = re.match(r"^([01]{6})", bits)
        if not m:
            continue
        op = int(m.group(1), 2)
        if op == 0:
            f = re.search(r"([01]{6})$", bits)
            if f:
                fns.add(int(f.group(1), 2))
        else:
            ops.add(op)
    return ops, fns


# ---------------------------------------------------------------- 一道题

class Problem:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def to_dict(self):
        return {k: v for k, v in self.__dict__.items() if not k.startswith("_")}


def _indent(lines, n=1):
    return ["    " * n + l for l in lines]


def _bin(v, w):
    return format(v, f"0{w}b")


TYPE_NAMES = {"branch": "条件跳转", "jump": "无条件跳转", "alu": "运算", "load": "读内存", "store": "写内存", "mdu": "乘除"}


class Gen:
    def __init__(self, stage, seed, existing_names=(), existing_patterns=(), level=2, points=(), opts=None):
        self.stage = stage
        self.opts = dict(opts or {})                 # 卡片上调过的旋钮：key -> value
        self.knobs = []                              # 本题所有旋钮（给卡片画下拉框）
        self.made = {}                               # 本题实际选中的值
        self.rng = random.Random(seed)
        self.level = level
        self.points = set(points or ())
        self.used_names = set(n.lower() for n in existing_names) | MARS_NAMES | set(asm_mod.BASE)
        ops, fns = _taken(existing_patterns)
        bops, bfns = _base_codes()
        # 优先用题库里没人用过的编码；用完了再复用（同学一次只导入一道题的 .class，不同题撞编码没关系）
        self.free_ops = [o for o in FREE_OPS if o not in ops and o not in bops]
        self.free_fns = [f for f in FREE_FUNCTS if f not in fns and f not in bfns]
        self.spare_ops = [o for o in FREE_OPS if o in ops and o not in bops]
        self.spare_fns = [f for f in FREE_FUNCTS if f in fns and f not in bfns]
        self.delay = stage in ("P5", "P6", "P7")

    # 名字：按片段拼，撞名时加一个字母变体
    def name(self, base):
        base = base.lower()
        if base not in self.used_names and len(base) <= 8:
            self.used_names.add(base)
            return base
        for extra in "xyzqkvw":
            n = (base[:7] + extra)
            if n not in self.used_names:
                self.used_names.add(n)
                return n
        raise ValueError("名字用完了")

    def op(self):
        keep = self.opts.get("enc_op")               # 微调时尽量保留原来的编码
        if isinstance(keep, int) and keep in FREE_OPS:
            self.made["enc_op"] = keep
            return keep
        pool = self.free_ops or self.spare_ops
        if not pool:
            raise ValueError("没有空闲的 opcode 了")
        o = self.rng.choice(pool)
        pool.remove(o)
        self.made["enc_op"] = o
        return o

    def fn(self):
        keep = self.opts.get("enc_fn")
        if isinstance(keep, int) and keep in FREE_FUNCTS:
            self.made["enc_fn"] = keep
            return keep
        pool = self.free_fns or self.spare_fns
        if not pool:
            raise ValueError("没有空闲的 funct 了")
        f = self.rng.choice(pool)
        pool.remove(f)
        self.made["enc_fn"] = f
        return f

    def choose(self, key, label, options, default):
        """一个旋钮。options：[(值, 显示文字)]；default：没指定时用的（随机挑好的）值。"""
        vals = [v for v, _ in options]
        v = self.opts.get(key, default)
        if v not in vals:
            v = default if default in vals else vals[0]
        self.knobs.append(dict(key=key, label=label, options=[dict(value=a, label=b) for a, b in options], value=v))
        self.made[key] = v
        return v

    def choose_cond(self, label, pool, want_level, key="cond"):
        default = self.pick_cond(pool, want_level)
        k = self.choose(key, label, [(c.key, COND_SHORT[c.key]) for c in pool], default.key)
        return ALL_COND[k]

    def pick_cond(self, pool, want_level):
        cands = [c for c in pool if c.level <= max(1, want_level)]
        if self.points:
            hit = [c for c in cands if c.point in self.points]
            if hit:
                cands = hit
        # 难度高时偏向高级条件
        weights = [1 + (c.level == want_level) * 2 for c in cands]
        return self.rng.choices(cands, weights)[0]

    # ------------------------------------------------------------ 条件跳转
    def branch(self):
        lv = self.level
        # 条件跳到寄存器（R 型）暂不生成：自动出题器很难同时满足“条件成立”和“寄存器里是合法地址”，分支覆盖做不满
        style = "rel"
        binary = style == "rel" and self.rng.random() < 0.6
        default = self.pick_cond(BINARY if binary else UNARY, lv)
        cond = ALL_COND[self.choose("cond", "条件", [(c.key, COND_SHORT[c.key]) for c in UNARY + BINARY], default.key)]
        links = ["none", "always", "taken"]
        link = self.rng.choice(links if lv >= 2 else ["always", "taken"])
        if "链接" in self.points and link == "none":
            link = self.rng.choice(["always", "taken"])
        link = self.choose("link", "链接", [("none", "不链接"), ("always", "总是链接 $31"), ("taken", "跳转才链接")], link)
        likely = self.delay and style == "rel" and (lv >= 2 and self.rng.random() < 0.5 or "清空延迟槽" in self.points)
        if self.delay:
            likely = self.choose("likely", "不跳转时", [(False, "正常执行延迟槽"), (True, "清空延迟槽")], likely)
        if likely and link == "taken":                 # “跳转才链接 + 清空延迟槽”课程里不这么组合
            link = "always"
            self.made["link"] = "always"
            for kb in self.knobs:
                if kb["key"] == "link":
                    kb["value"] = "always"
        pc_link = "PC + 8" if self.delay else "PC + 4"
        link_zh = f"本条指令地址加 {8 if self.delay else 4} "
        if style == "reg":
            # R 型：name rs, rt —— rs 满足条件时跳到旧 rt；链接写 31 号或 rd
            to_rd = lv >= 3 and self.rng.random() < 0.5
            nm = self.name("b" + cond.frag + ("al" if link != "none" else "") + "r")
            zh_c, dsl_c, rtl_c, pre_d, pre_r = cond.render("R[rs]", None, "GPR[rs]", None)
            dest, dest_rtl, dest_zh = ("rd", "GPR[rd]", "rd") if to_rd else ("31", "GPR[31]", "31 号寄存器")
            syntax = f"{nm} rd, rs, rt" if to_rd else f"{nm} rs, rt"
            fn = self.fn()
            pattern = f"000000 rs rt {'rd' if to_rd else '00000'} 00000 {_bin(fn, 6)}"
            params = "cpu, rd, rs, rt" if to_rd else "cpu, rs, rt"
            body = []
            if link == "always":
                body.append(f"cpu.link({dest})")
            body.append(f"if {dsl_c}:")
            if link == "taken":
                body.append(f"    cpu.link({dest})")
            body.append("    cpu.jump(R[rt])")
            rtl = ["target ← GPR[rt]"] + pre_r
            if link == "always":
                rtl.append(f"{dest_rtl} ← {pc_link}")
            rtl += [f"if {rtl_c} then"]
            if link == "taken":
                rtl.append(f"    {dest_rtl} ← {pc_link}")
            rtl += ["    PC ← target", "endif"]
            desc = (f"若 {zh_c}，{'执行延迟槽后' if self.delay else ''}跳转到旧 rt 中保存的地址；否则顺序执行。"
                    + {"none": "", "always": f"无论是否跳转，都把{link_zh}写入 {dest_zh}。",
                       "taken": f"只有跳转时才把{link_zh}写入 {dest_zh}，不跳转时不写。"}[link]
                    + "跳转地址取的是本条指令执行前 rt 的值。")
            fmt = "R"
            pts = [cond.point, "跳到寄存器", "链接" if link != "none" else None]
        else:
            nm = self.name("b" + cond.frag + {"none": "", "always": "al", "taken": "alc"}[link] + ("l" if likely else ""))
            if cond.arity == 2:
                zh_c, dsl_c, rtl_c, pre_d, pre_r = cond.render("R[rs]", "R[rt]", "GPR[rs]", "GPR[rt]")
                syntax, pattern, params = f"{nm} rs, rt, label", f"{_bin(self.op(), 6)} rs rt offset16", "cpu, rs, rt, label"
            else:
                zh_c, dsl_c, rtl_c, pre_d, pre_r = cond.render("R[rs]", None, "GPR[rs]", None)
                syntax, pattern, params = f"{nm} rs, label", f"{_bin(self.op(), 6)} rs 00000 offset16", "cpu, rs, label"
            body = list(pre_d)
            if link == "always":
                body.append("cpu.link(31)")
            body.append(f"if {dsl_c}:")
            if link == "taken":
                body.append("    cpu.link(31)")
            body.append("    cpu.jump(label)")
            if likely:
                body += ["else:", "    cpu.annul()"]
            rtl = list(pre_r)
            if link == "always":
                rtl.append(f"GPR[31] ← {pc_link}")
            rtl.append(f"if {rtl_c} then")
            if link == "taken":
                rtl.append(f"    GPR[31] ← {pc_link}")
            rtl.append("    PC ← PC + 4 + sign_extend(offset || 0^{2})")
            if likely:
                rtl += ["else", "    NullifyCurrentInstruction()"]
            rtl.append("endif")
            if self.delay:
                tail = ("否则不跳转，并清空（作废）延迟槽中的指令，从本条指令地址加 8 处继续执行。" if likely
                        else "否则顺序执行。两种情况下延迟槽都会执行。")
                desc = f"若 {zh_c}，执行延迟槽后跳转到 PC + 4 + 符号扩展的 offset 左移两位；{tail}"
            else:
                desc = f"若 {zh_c}，跳转到 PC + 4 + 符号扩展的 offset 左移两位；否则顺序执行。"
            desc += {"none": "", "always": f"无论是否跳转，都把{link_zh}写入 31 号寄存器。",
                     "taken": f"只有跳转时才把{link_zh}写入 31 号寄存器，不跳转时不写。"}[link]
            fmt = "B"
            pts = [cond.point, "链接" if link != "none" else None, "清空延迟槽" if likely else None]
        self.impl = dict(kind="branch", cond=cond.key, link=link, likely=likely)
        title = f"{nm}：{_title_branch(cond, link, likely, style)}"
        level = min(3, cond.level + (link != "none") * 0 + (1 if likely or style == "reg" else 0))
        return self._finish("branch", nm, syntax, pattern, params, body, rtl, desc, title, pts, level, fmt,
                            note="PC 指本条指令的地址。" + ("“清空延迟槽”指延迟槽里的指令不执行，也不产生任何写入。" if likely else ""))

    # ------------------------------------------------------------ 无条件跳转（J 型 / 跳寄存器 / 修正的相对跳转）
    def jump(self):
        lv = self.level
        kinds = ["push", "regl"] + (["rel", "save", "predec"] if lv >= 2 else [])
        if "压栈" in self.points:
            kinds = ["push", "save", "predec"]
        if "跳到寄存器" in self.points:
            kinds = ["regl"]
        kind = self.choose("kind", "形式", [("push", "压栈后跳转"), ("predec", "先减栈顶再压栈"), ("save", "保存旧 $31 再链接"),
                                           ("regl", "跳寄存器并链接"), ("rel", "修正的相对跳转")], self.rng.choice(kinds))
        k = 8 if self.delay else 4
        pcl, pcl_zh = f"PC + {k}", f"本条指令地址加 {k} "
        slot = "执行延迟槽后" if self.delay else ""
        jtarget_r = "PC ← (PC + 4)_{31..28} || instr_index || 0^{2}"
        jtarget_zh = "伪直接地址（PC + 4 的高 4 位拼上 instr_index，再拼两个 0）"
        pts = []
        if kind in ("push", "save", "predec"):
            syntax_ops, pattern, params = "target", f"{_bin(self.op(), 6)} target26", "cpu, target"
            if kind == "push":
                nm = self.name("jpsh")
                body = ["sp = R[29]", f"cpu.store(sp, 4, cpu.pc + {k})", "cpu.set_reg(29, sp - 4)", "cpu.jump(target)"]
                rtl = [f"memory[GPR[29]] ← {pcl}", "GPR[29] ← GPR[29] - 4", jtarget_r]
                desc = (f"把{pcl_zh}作为一个整字写到旧 $29（栈顶）指定的地址，再把 $29 减 4；{slot}跳转到{jtarget_zh}。"
                        "题目保证 $29 是 4 的倍数。")
                title = "压栈返回地址后跳转"
            elif kind == "predec":
                nm = self.name("jspd")
                body = ["sp = u32(R[29] - 4)", f"cpu.store(sp, 4, cpu.pc + {k})", "cpu.set_reg(29, sp)", "cpu.jump(target)"]
                rtl = ["temp ← GPR[29] - 4", f"memory[temp] ← {pcl}", "GPR[29] ← temp", jtarget_r]
                desc = (f"先把 $29 减 4 作为新栈顶，把{pcl_zh}写到新栈顶地址处的整字，并把新栈顶写回 $29；{slot}跳转到{jtarget_zh}。"
                        "题目保证 $29 是 4 的倍数。")
                title = "先减栈顶再压栈跳转"
            else:
                nm = self.name("jsva")
                body = ["sp = R[29]", "cpu.store(sp, 4, R[31])", "cpu.set_reg(29, sp - 4)", "cpu.link(31)", "cpu.jump(target)"]
                rtl = ["memory[GPR[29]] ← GPR[31]", "GPR[29] ← GPR[29] - 4", f"GPR[31] ← {pcl}", jtarget_r]
                desc = (f"先把旧 $31 写到旧 $29 指定地址处的整字，$29 减 4；再把{pcl_zh}写入 $31；{slot}跳转到{jtarget_zh}。"
                        "题目保证 $29 是 4 的倍数。")
                title = "保存旧返回地址后链接跳转"
            fmt, pts = "J", ["压栈", "链接" if kind == "save" else None, "J 型跳转"]
        elif kind == "regsel":
            cond = self.pick_cond([c for c in UNARY if not c.pre_rtl], lv)
            zh_c, dsl_c, rtl_c, _, _ = cond.render("R[rs]", None, "GPR[rs]", None)
            nm = self.name("j" + cond.frag + "rl")
            syntax_ops, pattern, params = "rs, rt, label", f"{_bin(self.op(), 6)} rs rt offset16", "cpu, rs, rt, label"
            body = [f"if {dsl_c}:", "    cpu.jump(R[rt])", "else:", "    cpu.jump(label)"]
            rtl = [f"if {rtl_c} then", "    PC ← GPR[rt]", "else", "    PC ← PC + 4 + sign_extend(offset || 0^{2})", "endif"]
            desc = f"总是跳转：若 {zh_c}，{slot}跳到旧 rt 中保存的地址；否则{slot}跳到 PC + 4 + 符号扩展的 offset 左移两位。"
            title = "按条件跳寄存器或跳标签"
            fmt, pts = "B", ["跳到寄存器", cond.point]
        elif kind == "regl":
            to = self.choose("to", "链接写到", [("rt", "rt"), ("rd", "rd")], self.rng.choice(["rt", "rd"] if lv >= 2 else ["rt"]))
            nm = self.name("jal" + ("t" if to == "rt" else "d") + "r")
            if to == "rt":
                syntax_ops, pattern, params = "rs, rt", f"000000 rs rt 00000 00000 {_bin(self.fn(), 6)}", "cpu, rs, rt"
            else:
                syntax_ops, pattern, params = "rd, rs", f"000000 rs 00000 rd 00000 {_bin(self.fn(), 6)}", "cpu, rd, rs"
            body = [f"cpu.link({to})", "cpu.jump(R[rs])"]
            rtl = ["target ← GPR[rs]", f"GPR[{to}] ← {pcl}", "PC ← target"]
            desc = f"把{pcl_zh}写入 {to}，{slot}跳到旧 rs 中保存的地址（即使 {to} 和 rs 是同一个寄存器，也用写入之前的 rs）。"
            title = f"链接到 {to} 的寄存器跳转"
            fmt, pts = "R", ["跳到寄存器", "链接"]
        else:
            how = self.choose("how", "修正量", [("low", "rs 最低两位"), ("ones", "rs 中 1 的个数")], self.rng.choice(["low", "ones"]))
            extra_py = {"low": "(R[rs] & 3) << 2", "ones": "(ones(R[rs]) & 7) << 2"}[how]
            extra_r = {"low": "GPR[rs]_{1..0} || 0^{2}", "ones": "popcount(GPR[rs])_{2..0} || 0^{2}"}[how]
            extra_zh = {"low": "rs 的最低两位", "ones": "rs 中 1 的个数的最低三位"}[how]
            link = self.choose("link", "链接", [(False, "不链接"), (True, "链接 $31")], self.rng.random() < 0.5)
            nm = self.name("jrx" + ("al" if link else "") + ("o" if how == "ones" else ""))
            syntax_ops, pattern, params = "rs, label", f"{_bin(self.op(), 6)} rs 00000 offset16", "cpu, rs, label"
            body = (["cpu.link(31)"] if link else []) + [f"cpu.jump(u32(label + ({extra_py})))"]
            rtl = ([f"GPR[31] ← {pcl}"] if link else []) + [f"PC ← PC + 4 + sign_extend(offset || 0^{{2}}) + ({extra_r})"]
            desc = (f"总是跳转：目标是普通的相对跳转地址（PC + 4 + 符号扩展的 offset 左移两位）再往后数 n 条指令，n 取{extra_zh}；{slot}跳过去。"
                    + (f"同时把{pcl_zh}写入 31 号寄存器。" if link else ""))
            title = "按寄存器修正的相对跳转"
            fmt, pts = "B", ["相对跳转修正", "链接" if link else None]
        level = {"push": 1, "regsel": 2, "regl": 1, "rel": 2, "save": 2, "predec": 2}[kind]
        self.impl = dict(kind="jump", form=kind, to=self.made.get("to"), how=self.made.get("how"), link=self.made.get("link"))
        return self._finish("jump", nm, f"{nm} {syntax_ops}", pattern, params, body, rtl, desc, f"{nm}：{title}", pts, level, fmt,
                            note="PC 指本条指令的地址。" + ("memory[a] 表示地址 a 处的整字。" if kind in ("push", "save", "predec") else ""))

    # ------------------------------------------------------------ 运算
    def alu(self):
        lv = self.level
        ops = ALU_R + (ALU_I if lv >= 1 else [])
        if self.points:
            hit = [o for o in ops if o["point"] in self.points]
            if hit:
                ops = hit
        cands = [o for o in ops if o["level"] <= max(1, lv)]
        weights = [1 + (o["level"] == lv) * 2 for o in cands]
        o = self.rng.choices(cands, weights)[0]
        allops = ALU_R + ALU_I
        oi = self.choose("op", "运算", [(i, x["label"]) for i, x in enumerate(allops)], allops.index(o))
        o = allops[oi]
        variant = {}
        if o.get("variants") and len(o["variants"]) > 1:
            vi = self.choose("variant", "变体", [(i, o["vlabel"](v)) for i, v in enumerate(o["variants"])],
                             self.rng.randrange(len(o["variants"])))
            variant = o["variants"][vi]
        elif o.get("variants"):
            variant = o["variants"][0]
        if o.get("cond"):
            pool = BINARY if o["cond"] == 2 else UNARY
            cond = self.choose_cond("条件", [c for c in pool if not c.pre_rtl and not c.pre_dsl], lv)
            variant = dict(variant, cond=cond)
        nm = self.name(o["name"](variant))
        if o["type"] == "R":
            syntax = f"{nm} {o['ops']}"
            pattern = f"000000 rs {'rt' if 'rt' in o['ops'] else '00000'} rd 00000 {_bin(self.fn(), 6)}"
        else:
            syntax = f"{nm} rt, rs, imm"
            pattern = f"{_bin(self.op(), 6)} rs rt imm16"
        body, rtl, desc = o["build"](variant)
        params = "cpu, " + ", ".join(p for p in ("rd", "rs", "rt", "imm") if re.search(rf"\b{p}\b", syntax.partition(' ')[2]))
        title = f"{nm}：{o['title'](variant)}"
        self.impl = dict(kind="alu", fmt=o["type"], build=o["build"].__name__, cond_write=o["build"] in (_mov_build, _addow_build),
                         variant={k: v for k, v in variant.items() if k != "cond"})
        return self._finish("alu", nm, syntax, pattern, params, body, rtl, desc, title, [o["point"]], o["level"], o["type"], note=o.get("note", ""))

    # ------------------------------------------------------------ 读内存
    def load(self):
        lv = self.level
        rules = ["cond", "cond31"] + (["dest", "condbase", "rot", "acc", "more1"] if lv >= 2 else [])
        if "动态目的寄存器" in self.points:
            rules = ["dest"]
        if "条件写回" in self.points:
            rules = ["cond", "cond31", "condbase", "acc"]
        rule = self.choose("rule", "写回", [("cond", "满足才写 rt"), ("cond31", "满足写 rt，否则写 $31"),
                                           ("condbase", "满足写 rt，否则写 base"), ("dest", "读数决定目的寄存器"),
                                           ("rot", "按地址低位循环右移"), ("acc", "不溢出才累加到 rt"),
                                           ("more1", "取 1 更多的半字")], self.rng.choice(rules))
        word_only = rule in ("rot", "more1")             # 这两种规则只对整字有意义
        width = "w" if word_only else self.choose("width", "读多宽", [("w", "字"), ("h", "半字"), ("b", "字节")],
                                                     self.rng.choice(["w", "w", "h", "b"] if lv >= 2 else ["w", "h"]))
        sign = width == "w" or self.rng.random() < 0.6
        if width != "w":
            sign = self.choose("sign", "扩展", [(True, "符号扩展"), (False, "零扩展")], sign)
        addr_mode = "plain" if word_only else self.choose(
            "addr", "地址", [("plain", "base + offset"), ("scaled", "base + offset×4"), ("floor", "低两位清零")],
            self.rng.choice(["plain", "plain", "floor", "scaled"] if lv >= 2 else ["plain"]))
        size = {"w": 4, "h": 2, "b": 1}[width]
        A = "vAddr"
        pre_d = [{"plain": "addr = u32(R[base] + offset)",
                  "scaled": "addr = u32(R[base] + offset * 4)",
                  "floor": "addr = u32(R[base] + offset) & 0xfffffffc"}[addr_mode]]
        pre_r = [{"plain": "vAddr ← GPR[base] + sign_extend(offset)",
                  "scaled": "vAddr ← GPR[base] + sign_extend(offset || 0^{2})",
                  "floor": "vAddr ← (GPR[base] + sign_extend(offset))_{31..2} || 0^{2}"}[addr_mode]]
        addr_zh = {"plain": "有效地址为 base 加符号扩展的 offset", "scaled": "offset 以字为单位：有效地址为 base 加上符号扩展的 offset 左移两位",
                   "floor": "把 base 加符号扩展的 offset 的最低两位清零作为地址"}[addr_mode]
        if size == 4:
            pre_d.append("data = cpu.load(addr, 4)")
            pre_r.append("data ← memory[vAddr]" if addr_mode != "plain" else "data ← memory[vAddr_{31..2} || 0^{2}]")
            if addr_mode == "plain":
                pre_d[-1] = "data = cpu.load(addr & 0xfffffffc, 4)"
                addr_zh += "，读取该地址所在的整字（地址低两位不参与选择）"
            data_zh = "读出的字"
        else:
            ext, ext_rtl = ("sext", "sign_extend") if sign else ("zext", "zero_extend")
            bitsw = size * 8
            pre_d.append(f"raw = cpu.load(addr, {size})")
            pre_d.append(f"data = sext(raw, {bitsw})" if sign else "data = raw")      # load 读出的已经是零扩展的值
            if size == 2:
                pre_r += ["memword ← memory[vAddr_{31..2} || 0^{2}]", "half ← vAddr_{1}",
                          "raw ← memword_{15+16*half..16*half}", f"data ← {ext_rtl}(raw)"]
            else:
                pre_r += ["memword ← memory[vAddr_{31..2} || 0^{2}]", "byte ← vAddr_{1..0}",
                          "raw ← memword_{7+8*byte..8*byte}", f"data ← {ext_rtl}(raw)"]
            data_zh = f"读出的{'半字' if size == 2 else '字节'}{'符号' if sign else '零'}扩展后的值"
            if size == 2 and addr_mode == "plain":
                addr_zh += "（题目保证地址是 2 的倍数）"
        if size == 4 and addr_mode == "plain":
            pass
        elif size == 4:
            addr_zh += "（题目保证地址是 4 的倍数）" if addr_mode == "scaled" else ""
        pool = [c for c in UNARY if not c.pre_rtl and c.key != "ez"]           # 读数为 0 才写回：写回值必然是 0，没有意义
        if size < 4:
            pool = [c for c in pool if c.key != "mo"]                          # 最多 16 个 1，永远不成立
            if not sign:                                                      # 零扩展后恒非负：符号条件没有意义
                pool = [c for c in pool if c.key not in ("gez", "gtz", "lez", "ltz", "hz")]
        cond = self.choose_cond("条件", pool, lv) if rule in ("cond", "cond31", "condbase") else None
        body = list(pre_d)
        rtl = list(pre_r)
        frag = {"w": "lw", "h": "lh", "b": "lb"}[width] + ("" if sign or width == "w" else "u")
        if rule == "rot":
            body += ["s = 8 * (addr & 3)", "cpu.set_reg(rt, u32((data >> s) | (data << (32 - s))))"]
            rtl += ["s ← vAddr_{1..0} || 0^{3}", "if s = 0 then", "    GPR[rt] ← data", "else",
                    "    GPR[rt] ← data_{s-1..0} || data_{31..s}", "endif"]
            nm = self.name("lwrr")
            desc = f"{addr_zh}。把读出的字循环右移 8 × k 位写入 rt，k 是有效地址的最低两位。"
            pts, title = ["字节操作"], f"{nm}：按地址低位循环右移"
        elif rule == "more1":
            body += ["low = data & 0xffff", "high = data >> 16", "cpu.set_reg(rt, sext(low if ones(low) >= ones(high) else high, 16))"]
            rtl += ["low ← data_{15..0}", "high ← data_{31..16}", "if popcount(low) ≥ popcount(high) then",
                    "    GPR[rt] ← sign_extend(low)", "else", "    GPR[rt] ← sign_extend(high)", "endif"]
            nm = self.name("lwhm")
            desc = f"{addr_zh}。比较读出的字的高、低两个半字中 1 的个数，取 1 较多的那个（一样多时取低半字），符号扩展后写入 rt。"
            pts, title = ["1 的个数"], f"{nm}：取 1 更多的半字"
        elif rule == "acc":
            body += ["t = signed(R[rt]) + signed(data)", "if -0x80000000 <= t <= 0x7fffffff:", "    cpu.set_reg(rt, t)"]
            rtl += ["temp ← (GPR[rt]_{31} || GPR[rt]) + (data_{31} || data)", "if temp_{32} = temp_{31} then",
                    "    GPR[rt] ← temp_{31..0}", "endif"]
            nm = self.name(frag + "ac")
            desc = f"{addr_zh}。记{data_zh}为 data，把旧 rt 与 data 按有符号数相加：没有溢出时把和写入 rt，溢出时不写任何寄存器。"
            pts, title = ["溢出判断", "条件写回"], f"{nm}：不溢出才累加"
        elif rule == "dest":
            how = self.choose("how", "目的编号", [("low", "读数低五位"), ("xor", "读数异或 rt"), ("add", "读数加 rt")],
                              self.rng.choice(["low", "xor", "add"]))
            expr = {"low": "data & 31", "xor": "(data ^ R[rt]) & 31", "add": "(data + R[rt]) & 31"}[how]
            expr_r = {"low": "data_{4..0}", "xor": "(data ⊕ GPR[rt])_{4..0}", "add": "(data + GPR[rt])_{4..0}"}[how]
            expr_zh = {"low": f"{data_zh}的最低五位", "xor": f"{data_zh}与旧 rt 按位异或后的最低五位",
                       "add": f"{data_zh}与旧 rt 相加后的最低五位"}[how]
            body.append(f"cpu.set_reg({expr}, data)")
            rtl.append(f"GPR[{expr_r}] ← data")
            nm = self.name(frag + {"low": "d", "xor": "xd", "add": "ad"}[how])
            desc = f"{addr_zh}。以{expr_zh}作为目的寄存器编号，把{data_zh}写入该寄存器。"
            pts = ["动态目的寄存器"]
            title = f"{nm}：读数决定目的寄存器"
        else:
            zh_c, dsl_c, rtl_c, _, _ = cond.render("data", None, "data", None, za="data")
            alt = {"cond": None, "cond31": ("31", "GPR[31]", "31 号寄存器"), "condbase": ("base", "GPR[base]", "base 寄存器")}[rule]
            body.append(f"if {dsl_c}:")
            body.append("    cpu.set_reg(rt, data)")
            rtl.append(f"if {rtl_c} then")
            rtl.append("    GPR[rt] ← data")
            if alt:
                body += ["else:", f"    cpu.set_reg({alt[0]}, data)"]
                rtl += ["else", f"    {alt[1]} ← data"]
            rtl.append("endif")
            nm = self.name(frag + cond.frag + {"cond": "", "cond31": "r", "condbase": "b"}[rule])
            if alt:
                desc = f"{addr_zh}。记{data_zh}为 data。若 {zh_c}，把 data 写入 rt；否则写入 {alt[2]}。"
            else:
                desc = f"{addr_zh}。记{data_zh}为 data。若 {zh_c}，把 data 写入 rt；否则不写任何寄存器。"
            pts = ["条件写回", cond.point]
            title = f"{nm}：{'按条件选择目的寄存器' if alt else '满足条件才写回'}"
        if size < 4:
            pts.append("符号扩展" if sign else "零扩展")
        params = "cpu, rt, base, offset"
        level = min(3, 1 + (rule in ("dest", "condbase")) + (size < 4 or addr_mode != "plain"))
        self.impl = dict(kind="load", size=size, sign=sign, addr=addr_mode, rule=rule)
        return self._finish("load", nm, f"{nm} rt, offset(base)", f"{_bin(self.op(), 6)} base rt offset16", params,
                            body, rtl, desc, title, pts, level, "I",
                            note="memory[a] 表示地址 a 处的整字（a 是 4 的倍数）。")

    # ------------------------------------------------------------ 写内存
    def store(self):
        lv = self.level
        kinds = ["condw", "condh", "condb"] + (["trans", "oldcond", "rot", "upd"] if lv >= 2 else [])
        if "条件写内存" in self.points:
            kinds = ["condw", "condh", "condb", "oldcond"]
        if "写内存变换" in self.points:
            kinds = ["trans", "rot"]
        kind = self.choose("kind", "形式", [("condw", "满足才写字"), ("condh", "满足才写半字"), ("condb", "满足才写字节"),
                                           ("trans", "变换后写字"), ("oldcond", "按内存原值决定"),
                                           ("rot", "按地址低位循环移位后写"), ("upd", "写完更新 base")], self.rng.choice(kinds))
        body = ["addr = u32(R[base] + offset)"]
        rtl = ["vAddr ← GPR[base] + sign_extend(offset)"]
        if kind in ("condw", "condh", "condb"):
            size = {"condw": 4, "condh": 2, "condb": 1}[kind]
            cond = self.choose_cond("条件", [c for c in UNARY if not c.pre_rtl], lv)
            zh_c, dsl_c, rtl_c, _, _ = cond.render("R[rt]", None, "GPR[rt]", None)
            body += [f"if {dsl_c}:", f"    cpu.store(addr, {size}, R[rt])"]
            if size == 4:
                rtl += [f"if {rtl_c} then", "    memory[vAddr] ← GPR[rt]", "endif"]
                what = "rt 的整字"
            elif size == 2:
                rtl += [f"if {rtl_c} then", "    memory[vAddr]_{15..0} ← GPR[rt]_{15..0}", "endif"]
                what = "rt 的低 16 位"
            else:
                rtl += [f"if {rtl_c} then", "    memory[vAddr]_{7..0} ← GPR[rt]_{7..0}", "endif"]
                what = "rt 的低 8 位"
            nm = self.name({4: "sw", 2: "sh", 1: "sb"}[size] + cond.frag)
            unit = {4: "字（题目保证地址是 4 的倍数）", 2: "半字（题目保证地址是 2 的倍数），只修改这两个字节", 1: "字节，只修改这一个字节"}[size]
            desc = f"有效地址为 base 加符号扩展的 offset。若 {zh_c}，把{what}写到该地址处的{unit}；否则不写内存。本指令不写寄存器。"
            pts = ["条件写内存", cond.point]
            title = f"{nm}：满足条件才写内存"
            level = 1 + (cond.level >= 2) + (size < 4 and lv >= 2)
        elif kind == "trans":
            t = self.choose("trans", "变换", [("swaph", "交换高低半字"), ("rev", "字节倒序"), ("rot", "按 1 的个数循环左移")],
                            self.rng.choice(["swaph", "rev", "rot"]))
            if t == "swaph":
                body += ["v = ((R[rt] & 0xffff) << 16) | (R[rt] >> 16)", "cpu.store(addr, 4, v)"]
                rtl += ["memory[vAddr] ← GPR[rt]_{15..0} || GPR[rt]_{31..16}"]
                nm, zh = self.name("swsh"), "交换 rt 的高低半字后"
            elif t == "rev":
                body += ["v = ((R[rt] & 0xff) << 24) | (((R[rt] >> 8) & 0xff) << 16) | (((R[rt] >> 16) & 0xff) << 8) | (R[rt] >> 24)",
                         "cpu.store(addr, 4, v)"]
                rtl += ["memory[vAddr] ← GPR[rt]_{7..0} || GPR[rt]_{15..8} || GPR[rt]_{23..16} || GPR[rt]_{31..24}"]
                nm, zh = self.name("swbr"), "把 rt 的四个字节倒序排列后"
            else:
                body += ["s = ones(R[rt]) & 31", "v = u32((R[rt] << s) | (R[rt] >> (32 - s)))", "cpu.store(addr, 4, v)"]
                rtl += ["s ← popcount(GPR[rt])_{4..0}", "if s = 0 then", "    memory[vAddr] ← GPR[rt]", "else",
                        "    memory[vAddr] ← GPR[rt]_{31-s..0} || GPR[rt]_{31..32-s}", "endif"]
                nm, zh = self.name("swro"), "把 rt 循环左移（位数为 rt 中 1 的个数的最低五位）后"
            desc = f"有效地址为 base 加符号扩展的 offset（题目保证是 4 的倍数）。{zh}写入该地址处的整字。本指令不写寄存器。"
            pts = ["写内存变换"]
            title = f"{nm}：变换后写内存"
            level = 2
        elif kind == "rot":
            body += ["s = 8 * (addr & 3)", "cpu.store(addr & 0xfffffffc, 4, u32((R[rt] >> s) | (R[rt] << (32 - s))))"]
            rtl += ["s ← vAddr_{1..0} || 0^{3}", "if s = 0 then", "    memory[vAddr_{31..2} || 0^{2}] ← GPR[rt]", "else",
                    "    memory[vAddr_{31..2} || 0^{2}] ← GPR[rt]_{s-1..0} || GPR[rt]_{31..s}", "endif"]
            nm = self.name("swrr")
            desc = ("有效地址为 base 加符号扩展的 offset（不要求对齐）。把 rt 循环右移 8 × k 位（k 是有效地址的最低两位），"
                    "写到有效地址所在的那个整字（地址低两位清零）。本指令不写寄存器。")
            pts, title, level = ["写内存变换", "字节操作"], f"{nm}：按地址低位循环移位后写", 2
        elif kind == "upd":
            body += ["cpu.store(addr, 4, R[rt])", "cpu.set_reg(base, addr)"]
            rtl += ["memory[vAddr] ← GPR[rt]", "GPR[base] ← vAddr"]
            nm = self.name("swub")
            desc = ("有效地址为 base 加符号扩展的 offset（题目保证是 4 的倍数）。把 rt 写到该地址处的整字，同时把这个有效地址写回 base。"
                    "rt 和 base 是同一个寄存器时，写入内存的是旧值。")
            pts, title, level = ["写内存变换", "隐含写寄存器"], f"{nm}：写内存并更新 base", 2
        else:
            cond = self.choose_cond("条件", [c for c in UNARY if not c.pre_rtl], lv)
            zh_c, dsl_c, rtl_c, _, _ = cond.render("old", None, "old", None, za="old")
            body += ["old = cpu.load(addr, 4)", f"if {dsl_c}:", "    cpu.store(addr, 4, R[rt])"]
            rtl += ["old ← memory[vAddr]", f"if {rtl_c} then", "    memory[vAddr] ← GPR[rt]", "endif"]
            nm = self.name("sw" + cond.frag + "m")
            desc = (f"有效地址为 base 加符号扩展的 offset（题目保证是 4 的倍数）。先读出该地址处原来的字 old，"
                    f"若 {zh_c}，把 rt 写到该地址；否则不写内存。本指令不写寄存器。")
            pts = ["条件写内存", cond.point]
            title = f"{nm}：按内存原值决定是否写入"
            level = 3
        self.impl = dict(kind="store", form=kind, trans=self.made.get("trans"),
                         size={"condw": 4, "condh": 2, "condb": 1}.get(kind, 4))
        return self._finish("store", nm, f"{nm} rt, offset(base)", f"{_bin(self.op(), 6)} base rt offset16",
                            "cpu, rt, base, offset", body, rtl, desc, title, pts, min(3, level), "I",
                            note="memory[a] 表示地址 a 处的整字；memory[a]_{15..0}、memory[a]_{7..0} 分别表示从地址 a 开始的半字、字节，只写这一部分时其余字节保持不变。")

    # ------------------------------------------------------------ 乘除
    def mdu(self):
        if self.stage not in ("P6", "P7"):
            raise ValueError("乘除类题目需要 P6 及以后（有 HI / LO）")
        lv = self.level
        ops = [o for o in MDU if o["level"] <= max(1, lv)]
        weights = [1 + (o["level"] == lv) * 2 for o in ops]
        o = self.rng.choices(ops, weights)[0]
        o = MDU[self.choose("op", "运算", [(i, x["label"]) for i, x in enumerate(MDU)], MDU.index(o))]
        variant = {}
        if o.get("cond"):                       # rs 为 0 时乘积恒为 0，这个条件没有意义
            variant["cond"] = self.choose_cond("条件", [c for c in UNARY if not c.pre_rtl and c.key not in ("ez", "lez")], lv)
        nm = self.name(o["name"](variant))
        body, rtl, desc = o["build"](variant)
        self.impl = dict(kind="mdu", build=o["build"].__name__)
        operands = o.get("ops", "rs, rt")
        fn = self.fn()
        rt_f = "rt" if "rt" in operands else "00000"
        rs_f = "rs" if "rs" in operands else "00000"
        pattern = f"000000 {rs_f} {rt_f} 00000 00000 {_bin(fn, 6)}"
        params = "cpu" + "".join(f", {p}" for p in ("rs", "rt") if p in operands)
        return self._finish("mdu", nm, f"{nm} {operands}".strip(), pattern, params, body, rtl, desc, f"{nm}：{o['title'](variant)}",
                            [o["point"]], o["level"], "R", note="HI、LO 是乘除部件的两个 32 位寄存器；本指令不写通用寄存器。")

    def _finish(self, typ, nm, syntax, pattern, params, body, rtl, desc, title, points, level, fmt, note=""):
        decl = f'@instr("{syntax}", "{pattern}")\ndef {nm}({params}):\n' + "\n".join(_indent(body)) + "\n"
        funcs = [d for f, d in FUNC_DEFS.items() if f in "\n".join(rtl)]
        impl = getattr(self, "impl", {})
        notes, hard = impl_notes(self.stage, impl)
        if typ == "mdu":                                   # 乘除：题面要写明延迟
            desc += " " + MDU_LATENCY.get(impl.get("build"), "")
        return Problem(type=typ, type_name=TYPE_NAMES[typ], stage=self.stage, name=nm, syntax=syntax, pattern=pattern,
                       format=fmt, decl=decl, rtl="\n".join(rtl), description=desc.strip(), title=title,
                       points=[p for p in dict.fromkeys(points) if p], level=max(level, hard), note=note, funcs=funcs,
                       impl=notes, knobs=self.knobs, opts=dict(self.made))


def _title_branch(cond, link, likely, style):
    t = {"gez": "非负跳转", "gtz": "正数跳转", "lez": "非正跳转", "ltz": "负数跳转", "ez": "为零跳转", "nz": "非零跳转",
         "odd": "奇数跳转", "even": "偶数跳转", "po": "1 的个数为奇数跳转", "pe": "1 的个数为偶数跳转", "mo": "1 比 0 多跳转",
         "hz": "高半字为零跳转", "pw": "2 的幂跳转", "lzo": "前导零个数为奇数跳转", "eq": "相等跳转", "ne": "不等跳转",
         "lt": "有符号小于跳转", "ge": "有符号大于等于跳转", "ltu": "无符号小于跳转", "geu": "无符号大于等于跳转",
         "ov": "加法溢出跳转", "no": "加法不溢出跳转", "on": "和为零跳转", "sn": "和为负跳转", "par": "异或偶校验跳转",
         "mo2": "1 更多跳转", "tze": "后导零相同跳转", "lze": "前导零相同跳转", "dj": "按位不相交跳转",
         "hle": "低半字无符号小于等于跳转", "r6": "连续 6 个 1 跳转", "hs": "高低半字相同跳转",
         "sub": "按位包含跳转", "lbe": "最低字节相同跳转"}[cond.key]
    if style == "reg":
        t = t.replace("跳转", "跳到寄存器")
    if link == "always":
        t += "，总是链接"
    elif link == "taken":
        t += "，跳转才链接"
    if likely:
        t += "，否则清空延迟槽"
    return t


# ---------------------------------------------------------------- 运算积木（R 型 rd, rs, rt / I 型 rt, rs, imm）

def _count_build(v):
    op, what = v["op"], v["what"]
    pyop = {"and": "R[rs] & R[rt]", "or": "R[rs] | R[rt]", "xor": "R[rs] ^ R[rt]", "nor": "~(R[rs] | R[rt]) & 0xffffffff"}[op]
    rtlop = {"and": "GPR[rs] & GPR[rt]", "or": "GPR[rs] | GPR[rt]", "xor": "GPR[rs] ⊕ GPR[rt]", "nor": "bitwise_not(GPR[rs] | GPR[rt])"}[op]
    zhop = {"and": "按位与", "or": "按位或", "xor": "按位异或", "nor": "按位或非"}[op]
    if what == "ones":
        return ([f"cpu.set_reg(rd, ones({pyop}))"], [f"GPR[rd] ← zero_extend(popcount({rtlop}))"],
                f"统计 rs 与 rt {zhop}后结果中 1 的个数，零扩展写入 rd。")
    return ([f"cpu.set_reg(rd, 32 - ones({pyop}))"], [f"GPR[rd] ← zero_extend(32 - popcount({rtlop}))"],
            f"统计 rs 与 rt {zhop}后结果中 0 的个数，零扩展写入 rd。")


def _sel_build(v):
    c = v["cond"]
    zh_c, dsl_c, rtl_c, _, _ = c.render("R[rs]", "R[rt]", "GPR[rs]", "GPR[rt]")
    return ([f"if {dsl_c}:", "    cpu.set_reg(rd, R[rs])", "else:", "    cpu.set_reg(rd, R[rt])"],
            [f"if {rtl_c} then", "    GPR[rd] ← GPR[rs]", "else", "    GPR[rd] ← GPR[rt]", "endif"],
            f"若 {zh_c}，把 rs 的值写入 rd；否则把 rt 的值写入 rd。")


def _mov_build(v):
    c = v["cond"]
    zh_c, dsl_c, rtl_c, _, _ = c.render("R[rt]", None, "GPR[rt]", None)
    return ([f"if {dsl_c}:", "    cpu.set_reg(rd, R[rs])"],
            [f"if {rtl_c} then", "    GPR[rd] ← GPR[rs]", "endif"],
            f"若 {zh_c}，把 rs 的值写入 rd；否则不写任何寄存器。")


def _sat_build(v):
    op = v["op"]
    s = "+" if op == "add" else "-"
    zh = "加" if op == "add" else "减"
    return ([f"t = signed(R[rs]) {s} signed(R[rt])", "cpu.set_reg(rd, min(0x7fffffff, max(-0x80000000, t)))"],
            [f"temp ← (GPR[rs]_{{31}} || GPR[rs]) {s} (GPR[rt]_{{31}} || GPR[rt])",
             "if temp_{32} = temp_{31} then", "    GPR[rd] ← temp_{31..0}",
             "else", "    if temp_{32} = 1 then", "        GPR[rd] ← 1 || 0^{31}", "    else", "        GPR[rd] ← 0 || 1^{31}",
             "    endif", "endif"],
            f"把 rs 与 rt 当作有符号数相{zh}。结果没有溢出时写入 rd；正溢出时写入最大正数 0x7fffffff，负溢出时写入最小负数 0x80000000。")


def _absd_build(v):
    if v["sign"]:
        return (["cpu.set_reg(rd, abs(signed(R[rs]) - signed(R[rt])))"],
                ["a ← GPR[rs]_{31} || GPR[rs]", "b ← GPR[rt]_{31} || GPR[rt]", "if a ≥ b then", "    temp ← a - b",
                 "else", "    temp ← b - a", "endif", "GPR[rd] ← temp_{31..0}"],
                "把 rs 与 rt 当作有符号数，求两数之差的绝对值，结果的低 32 位写入 rd。")
    return (["cpu.set_reg(rd, abs(R[rs] - R[rt]))"],
            ["if (0 || GPR[rs]) ≥ (0 || GPR[rt]) then", "    GPR[rd] ← GPR[rs] - GPR[rt]", "else", "    GPR[rd] ← GPR[rt] - GPR[rs]", "endif"],
            "把 rs 与 rt 当作无符号数，求两数之差的绝对值写入 rd。")


def _avg_build(v):
    if v["sign"]:
        return (["cpu.set_reg(rd, (signed(R[rs]) + signed(R[rt])) >> 1)"],
                ["temp ← (GPR[rs]_{31} || GPR[rs]) + (GPR[rt]_{31} || GPR[rt])", "GPR[rd] ← temp_{32..1}"],
                "把 rs 与 rt 当作有符号数求和（不丢失进位），再算术右移一位（向负无穷取整），写入 rd。")
    return (["cpu.set_reg(rd, (R[rs] + R[rt]) >> 1)"],
            ["temp ← (0 || GPR[rs]) + (0 || GPR[rt])", "GPR[rd] ← temp_{32..1}"],
            "把 rs 与 rt 当作无符号数求和（保留第 33 位进位），再右移一位，写入 rd。")


def _rot_build(v):
    by, d = v["by"], v["dir"]
    amt_py = "R[rt] & 31" if by == "reg" else "ones(R[rt]) & 31"
    amt_r = "GPR[rt]_{4..0}" if by == "reg" else "popcount(GPR[rt])_{4..0}"
    amt_zh = "rt 的最低五位" if by == "reg" else "rt 中 1 的个数的最低五位"
    if d == "l":
        py = "u32((R[rs] << s) | (R[rs] >> (32 - s)))"
        r = "GPR[rs]_{31-s..0} || GPR[rs]_{31..32-s}"
    else:
        py = "u32((R[rs] >> s) | (R[rs] << (32 - s)))"
        r = "GPR[rs]_{s-1..0} || GPR[rs]_{31..s}"
    return ([f"s = {amt_py}", f"cpu.set_reg(rd, {py})"],
            [f"s ← {amt_r}", "if s = 0 then", "    GPR[rd] ← GPR[rs]", "else", f"    GPR[rd] ← {r}", "endif"],
            f"把 rs 循环{'左' if d == 'l' else '右'}移，移动的位数为{amt_zh}，结果写入 rd。")


def _cmp3_build(v):
    if v["sign"]:
        c1, c2, r1, r2, zh = "signed(R[rs]) > signed(R[rt])", "signed(R[rs]) < signed(R[rt])", "GPR[rs] > GPR[rt]", "GPR[rs] < GPR[rt]", "有符号"
    else:
        c1, c2, r1, r2, zh = "R[rs] > R[rt]", "R[rs] < R[rt]", "(0 || GPR[rs]) > (0 || GPR[rt])", "(0 || GPR[rs]) < (0 || GPR[rt])", "无符号"
    return ([f"if {c1}:", "    cpu.set_reg(rd, 1)", f"elif {c2}:", "    cpu.set_reg(rd, 0xffffffff)", "else:", "    cpu.set_reg(rd, 0)"],
            [f"if {r1} then", "    GPR[rd] ← 1", "else", f"    if {r2} then", "        GPR[rd] ← 1^{32}", "    else",
             "        GPR[rd] ← 0", "    endif", "endif"],
            f"把 rs 与 rt 按{zh}数比较：rs 较大时 rd 写 1，较小时写 −1（32 位全 1），相等时写 0。")


def _cbe_build(v):
    return (["n = 0", "for i in range(4):", "    if ((R[rs] >> (8 * i)) & 255) == ((R[rt] >> (8 * i)) & 255):", "        n += 1",
             "cpu.set_reg(rd, n)"],
            ["n ← 0", "for i in 0 .. 3", "    if GPR[rs]_{8*i+7..8*i} = GPR[rt]_{8*i+7..8*i} then", "        n ← n + 1", "    endif",
             "endfor", "GPR[rd] ← zero_extend(n)"],
            "把 rs 与 rt 各分成 4 个字节，统计相同位置上字节相等的对数（0 到 4），写入 rd。")


def _cto_build(v):
    if v["what"] == "cto":
        return (["n = 0", "while n < 32 and (R[rs] >> n) & 1:", "    n += 1", "cpu.set_reg(rd, n)"],
                ["n ← 0", "while n < 32 and GPR[rs]_{n} = 1", "    n ← n + 1", "endwhile", "GPR[rd] ← zero_extend(n)"],
                "从 rs 的最低位开始向高位统计连续 1 的个数（遇到第一个 0 停止，全 1 时为 32），写入 rd。")
    return (["cpu.set_reg(rd, clz(R[rs] ^ R[rt]))"],
            ["GPR[rd] ← zero_extend(count_leading_zeros(GPR[rs] ⊕ GPR[rt]))"],
            "求 rs 与 rt 从最高位开始连续相同的位数（即两数按位异或后的前导 0 个数，两数相等时为 32），写入 rd。")


def _gray_build(v):
    return (["cpu.set_reg(rd, R[rs] ^ (R[rs] >> 1))"],
            ["GPR[rd] ← GPR[rs] ⊕ (0 || GPR[rs]_{31..1})"],
            "把 rs 当作无符号二进制数转换为格雷码：结果等于 rs 与 rs 逻辑右移一位的按位异或，写入 rd。")


def _addow_build(v):
    return (["t = signed(R[rs]) + signed(R[rt])", "if -0x80000000 <= t <= 0x7fffffff:", "    cpu.set_reg(rd, t)"],
            ["temp ← (GPR[rs]_{31} || GPR[rs]) + (GPR[rt]_{31} || GPR[rt])", "if temp_{32} = temp_{31} then",
             "    GPR[rd] ← temp_{31..0}", "endif"],
            "把 rs 与 rt 当作有符号数相加。没有溢出时把和写入 rd；溢出时不写任何寄存器（也不产生异常）。")


def _bmaxu_build(v):
    f = "max" if v["max"] else "min"
    zh = "较大" if v["max"] else "较小"
    cmp = ">=" if v["max"] else "<="
    return (["r = 0", "for i in range(4):", "    x = (R[rs] >> (8 * i)) & 255", "    y = (R[rt] >> (8 * i)) & 255",
             f"    r = r | ({f}(x, y) << (8 * i))", "cpu.set_reg(rd, r)"],
            ["for i in 0 .. 3", "    x ← GPR[rs]_{8*i+7..8*i}", "    y ← GPR[rt]_{8*i+7..8*i}",
             f"    if (0 || x) {'≥' if v['max'] else '≤'} (0 || y) then", "        GPR[rd]_{8*i+7..8*i} ← x", "    else",
             "        GPR[rd]_{8*i+7..8*i} ← y", "    endif", "endfor"],
            f"把 rs、rt 各分成 4 个字节，同一位置的两个字节按无符号数取{zh}者，拼成结果写入 rd。")


def _win8_build(v):
    return (["cpu.set_reg(rd, sext((R[rs] >> (R[rt] & 31)) & 255, 8))"],
            ["s ← GPR[rt]_{4..0}", "w ← (0^{32} || GPR[rs]) >> s", "GPR[rd] ← sign_extend(w_{7..0})"],
            "取 rs 从第 s 位开始的 8 位（s 为 rt 的最低五位，超过第 31 位的部分补 0），符号扩展后写入 rd。")


def _rbb_build(v):
    return (["r = 0", "for i in range(32):", "    if (R[rs] >> i) & 1:", "        r = r | (1 << ((i & 0x18) + 7 - (i & 7)))",
             "cpu.set_reg(rd, r)"],
            ["for i in 0 .. 31", "    GPR[rd]_{(i & 24) + 7 - (i & 7)} ← GPR[rs]_{i}", "endfor"],
            "把 rs 的每个字节内部的 8 位前后颠倒（字节的顺序不变），结果写入 rd。")


def _insb_build(v):
    return (["cpu.set_reg(rd, (R[rs] & 0xffffff00) | (R[rt] & 0xff))"],
            ["GPR[rd] ← GPR[rs]_{31..8} || GPR[rt]_{7..0}"],
            "把 rs 的最低字节换成 rt 的最低字节，结果写入 rd。")


def _sati_build(v):
    return (["t = signed(R[rs]) + signed(imm, 16)", "cpu.set_reg(rt, min(0x7fffffff, max(-0x80000000, t)))"],
            ["t ← sign_extend(imm)", "temp ← (GPR[rs]_{31} || GPR[rs]) + (t_{31} || t)",
             "if temp_{32} = temp_{31} then", "    GPR[rt] ← temp_{31..0}", "else", "    if temp_{32} = 1 then",
             "        GPR[rt] ← 1 || 0^{31}", "    else", "        GPR[rt] ← 0 || 1^{31}", "    endif", "endif"],
            "把 rs 与符号扩展的 imm 当作有符号数相加，结果没有溢出时写入 rt；正溢出写 0x7fffffff，负溢出写 0x80000000。")


def _maxi_build(v):
    f = "max" if v["max"] else "min"
    zh = "较大" if v["max"] else "较小"
    cmp_r = "≥" if v["max"] else "≤"
    return ([f"cpu.set_reg(rt, {f}(signed(R[rs]), signed(imm, 16)))"],
            ["t ← sign_extend(imm)", f"if GPR[rs] {cmp_r} t then", "    GPR[rt] ← GPR[rs]", "else", "    GPR[rt] ← t", "endif"],
            f"把 rs 与符号扩展的 imm 按有符号数比较，取{zh}者写入 rt。")


def _xorhi_build(v):
    return (["cpu.set_reg(rt, R[rs] ^ (imm << 16))"],
            ["GPR[rt] ← GPR[rs] ⊕ (imm || 0^{16})"],
            "把 imm 放到高 16 位（低 16 位补 0），与 rs 按位异或，结果写入 rt。")


def _coi_build(v):
    return (["cpu.set_reg(rt, ones(R[rs] & imm))"],
            ["GPR[rt] ← zero_extend(popcount(GPR[rs] & zero_extend(imm)))"],
            "把 rs 与零扩展的 imm 按位与，统计结果中 1 的个数，写入 rt。")


ALU_R = [
    dict(type="R", ops="rd, rs, rt", level=1, point="1 的个数", label="统计按位运算后 1/0 的个数", vlabel=lambda v: {"and": "与", "or": "或", "xor": "异或", "nor": "或非"}[v["op"]] + ("后数 1" if v["what"] == "ones" else "后数 0"), build=_count_build,
         variants=[dict(op=o, what=w) for o in ("and", "or", "xor", "nor") for w in ("ones", "zeros")],
         name=lambda v: "c" + ("o" if v["what"] == "ones" else "z") + {"and": "a", "or": "o", "xor": "x", "nor": "n"}[v["op"]],
         title=lambda v: f"统计按位{ {'and': '与', 'or': '或', 'xor': '异或', 'nor': '或非'}[v['op']] }后 {'1' if v['what'] == 'ones' else '0'} 的个数"),
    dict(type="R", ops="rd, rs, rt", level=2, point="条件选择", label="按条件二选一", build=_sel_build, cond=2,
         name=lambda v: "sel" + v["cond"].frag, title=lambda v: "按条件选择 rs 或 rt"),
    dict(type="R", ops="rd, rs, rt", level=1, point="条件写回", label="条件传送", build=_mov_build, cond=1,
         name=lambda v: "mov" + v["cond"].frag, title=lambda v: "条件传送"),
    dict(type="R", ops="rd, rs, rt", level=2, point="溢出判断", label="饱和加减", vlabel=lambda v: "加法" if v["op"] == "add" else "减法", build=_sat_build, variants=[dict(op="add"), dict(op="sub")],
         name=lambda v: "s" + v["op"], title=lambda v: f"饱和{'加' if v['op'] == 'add' else '减'}法"),
    dict(type="R", ops="rd, rs, rt", level=2, point="有符号比较", label="差的绝对值", vlabel=lambda v: "有符号" if v["sign"] else "无符号", build=_absd_build, variants=[dict(sign=True), dict(sign=False)],
         name=lambda v: "absd" + ("" if v["sign"] else "u"), title=lambda v: f"{'有' if v['sign'] else '无'}符号差的绝对值"),
    dict(type="R", ops="rd, rs, rt", level=2, point="溢出判断", label="平均数", vlabel=lambda v: "有符号" if v["sign"] else "无符号", build=_avg_build, variants=[dict(sign=True), dict(sign=False)],
         name=lambda v: "avg" + ("" if v["sign"] else "u"), title=lambda v: f"{'有' if v['sign'] else '无'}符号平均数"),
    dict(type="R", ops="rd, rs, rt", level=2, point="循环移位", label="循环移位", vlabel=lambda v: ("左移" if v["dir"] == "l" else "右移") + ("，位数取 rt 低五位" if v["by"] == "reg" else "，位数取 1 的个数"), build=_rot_build,
         variants=[dict(by=b, dir=d) for b in ("reg", "ones") for d in ("l", "r")],
         name=lambda v: ("rot" if v["by"] == "reg" else "ro") + v["dir"] + ("" if v["by"] == "reg" else "o"),
         title=lambda v: f"循环{'左' if v['dir'] == 'l' else '右'}移" + ("（位数取 1 的个数）" if v["by"] == "ones" else "")),
    dict(type="R", ops="rd, rs, rt", level=2, point="有符号比较", label="三态比较", vlabel=lambda v: "有符号" if v["sign"] else "无符号", build=_cmp3_build, variants=[dict(sign=True), dict(sign=False)],
         name=lambda v: "cmp" + ("s" if v["sign"] else "u"), title=lambda v: f"三态{'有' if v['sign'] else '无'}符号比较"),
    dict(type="R", ops="rd, rs, rt", level=2, point="字节操作", label="统计相等字节", build=_cbe_build, name=lambda v: "cbe",
         title=lambda v: "统计相等字节"),
    dict(type="R", ops="rd, rs", level=2, point="前导/后导零", label="统计末尾连续的 1", build=_cto_build, variants=[dict(what="cto")],
         name=lambda v: "cto", title=lambda v: "统计末尾连续的 1"),
    dict(type="R", ops="rd, rs, rt", level=2, point="前导/后导零", label="高位连续相同的位数", build=_cto_build, variants=[dict(what="clx")],
         name=lambda v: "clx", title=lambda v: "高位连续相同的位数"),
    dict(type="R", ops="rd, rs", level=1, point="按位运算", label="格雷码", build=_gray_build, name=lambda v: "gray", title=lambda v: "格雷码"),
    dict(type="R", ops="rd, rs, rt", level=2, point="溢出判断", label="不溢出才写回的加法", build=_addow_build, name=lambda v: "addow",
         title=lambda v: "不溢出才写回的加法"),
    dict(type="R", ops="rd, rs, rt", level=2, point="字节操作", label="逐字节取大 / 取小", vlabel=lambda v: "取大" if v["max"] else "取小",
         build=_bmaxu_build, variants=[dict(max=True), dict(max=False)], name=lambda v: "bmaxu" if v["max"] else "bminu",
         title=lambda v: f"逐字节无符号取{'大' if v['max'] else '小'}"),
    dict(type="R", ops="rd, rs, rt", level=2, point="位段判断", label="8 位窗口", build=_win8_build, name=lambda v: "win",
         title=lambda v: "取 8 位窗口并符号扩展"),
    dict(type="R", ops="rd, rs", level=3, point="字节操作", label="字节内位翻转", build=_rbb_build, name=lambda v: "rbb",
         title=lambda v: "每个字节内部位翻转"),
    dict(type="R", ops="rd, rs, rt", level=1, point="字节操作", label="替换最低字节", build=_insb_build, name=lambda v: "insb",
         title=lambda v: "替换最低字节"),
]

ALU_I = [
    dict(type="I", level=2, point="溢出判断", label="饱和加立即数", build=_sati_build, name=lambda v: "sati", title=lambda v: "饱和加立即数"),
    dict(type="I", level=2, point="有符号比较", label="与立即数取大 / 取小", vlabel=lambda v: "取大" if v["max"] else "取小", build=_maxi_build, variants=[dict(max=True), dict(max=False)],
         name=lambda v: "maxi" if v["max"] else "mini", title=lambda v: f"与立即数取{'大' if v['max'] else '小'}"),
    dict(type="I", level=1, point="按位运算", label="高半字异或立即数", build=_xorhi_build, name=lambda v: "xorhi", title=lambda v: "高半字异或立即数"),
    dict(type="I", level=1, point="1 的个数", label="与立即数后数 1", build=_coi_build, name=lambda v: "coi", title=lambda v: "与立即数后数 1"),
]
for _o in ALU_R:
    _o["ops"] = _o.get("ops", "rd, rs, rt")


# ---------------------------------------------------------------- 乘除积木

def _multc_build(v):
    c = v["cond"]
    zh_c, dsl_c, rtl_c, _, _ = c.render("R[rs]", None, "GPR[rs]", None)
    return ([f"if {dsl_c}:", "    p = signed(R[rs]) * signed(R[rt])", "    cpu.set_hilo(p >> 32, p)"],
            [f"if {rtl_c} then", "    prod ← signed(GPR[rs]) * signed(GPR[rt])", "    HI ← prod_{63..32}",
             "    LO ← prod_{31..0}", "endif"],
            f"若 {zh_c}，计算 rs 与 rt 的有符号乘积，64 位结果的高 32 位写 HI、低 32 位写 LO；否则 HI、LO 保持不变。")


def _msq_build(v):
    return (["p = R[rs] * R[rs] + R[rt] * R[rt]", "cpu.set_hilo(p >> 32, p)"],
            ["prod ← (0 || GPR[rs]) * (0 || GPR[rs]) + (0 || GPR[rt]) * (0 || GPR[rt])", "HI ← prod_{63..32}", "LO ← prod_{31..0}"],
            "把 rs、rt 当作无符号数，计算 rs² + rt²，结果保留低 64 位：高 32 位写 HI，低 32 位写 LO。")


def _mabs_build(v):
    return (["v = ((cpu.hi << 32) | cpu.lo) + abs(signed(R[rs]) * signed(R[rt]))", "cpu.set_hilo(v >> 32, v)"],
            ["prod ← signed(GPR[rs]) * signed(GPR[rt])", "if prod < 0 then", "    prod ← 0 - prod", "endif",
             "acc ← (HI || LO) + prod", "HI ← acc_{63..32}", "LO ← acc_{31..0}"],
            "计算 rs 与 rt 有符号乘积的绝对值，加到 HI、LO 拼成的 64 位数上，结果保留低 64 位写回 HI、LO。")


def _hladd_build(v):
    return (["v = u32(cpu.hi + cpu.lo)", "cpu.set_hilo(v, cpu.lo ^ v)"],
            ["sum ← HI + LO", "HI ← sum", "LO ← LO ⊕ sum"],
            "把 HI 与 LO 相加，和的低 32 位写入 HI；同时把旧 LO 与这个和按位异或写入 LO。两个写入同时发生，都使用执行前的 HI、LO。")


def _divsw_build(v):
    return (["if R[rt] == 0:", "    raise ValueError(\"除数为 0\")", "cpu.set_hilo(R[rs] // R[rt], R[rs] % R[rt])"],
            ["q ← (0 || GPR[rs]) div (0 || GPR[rt])", "r ← (0 || GPR[rs]) mod (0 || GPR[rt])", "HI ← q", "LO ← r"],
            "把 rs、rt 当作无符号数相除：商写入 HI，余数写入 LO（和 divu 正好相反）。题目保证除数不为 0。")


def _dabs_build(v):
    return (["a = abs(signed(R[rs]) - signed(R[rt]))", "b = ones(R[rs] ^ R[rt]) + 1", "cpu.set_hilo(a % b, a // b)"],
            ["d ← (GPR[rs]_{31} || GPR[rs]) - (GPR[rt]_{31} || GPR[rt])", "if d < 0 then", "    d ← 0 - d", "endif",
             "n ← popcount(GPR[rs] ⊕ GPR[rt]) + 1", "LO ← (0 || d) div (0 || n)", "HI ← (0 || d) mod (0 || n)"],
            "先求 rs 与 rt 有符号差的绝对值 d，再求两数按位异或后 1 的个数加 1 得到 n（n 不会为 0）。d 除以 n 的商写入 LO，余数写入 HI。")


MDU = [
    dict(level=1, point="条件乘法", label="满足条件才乘", build=_multc_build, cond=1, name=lambda v: "mult" + v["cond"].frag,
         title=lambda v: "满足条件才做乘法"),
    dict(level=2, point="无符号乘法", label="平方和", build=_msq_build, name=lambda v: "msq", title=lambda v: "平方和"),
    dict(level=3, point="乘累加", label="乘积绝对值累加", build=_mabs_build, name=lambda v: "mabs", title=lambda v: "乘积绝对值累加"),
    dict(level=2, point="HI/LO 同时写", label="HI、LO 互相累加", build=_hladd_build, ops="", name=lambda v: "hladd", title=lambda v: "HI、LO 互相累加"),
    dict(level=1, point="无符号除法", label="商余互换的除法", build=_divsw_build, name=lambda v: "divsw", title=lambda v: "商余互换的无符号除法"),
    dict(level=3, point="除法", label="差的绝对值除以异或计数", build=_dabs_build, name=lambda v: "dabs", title=lambda v: "差的绝对值除以异或计数"),
]



# ---------------------------------------------------------------- 实现要点（助教备注）

COND_HW = {"r6": "5 级移位按位与", "ov": "33 位加法判断溢出", "no": "33 位加法判断溢出", "on": "一个 32 位加法器", "sn": "一个 32 位加法器",
           "po": "popcount（数 1 的个数）", "pe": "popcount（数 1 的个数）", "mo": "popcount（数 1 的个数）",
           "pw": "popcount（数 1 的个数）", "par": "异或后再数 1 的个数", "mo2": "两个 popcount 再比较",
           "lzo": "前导零计数", "lze": "两个前导零计数", "tze": "两个末尾零计数",
           "ltu": "无符号比较", "geu": "无符号比较", "hle": "低 16 位无符号比较"}

ALU_HW = {"_count_build": "按位运算后数 1 / 0 的个数（popcount）", "_sel_build": "比较器 + 二选一",
          "_mov_build": "条件判断 + 写使能控制", "_sat_build": "33 位加减判断溢出，再做饱和选择",
          "_absd_build": "33 位减法 + 取绝对值", "_avg_build": "33 位加法后取高 32 位",
          "_rot_build": "循环移位（桶形移位器）", "_cmp3_build": "比较器，输出 1 / −1 / 0",
          "_cbe_build": "4 组 8 位比较 + 计数", "_cto_build": "末尾连续 1 / 前导零计数",
          "_gray_build": "移位 + 异或", "_addow_build": "33 位加法判断溢出 + 写使能控制",
          "_sati_build": "33 位加法判断溢出，再做饱和选择", "_maxi_build": "有符号比较 + 二选一",
          "_xorhi_build": "立即数左移 16 位后异或", "_coi_build": "零扩展立即数按位与后 popcount",
          "_bmaxu_build": "4 组 8 位无符号比较 + 选择", "_win8_build": "右移 + 截取 8 位 + 符号扩展",
          "_rbb_build": "纯连线（每个字节内部位颠倒）", "_insb_build": "拼接"}

MDU_LATENCY = {"_multc_build": "乘除部件按 mult 处理，占用 5 个周期（条件不成立时也占用）。",
               "_msq_build": "乘除部件按 mult 处理，占用 5 个周期。",
               "_mabs_build": "乘除部件按 mult 处理，占用 5 个周期。",
               "_hladd_build": "本指令在乘除部件里只需 1 个周期（同 mthi / mtlo），但要等前面的乘除运算结束后才能执行。",
               "_divsw_build": "乘除部件按 div 处理，占用 10 个周期。",
               "_dabs_build": "乘除部件按 div 处理，占用 10 个周期。"}


def impl_notes(stage, impl):
    """按阶段写实现要点：P4 讲单周期数据通路，P5 / P6 讲流水线各级和冒险处理。
    返回 ([(小标题, 说明)], 实现难度 1–3)。"""
    if not impl:
        return [], 1
    pipe = stage in ("P5", "P6", "P7")
    k = impl["kind"]
    out, hard = [], 1
    add = out.append
    if k == "branch":
        c = impl["cond"]
        hw = COND_HW.get(c)
        if pipe:
            add(("D 级比较", f"比较器 CMP 增加这个条件的判断{('，需要 ' + hw) if hw else ''}。rs{'、rt' if ALL_COND[c].arity == 2 else ''} 在 D 级使用"
                 "（Tuse = 0），冒险处理和 beq 相同：前面是 E 级的运算类、或 E / M 级的 load 时阻塞，其余情况从 E / M 转发。"))
            if hw and any(w in hw for w in ("加法", "popcount", "零计数")):
                add(("时序", f"{hw}放在 D 级，组合路径比 beq 长；不能借用 E 级的 ALU（时间对不上）。"))
                hard = max(hard, 2)
        else:
            add(("NPC", f"NPC 增加这个条件{('（需要 ' + hw + '）') if hw else ''}，成立时 NPC = PC + 4 + offset 左移两位，否则 PC + 4。"))
        if impl["link"] == "always":
            add(("链接", "和 jal 一样：写地址选 31，写数据选 " + ("PC + 8，在 W 级写入；PC + 8 在 E 级就已就绪（Tnew = 0），后续指令直接转发。" if pipe else "PC + 4。")))
        elif impl["link"] == "taken":
            if pipe:
                add(("跳转才链接", "写不写 $31 取决于 D 级的比较结果：把结果随流水线带下去，不跳转时把 A3 置 0（或写使能置 0），"
                     "这样后面的转发和阻塞判断会自然忽略它。"))
                hard = max(hard, 2)
            else:
                add(("跳转才链接", "GRF 写使能 = 比较结果；写地址 31，写数据 PC + 4。"))
        if impl.get("likely"):
            add(("清空延迟槽", "D 级判断不跳转时，下一拍把 F/D 流水寄存器清成空指令（作废延迟槽）。注意：本周期 D 级若在阻塞，"
                 "分支还没真正判断，不能清空——阻塞优先于清空。"))
            hard = max(hard, 2)
    elif k == "jump":
        f = impl["form"]
        if f in ("push", "predec", "save"):
            data = "旧 $31（M 级才用，Tuse = 2，可从 W 转发）" if f == "save" else ("PC + 8（随流水线带到 M 级）" if pipe else "PC + 4")
            addr = "$29 − 4" if f == "predec" else "$29"
            if pipe:
                add(("跳转", "目标是 J 型伪直接地址，在 D 级算出，和 j 相同。"))
                add(("写内存", f"DM 地址 = {addr}（E 级算出，$29 的 Tuse = 1，可转发），写入数据 = {data}。"))
                add(("写 $29", "A3 = 29，写回数据 = $29 − 4，在 E 级算出，Tnew 和运算类指令相同。"
                     + ("这个 $29 − 4 同时也是 DM 地址。" if f == "predec" else "")))
            else:
                add(("数据通路", f"一个周期里完成：DM 地址 = {addr}，写数据 = {data}；GRF 写 $29 = $29 − 4；NPC 选 J 型目标。"))
            if f == "save":
                add(("主要难点", "这条指令要写两个通用寄存器（$29 和 $31），而 GRF 只有一个写口。常见做法是给 GRF 加第二个写口"
                     + ("，转发和阻塞判断也要同时考虑两个目的寄存器；或者在 D 级把它拆成两步（多阻塞一拍）。" if pipe else "。")))
                hard = 3
            else:
                hard = max(hard, 2)
            add(("隐含寄存器", "$29 不出现在写法里，译码时要固定选 29 作为读 / 写寄存器。"))
        elif f == "regl":
            to = impl.get("to") or "rt"
            if pipe:
                add(("跳转", "和 jalr 类似：rs 在 D 级使用（Tuse = 0），按 jr 的规则阻塞 / 转发。"))
                add(("链接", f"A3 = {to}，写回数据 PC + 8（Tnew = 0）。{to} 与 rs 相同时，跳转用的是 D 级读出的旧值，链接在 W 级才写，不冲突。"))
            else:
                add(("数据通路", f"NPC 选 rs 的值；GRF 写地址选 {to}，写数据 PC + 4。"))
        else:
            hw = "popcount" if impl.get("how") == "ones" else "取低两位"
            add(("跳转", f"目标 = 普通分支目标 + 修正量（{hw}后乘 4）。" + ("rs 在 D 级使用（Tuse = 0），按 beq 的规则阻塞 / 转发；"
                 "NPC 里多一个加法。" if pipe else "NPC 里多一个加法。")))
            if impl.get("link"):
                add(("链接", "写地址 31，写数据 " + ("PC + 8。" if pipe else "PC + 4。")))
            hard = max(hard, 2)
    elif k == "alu":
        hw = ALU_HW.get(impl["build"], "新运算")
        dest = "rt" if impl["fmt"] == "I" else "rd"
        if pipe:
            add(("E 级", f"ALU 增加这个运算（{hw}）。rs / rt 的 Tuse = 1，结果在 E 级产生，Tnew 和 addu 相同，原有的冒险处理不用改。"))
        else:
            add(("ALU", f"ALU 增加这个运算（{hw}），结果写入 {dest}。"))
        if impl.get("cond_write"):
            if pipe:
                add(("条件写回", f"写不写 {dest} 在 E 级才知道：不写时在 E 级把 A3 置 0，M / W 的转发就会自动跳过它；"
                     "D 级的阻塞判断无法预知，按“会写”保守处理即可（运算类在 E 级就有结果，一般不会多阻塞）。"))
            else:
                add(("条件写回", "GRF 写使能由 ALU 输出的“是否写”信号控制。"))
            hard = max(hard, 2)
        if impl["build"] in ("_sat_build", "_absd_build", "_avg_build", "_addow_build", "_sati_build"):
            add(("易错", "要用 33 位来算（最高位补符号位或 0），直接 32 位相加会丢掉溢出 / 进位信息。"))
    elif k == "load":
        size, rule = impl["size"], impl["rule"]
        if impl["addr"] != "plain":
            add(("地址", ("offset 先左移两位再加，" if impl["addr"] == "scaled" else "算出的地址低两位清零，") + "在 E 级完成。"))
        if size < 4:
            add(("取数", f"DM 读出整字后按地址低位选出{'半字' if size == 2 else '字节'}，再{'符号' if impl['sign'] else '零'}扩展"
                 + ("（放在 M 级末或 W 级）。" if pipe else "。")))
        if rule == "rot":
            add(("取数", "读出整字后按有效地址低两位循环右移，在数据处理单元里做" + ("（M 级末或 W 级），冒险处理和 lw 相同。" if pipe else "。")))
        elif rule == "more1":
            add(("取数", "读出整字后比较两个半字中 1 的个数再选择、符号扩展" + ("（M 级末或 W 级），冒险处理和 lw 相同。" if pipe else "。")))
        elif rule == "acc":
            if pipe:
                add(("累加", "要用 rt 的旧值和读出的数据相加：rt 在 M 级才用（Tuse = 2），可从 W 转发。"
                     "写不写到 M 级读出数据后才知道，不写时把 A3 置 0；之前按普通 load 对 rt 保守阻塞。"))
                hard = max(hard, 2)
            else:
                add(("累加", "读出数据和 rt 相加，33 位判断溢出，GRF 写使能由是否溢出决定。"))
        if rule == "cond":
            if pipe:
                add(("条件写回", "写不写 rt 要到 M 级读出数据后才知道。之前按普通 load 对 rt 保守阻塞（E 级 Tnew = 2）；"
                     "M 级算出不写时把 A3 置 0。"))
                hard = max(hard, 2)
            else:
                add(("条件写回", "GRF 写使能由读出的数据决定。"))
        elif rule in ("cond31", "condbase"):
            other = "$31" if rule == "cond31" else "base"
            if pipe:
                add(("目的寄存器", f"写 rt 还是写 {other}，要到 M 级读出数据后才确定。在此之前，D 级读 rt 或 {other} 的指令都要按 load 的规则阻塞"
                     "（两个候选都要查）；M 级确定后把真正的 A3 带下去，之后只从 W 转发。"))
                hard = 3
            else:
                add(("目的寄存器", f"GRF 写地址在 rt 和 {other} 之间选，由读出的数据决定。"))
        else:
            if pipe:
                add(("主要难点", "目的寄存器编号来自读出的数据，到 M 级才知道，可能是任何一个寄存器。这条指令在 E、M 级时，"
                     "D 级只要读了非 0 寄存器就得阻塞（直到它进入 W 级）；它的结果只能从 W 级转发。"))
                hard = 3
            else:
                add(("目的寄存器", "GRF 写地址来自读出的数据（低五位），需要新的写地址来源。"))
    elif k == "store":
        f = impl["form"]
        if f in ("condw", "condh", "condb"):
            add(("条件写内存", ("写不写在 M 级由 rt 的值决定：rt 在 M 级才用（Tuse = 2），可从 W 转发，不用额外阻塞；" if pipe else "写不写由 rt 的值决定：")
                 + "DM 写使能 = 原写使能 与 条件。"))
            if impl["size"] < 4:
                add(("字节使能", f"按地址低位生成字节使能，只改 {impl['size']} 个字节。"))
        elif f == "trans":
            add(("写数据变换", "写入前先对 rt 做变换，可以放在 DM 写数据端口前" + ("；rt 的 Tuse 仍为 2。" if pipe else "。")))
        elif f == "rot":
            add(("写数据变换", "写入前按有效地址低两位把 rt 循环右移，DM 地址取有效地址低两位清零" + ("；rt 的 Tuse 仍为 2。" if pipe else "。")))
        elif f == "upd":
            if pipe:
                add(("写回 base", "这条写内存指令还要写寄存器：A3 = base，写回值是有效地址（E 级 ALU 算出，Tnew 和运算类相同），"
                     "后面的指令按运算类的规则转发；DM 写数据仍是 rt（Tuse = 2）。"))
            else:
                add(("写回 base", "GRF 写地址选 base，写数据选 ALU 算出的有效地址，同时 DM 写使能有效。"))
            hard = max(hard, 2)
        else:
            add(("先读后写", "要先读出原来的字再决定写不写：DM 在同一个周期里“读出—判断—写入”，需要 DM 是组合读出（课程的 DM 一般满足）。"
                 "条件只依赖内存原值，不依赖寄存器。"))
            hard = max(hard, 2)
    elif k == "mdu":
        b = impl["build"]
        add(("乘除部件", "在乘除部件里增加该操作，" + MDU_LATENCY.get(b, "") + "部件忙时，后面的 mfhi / mflo / 乘除指令要阻塞（和 mult 相同）。"))
        if b == "_multc_build":
            add(("条件", "条件不成立时 HI / LO 不变；题面已规定这种情况部件仍占用 5 个周期，实现时可以照常启动、只是不写结果。"))
        if b in ("_hladd_build", "_mabs_build"):
            add(("读 HI / LO", "本指令要读当前的 HI、LO：必须等前面的乘除运算算完才能开始。" + ("两个写入同时发生，都用执行前的值。" if b == "_hladd_build" else "")))
            hard = max(hard, 2)
    return out, (hard if pipe else min(hard, 2))

# ---------------------------------------------------------------- 对外接口

def generate(stage, types, count=3, level=2, points=(), seed=None, existing_names=(), existing_patterns=(), opts=None):
    """生成 count 道题。types：["branch", "alu", ...] 中挑；level：1 简单 / 2 中等 / 3 难；
    opts：卡片上调过的旋钮（只在重新拼单道题时用）。"""
    seed = random.randrange(1 << 30) if seed is None else seed
    g = Gen(stage, seed, existing_names, existing_patterns, level, points, opts)
    types = [t for t in types if t in TYPE_NAMES] or ["branch", "jump", "alu", "load", "store"]
    if stage not in ("P6", "P7"):
        types = [t for t in types if t != "mdu"] or ["branch", "alu", "load", "store"]
    out = []
    for i in range(count):
        t = types[i % len(types)] if len(types) > 1 and i < len(types) else g.rng.choice(types)
        for _ in range(20):
            try:
                g.knobs, g.made, g.impl = [], {}, {}
                p = getattr(g, t)()
                p.seed = seed
                out.append(p)
                break
            except ValueError:
                continue
    return out


def generate_set(stage, mix="ramp", with_mdu=False, seed=None, existing_names=(), existing_patterns=()):
    """一套考题：运算 + 跳转 + 访存（P6 可再加乘除）。同一个生成器出，名字、编码互不冲突。
    mix：ramp 由易到难（随机分配 1 / 2 / 3）、mid 都中等、hard 都难。"""
    seed = random.randrange(1 << 30) if seed is None else seed
    g = Gen(stage, seed, existing_names, existing_patterns)
    slots = ["alu", g.rng.choice(["branch", "branch", "jump"]), g.rng.choice(["load", "load", "store"])]
    if with_mdu and stage in ("P6", "P7"):
        slots.append("mdu")
    levels = {"mid": [2] * len(slots), "hard": [3] * len(slots)}.get(mix)
    if levels is None:
        levels = ([1, 2, 3] + [2])[:len(slots)]
        g.rng.shuffle(levels)
    out = []
    for t, lv in zip(slots, levels):
        for _ in range(20):
            try:
                g.level = lv
                g.knobs, g.made, g.impl = [], {}, {}
                p = getattr(g, t)()
                p.seed = g.rng.randrange(1 << 30)
                out.append(p)
                break
            except ValueError:
                continue
    return out


def _enc_rows(p):
    widths = {"rs": 5, "rt": 5, "rd": 5, "base": 5, "shamt": 5, "imm16": 16, "offset16": 16, "target26": 26}
    hi, head, cells = 31, [], []
    for tok in p.pattern.split():
        w = len(tok) if re.fullmatch(r"[01x]+", tok) else widths[tok]
        head.append(f"{hi}..{hi - w + 1}" if w > 1 else f"{hi}")
        cells.append({"imm16": "immediate", "offset16": "offset", "target26": "instr_index"}.get(tok, tok))
        hi -= w
    return head, cells


def set_docx(problems, title, teacher=False):
    """整套题面（Word）。teacher=True 时附上实现要点和判题语义。"""
    from .docxw import Doc
    d = Doc()
    d.h1(title + ("（助教版）" if teacher else ""))
    d.p(f"共 {len(problems)} 题：" + "；".join(f"{i}. {p.name}（{p.type_name}）" for i, p in enumerate(problems, 1)), gray=True)
    if teacher:
        d.p("助教版在每题后面附有实现要点和判题语义，发给学生请用学生版。", gray=True)
    for i, p in enumerate(problems, 1):
        if i > 1:
            d.page_break()
        d.h1(f"第 {i} 题　{p.title}")
        d.h2("编码")
        head, cells = _enc_rows(p)
        d.table([head, cells], mono_cols=tuple(range(len(cells))))
        d.h2("格式")
        d.code(p.syntax.replace("label", "offset").replace(" imm", " immediate").replace(",imm", ",immediate"))
        d.h2("描述")
        d.p(p.description)
        d.h2("操作")
        d.code(p.rtl)
        for f in getattr(p, "funcs", []) or []:
            d.bullet(f)
        exs = getattr(p, "examples", None) or []
        if exs:
            d.h2("示例")
            for k, e in enumerate(exs, 1):
                d.p(f"{k}. 执行前 {e['given']}；指令 ", (e["asm"], "mono"), f" 位于 {e['pc']}。执行后：{e['result']}。")
        if p.note:
            d.h2("说明")
            d.p(p.note)
        if teacher:
            if getattr(p, "impl", None):
                d.h2("助教备注：实现要点（" + ("单周期" if p.stage == "P4" else "流水线") + "）")
                for h, t in p.impl:
                    d.bullet((h + "：", "b"), t)
            d.h2("判题语义（CO Card 出题写法）")
            d.code(p.decl.rstrip())
    return d.save_bytes()


def semantic_twins(p, corpus, trials=160, seed=1):
    """和题库里的题做语义对拍：字段集合相同的题，用同一组字段值、同一套随机寄存器 / 内存 / HI、LO 各执行一次，
    比较写入、跳转去向和是否清空延迟槽。全部一致就认为语义相同。corpus：[(key, 名字, 出题写法)]，同一阶段。"""
    from . import custom as custom_mod
    from .instgen import encode
    from .isa_sim import Machine
    mine = custom_mod.parse_customs(p.decl)[0]
    fset = sorted(n for n, _, _ in mine.fields)
    rng = random.Random(seed)
    cases = []
    for _ in range(trials):
        fields = {}
        for n, _, w in mine.fields:
            if n in ("rs", "rt", "rd", "base"):
                fields[n] = rng.choice([0, 1, 2, 3, 29, 31] + list(range(4, 31))) if rng.random() < 0.9 else 0
            elif n == "shamt":
                fields[n] = rng.randrange(32)
            elif w == 16:
                fields[n] = rng.choice([0, 4, 8, 0xfffc, 0xfff8, rng.randrange(1 << 16), rng.randrange(64) * 4])
            else:
                fields[n] = rng.randrange(1 << w)
        regs = [rng.choice([0, 1, 0xffffffff, 0x80000000, 0x7fffffff, rng.randrange(1 << 32), 0x100 + 4 * rng.randrange(512),
                            rng.randrange(1 << 8)]) for _ in range(32)]
        regs[0] = 0
        mem = bytes(rng.randrange(256) for _ in range(0x3000))
        cases.append((fields, regs, mem, rng.randrange(1 << 32), rng.randrange(1 << 32)))

    def run(custom, customs):
        out = []
        for fields, regs, mem, hi, lo in cases:
            m = Machine(p.stage, {0x3000: 0}, customs, max_steps=10)
            m.r[:] = regs
            m.mem[:len(mem)] = mem
            if hasattr(m, "hi"):
                m.hi, m.lo = hi, lo
            try:
                res = m.execute(0x3000, encode(custom, fields))
                out.append(([l.split(": ", 1)[-1] for _, l in m.seq], res, getattr(m, "hi", None), getattr(m, "lo", None)))
            except Exception as e:
                out.append(("!", type(e).__name__))
        return out
    ref = run(mine, [mine])
    if all(r[0] == "!" for r in ref):
        return []
    twins = []
    for key, name, decl in corpus:
        try:
            other = custom_mod.parse_customs(decl)[0]
        except Exception:
            continue
        if sorted(n for n, _, _ in other.fields) != fset:
            continue
        got = run(other, [other])
        # 只比两边都能正常执行的输入（一边报错说明这组输入对它不合法，比如地址没对齐），有效输入要足够多
        both = [(x, y) for x, y in zip(ref, got) if x[0] != "!" and y[0] != "!"]
        if len(both) >= 40 and all(x == y for x, y in both):
            twins.append(dict(key=key, name=name))
    return twins


def examples(p, limit=3):
    """从边界探测里挑结果各不相同的几组，写成题面的“示例”。"""
    from . import custom as custom_mod, probe
    try:
        rows = probe.boundary_probe(p.stage, custom_mod.parse_customs(p.decl))
    except Exception:
        return []
    def pretty(res):
        res = re.sub(r"\*([0-9a-f]{8}) <= ([0-9a-f]{8})", lambda m: f"内存 0x{m.group(1)} 处写入 0x{m.group(2)}", res)
        res = re.sub(r"(\$\d+) <= ([0-9a-f]{8})", lambda m: f"{m.group(1)} ← 0x{m.group(2)}", res)
        res = re.sub(r"HI = ([0-9a-f]{8})，LO = ([0-9a-f]{8})", r"HI = 0x\1，LO = 0x\2", res)
        if "HI =" in res:
            res = res.replace("不写任何寄存器或内存", "不写通用寄存器和内存")
        return res.replace("不写任何寄存器或内存；", "不写寄存器和内存；").replace("；", "，")
    picked, seen = [], set()
    ok = [r for r in rows if not r["result"].startswith(("执行失败", "汇编失败")) and "随后执行失败" not in r["result"]
          and "$0" not in r["asm_line"] and "同一个寄存器" not in r["case"]]
    # 结果“形状”不同的优先：跳 / 不跳、写 / 不写、写到不同寄存器
    def shape(r):
        return re.sub(r"0x[0-9a-f]+|[0-9a-f]{8}", "", r["result"])
    for r in sorted(ok, key=lambda r: ("$0" in r["asm_line"], len(r["inputs"]) == 0)):
        sh = shape(r)
        if sh in seen:
            continue
        seen.add(sh)
        picked.append(r)
        if len(picked) >= limit:
            break
    for r in ok:                                   # 形状都一样时补足两组
        if len(picked) >= min(2, limit):
            break
        if r not in picked:
            picked.append(r)
    out = []
    for r in picked:
        cond = "，".join(r["inputs"]) if r["inputs"] else "寄存器都为 0"
        if r.get("mem"):
            cond += "，内存 0x100 处为 0x80ff7f01、0x104 处为 0x12345678"
        line = r["asm_line"].replace("PROBE_T", "target" if " target" in p.syntax else "label")
        out.append(dict(given=cond, asm=line, pc=f"0x{r['pc']:08x}", result=pretty(r["result"])))
    return out


def statement_md(p):
    """课程风格的题面（Markdown）。"""
    enc = p.pattern.split()
    widths = {"rs": 5, "rt": 5, "rd": 5, "base": 5, "shamt": 5, "imm16": 16, "offset16": 16, "target26": 26}
    hi, cols, cells = 31, [], []
    for tok in enc:
        w = len(tok) if re.fullmatch(r"[01]+", tok) else widths[tok]
        cols.append(f"{hi}..{hi - w + 1}" if w > 1 else f"{hi}")
        cells.append(f"`{tok}`" if re.fullmatch(r"[01]+", tok) else {"imm16": "imm", "offset16": "offset", "target26": "instr_index"}.get(tok, tok))
        hi -= w
    syntax = p.syntax.replace("label", "offset").replace("imm", "immediate")
    lines = [f"# {p.title}", "", "## 编码", "", "| " + " | ".join(cols) + " |", "|" + " --- |" * len(cols),
             "| " + " | ".join(cells) + " |", "", "## 格式", "", f"`{syntax}`", "", "## 描述", "", p.description, "",
             "## 操作", "", "```", p.rtl, "```", ""]
    if p.funcs:
        lines += ["其中：", ""] + [f"- {d}" for d in p.funcs] + [""]
    exs = getattr(p, "examples", None)
    if exs:
        lines += ["## 示例", ""]
        for i, e in enumerate(exs, 1):
            lines += [f"{i}. 执行前 {e['given']}；指令 `{e['asm']}` 位于 {e['pc']}。", f"   执行后：{e['result']}。", ""]
    if p.note:
        lines += ["## 说明", "", p.note, ""]
    if getattr(p, "impl", None):
        lines += ["---", "", "## 助教备注：实现要点（发给学生前删掉这一节）", ""]
        lines += [f"- **{h}**：{t}" for h, t in p.impl] + [""]
    return "\n".join(lines)


def check(p, seed=2026, full=True):
    """生成之后的自检。返回 dict：
    tests  能否自动出测试点；quality  分支覆盖 / 变异测试 / MARS 兼容 / 边界探测（full 时）；
    rtl    题面 RTL 翻译回来和判题语义是否一致。"""
    from . import custom as custom_mod, instgen, quality, rtl as rtl_mod
    from .asm import layout
    from .isa_sim import Machine
    out = dict(ok=True, problems=[])
    customs = custom_mod.parse_customs(p.decl)
    try:
        programs, _ = instgen.generate(p.stage, customs, seed=seed)
    except instgen.GenError as e:
        return dict(ok=False, problems=[f"自动出测试点失败：{e}"])
    if full:
        rep = quality.analyze(p.stage, p.decl, seed)
        out["quality"] = rep
        programs = list(programs) + [(a["title"], a["asm"]) for a in rep["added"]]
        cov = rep["coverage"]
        if cov["covered"] < cov["total"]:
            out["problems"].append(f"分支覆盖 {cov['covered']}/{cov['total']}")
        if rep["mars"]:
            out["problems"] += rep["mars"]
    tr = rtl_mod.translate(p.rtl, p.stage, p.name, p.syntax, p.pattern, "")
    if not tr["ok"]:
        out["rtl"] = dict(ok=None, msg="题面 RTL 没能自动翻译：" + "；".join(tr["errors"][:2]))
    else:
        other = custom_mod.parse_customs(tr["decl"])
        bad = None
        for title, asm_text in programs:
            try:
                code, _, _ = custom_mod.program_from_asm(p.stage, asm_text, customs)
            except Exception:
                continue
            _, finish = layout(code)
            traces = []
            for cs in (customs, other):
                m = Machine(p.stage, code, cs, max_steps=100000)
                try:
                    m.run(finish)
                    traces.append([l for _, l in m.seq])
                except Exception as e:
                    traces.append(["!" + type(e).__name__])
            if traces[0] != traces[1]:
                bad = title
                break
        out["rtl"] = dict(ok=bad is None, msg=("题面 RTL 和判题语义在全部测试程序上一致" if bad is None
                                              else f"题面 RTL 和判题语义在“{bad}”上不一致"), decl=tr["decl"])
        if bad:
            out["problems"].append(out["rtl"]["msg"])
    out["points"] = len(programs)
    out["ok"] = not out["problems"]
    return out
