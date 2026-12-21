"""新指令题的质量检查：分支覆盖 + 变异测试。

分支覆盖：把语义函数里每个 if / while / 条件表达式的条件包一层记录，跑一遍全部测试点，看每个条件
取过真、取过假没有。缺的那一面用探测器定向搜输入，再用 instgen 的 Builder 写成补充测试点。

变异测试：按学生常见的写错方式（比较符号差一点、有无符号搞反、忘了符号扩展、rs/rt 写反、忘写某一句……）
每次只改语义的一处，在参考模型里把全部测试点重跑，结果和原语义不同就算“抓住”。抓不住的列出来，
出题人可以据此补测试，或者确认那其实是等价写法。

只用 ast 的 parse / compile / get_source_segment，不依赖 ast.unparse，Python 3.8 也能用。
"""
from __future__ import annotations

import ast
import copy
import random
import textwrap

from .asm import Assembler, AsmError, layout, _operand_kinds
from .isa_sim import Machine, Unsupported, Trap, MASK
from . import instgen

COV = "__cov__"
CMP = "__cmp__"
OPS = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}
EVAL = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
        "==": lambda a, b: a == b, "!=": lambda a, b: a != b}
NEG = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "==": "!=", "!=": "=="}


def _need(op, a, b):
    """要让 a op b 成立还差多少（0 表示已经成立）。"""
    try:
        a, b = int(a), int(b)
    except (TypeError, ValueError):
        return 0 if EVAL[op](a, b) else 1
    return {"<": max(0, a - b + 1), "<=": max(0, a - b), ">": max(0, b - a + 1), ">=": max(0, b - a),
            "==": abs(a - b), "!=": 0 if a != b else 1}[op]


# ---------------------------------------------------------------- 工具

_profiles = {}


def _profile(stage, custom, seed):
    """instgen.profile 比较慢（要试几百次），同一条指令只做一次。"""
    key = (stage, custom.name, getattr(custom, "source", ""))
    if key not in _profiles:
        if len(_profiles) > 64:
            _profiles.clear()
        _profiles[key] = instgen.profile(stage, custom, 2026)
    return _profiles[key]

def _source(custom):
    src = getattr(custom, "source", "") or ""
    if not src:
        import inspect
        src = inspect.getsource(custom.func)
    return textwrap.dedent(src)


def _func_tree(src):
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef))
    fn.decorator_list = []                      # 去掉 @instr(...)，只要函数本身
    return tree, fn


def _compile_func(tree, name, globs, extra=None):
    ns = dict(globs)
    if extra:
        ns.update(extra)
    ast.fix_missing_locations(tree)
    exec(compile(tree, "<语义>", "exec"), ns)
    return ns[name]


def _with_func(custom, func):
    c = copy.copy(custom)
    c.func = func
    return c


def _seg(src, node):
    text = ast.get_source_segment(src, node) or ""
    return " ".join(text.split())


# ---------------------------------------------------------------- 分支覆盖

class _Probe(ast.NodeTransformer):
    def __init__(self, src):
        self.src = src
        self.branches = []           # [(id, 条件原文, 行号)]
        self.guards = set()

    def _wrap(self, node):
        bid = len(self.branches)
        test = node.test
        self.branches.append((bid, _seg(self.src, test), test.lineno))
        if isinstance(node, ast.If) and node.body and all(isinstance(x, ast.Raise) for x in node.body):
            self.guards.add(bid)          # 分支体只有 raise：题目保证不会出现的输入，只要求它取假
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and type(test.ops[0]) in OPS:
            # 单个比较：把两边的值也交给记录器，用来算“离翻转还差多少”
            node.test = ast.Call(func=ast.Name(id=CMP, ctx=ast.Load()),
                                 args=[ast.Constant(bid), ast.Constant(OPS[type(test.ops[0])]), test.left, test.comparators[0]], keywords=[])
        else:
            node.test = ast.Call(func=ast.Name(id=COV, ctx=ast.Load()), args=[ast.Constant(bid), test], keywords=[])
        return node

    def visit_If(self, node):
        self.generic_visit(node)
        return self._wrap(node)

    def visit_While(self, node):
        self.generic_visit(node)
        return self._wrap(node)

    def visit_IfExp(self, node):
        self.generic_visit(node)
        return self._wrap(node)


class Coverage:
    """给一条新指令装上分支记录器。hits 是 {(分支号, 真/假)}。"""

    def __init__(self, custom):
        self.custom = custom
        self.src = _source(custom)
        tree, fn = _func_tree(self.src)
        probe = _Probe(self.src)
        probe.visit(tree)
        self.branches = probe.branches
        self.guards = probe.guards
        self.hits = set()
        self.last = {}                 # 分支号 → (比较符, 左值, 右值)，最近一次求值

        def cov(bid, value):
            self.hits.add((bid, bool(value)))
            return value

        def cmp(bid, op, a, b):
            value = EVAL[op](a, b)
            self.last[bid] = (op, a, b)
            self.hits.add((bid, bool(value)))
            return value
        self.instrumented = _with_func(custom, _compile_func(tree, fn.name, custom.func.__globals__, {COV: cov, CMP: cmp}))

    def distance(self, want):
        """离覆盖 want=(分支号, 真/假) 还差多少；没求值到这个分支时给一个很大的数。"""
        bid, value = want
        if want in self.hits:
            return 0
        if bid not in self.last:
            return 1 << 40
        op, a, b = self.last[bid]
        return _need(op if value else NEG[op], a, b)

    def targets(self):
        return {(b, v) for b, _, _ in self.branches for v in (True, False) if not (b in self.guards and v)}

    def missing(self):
        return sorted(self.targets() - self.hits)

    def summary(self):
        items = []
        for bid, text, line in self.branches:
            items.append(dict(line=line, cond=text, true=(bid, True) in self.hits, false=(bid, False) in self.hits,
                              guard=bid in self.guards))
        total = len(self.targets())
        return dict(total=total, covered=total - len(self.missing()), items=items)


def _assemble(stage, asm_text, customs):
    code, _, _, _ = Assembler(customs, delay_slot=stage != "P4").assemble(asm_text)
    _, finish = layout(code)
    return code, finish


def run_programs(stage, programs, customs, max_steps=200000, limits=None, steps=None):
    """在参考模型里跑一组 (标题, 汇编)；返回每个程序的可观察结果（或出错信息）。
    limits：每个程序的步数上限（跑变异体时用，跳飞了不用跑满 20 万步）；steps：传入列表时记下每个程序用的步数。"""
    out = []
    for i, (_, asm_text) in enumerate(programs):
        try:
            code, finish = _assemble(stage, asm_text, customs)
            m = Machine(stage, code, customs, max_steps=limits[i] if limits else max_steps)
            m.run(finish)
            if steps is not None:
                steps.append(m.steps)
            out.append((tuple(map(str, m.grf)), tuple(map(str, m.dm)), tuple(map(str, m.ints)),
                        tuple(e.get("code") if isinstance(e, dict) else str(e) for e in m.exceptions)))
        except (Unsupported, Trap, AsmError, ValueError, RuntimeError) as error:
            if steps is not None:
                steps.append(max_steps)
            out.append(("错误", type(error).__name__))
    return out


def measure(stage, programs, customs, target):
    cov = Coverage(target)
    swapped = [cov.instrumented if c.name == target.name else c for c in customs]
    run_programs(stage, programs, swapped)
    return cov


def _search(stage, custom, cov, want, seed, tries=1500, climbs=12, steps=250):
    """找能让分支 want=(id, 真/假) 出现的一组字段与寄存器值：先随机试，再沿“离翻转的距离”爬山。"""
    rng = random.Random(seed)
    kinds = _operand_kinds(custom.operands)
    prof = _profile(stage, custom, seed)
    cfg = prof.config
    consts = list(cfg.consts) + [0, 1, 2, 0xffffffff, 0x80000000, 0x7fffffff]
    free_jump = prof.target or prof.jump_from or getattr(custom, "imm_label", False)
    base_mem = random.Random(seed ^ 0x5eed)

    def run(fields, values):
        """返回 (分数, 结果)；分数 0 表示命中且合法。"""
        m = instgen._scratch(stage, cov.instrumented, random.Random(base_mem.random()))
        for r in cfg.implicit:
            m.r[r] = 0x1000
        for r, v in values.items():
            m.r[r] = v & MASK
        saved_hits, saved_last = set(cov.hits), dict(cov.last)
        cov.hits.clear()
        cov.last.clear()
        try:
            m.execute_custom(cov.instrumented, 0x3400, instgen.encode(custom, fields))
            ok = True
        except (Unsupported, Trap):
            ok = False
        dist = cov.distance(want)
        cov.hits, cov.last = saved_hits, saved_last
        penalty = 0
        if ok:
            t = m.last_custom
            label_addr = (0x3400 + 4 + 4 * instgen.signed(fields.get("imm", 0), 16)) & MASK
            j = t["jump"]
            if j is not None and not free_jump and j != label_addr and not (0 <= j - (0x3400 + 8) <= 0x58 and j % 4 == 0):
                penalty = abs(j - (0x3400 + 8)) + (j % 4) + 1        # 跳转目标得对齐、落在后面的落脚点里
        else:
            penalty = 1 << 30
        if dist == 0 and penalty == 0:
            t = m.last_custom
            mem = {a & ~3: int.from_bytes(m.mem[a & ~3:(a & ~3) + 4], "little") for a, _ in t["loads"] if a < 0x3000}
            return 0, dict(fields=dict(fields), values=dict(values), mem=mem, hilo=(m.hi, m.lo))
        return dist + penalty, None

    def fresh(i):
        fields, values = instgen._choose_fields(custom, kinds, rng, cfg)
        regs = [fields[f] for f in ("rs", "rt", "rd") if f in fields and cfg.roles.get(f, "data") == "data"]
        style = i % 4                                  # 换着花样：随机 / 常数 / 相等 / 小数
        for r in regs:
            if style == 1:
                values[r] = rng.choice(consts) & MASK
            elif style == 3:
                values[r] = rng.choice([0, 1, 2, 3, 4, 5, 0xffffffff, 0xfffffffe])
        if style == 2 and len(set(regs)) >= 2:
            a, b = rng.sample(sorted(set(regs)), 2)
            values[b] = values[a]
        return fields, values, regs

    best = []
    for i in range(tries):
        fields, values, regs = fresh(i)
        score, hit = run(fields, values)
        if hit:
            return prof, hit
        best.append((score, i, fields, values, regs))
    best.sort(key=lambda x: x[0])
    for score, _, fields, values, regs in best[:climbs]:       # 爬山：每步改一个寄存器，分数降了就留下
        if not regs:
            break
        for _ in range(steps):
            r = rng.choice(regs)
            v = values.get(r, 0)
            others = [values[x] for x in regs if x != r and x in values]
            move = rng.randrange(8)
            if move == 0:
                nv = v + rng.choice([1, -1, 4, -4])
            elif move == 1:
                nv = v + rng.choice([1, -1]) * (score if score < (1 << 30) else rng.getrandbits(16))
            elif move == 2 and others:
                nv = rng.choice(others) + rng.choice([0, 1, -1])
            elif move == 3:
                nv = v ^ (1 << rng.randrange(32))
            elif move == 4:
                nv = v >> rng.randrange(1, 9)
            elif move == 5:
                nv = rng.choice(consts)
            elif move == 6:
                nv = v - (v - (others[0] if others else 0)) // 2
            else:
                nv = rng.getrandbits(rng.choice([4, 8, 16, 32]))
            trial = dict(values)
            trial[r] = nv & MASK
            s2, hit = run(fields, trial)
            if hit:
                return prof, hit
            if s2 < score:
                score, values = s2, trial
    return prof, None


def _build(stage, customs, custom, prof, force, seed):
    b = instgen.Builder(stage, custom, prof, random.Random(seed), customs)
    b.init()
    b.force = force
    if not b.add_snippet("far", 0, None, None, tries=8):
        return None, None
    text = "\n".join(b.lines) + "\n"
    try:
        m = b.simulate(b.lines)
        pc = m.trace_custom[-1]["pc"]
    except Exception:
        pc = None
    return text, pc


def directed_programs(stage, customs, custom, prof, force, seed):
    """把一组输入写成测试程序，依次给出候选：原样一份，再按指令的实际地址平移各个寄存器值的几份
    （探测时指令在 0x3400，跳到“数据算出的绝对地址”这类语义要跟着程序里的真实地址走）。"""
    text, pc = _build(stage, customs, custom, prof, force, seed)
    if text:
        yield text
    if pc is None:
        pc = 0x3400 + 4 * 300
    regs = sorted(force["values"])
    for r in regs:
        for k in (0, -1, 1, -2, 2):
            delta = pc - 0x3400 + 4 * k
            for _ in range(2):                   # li 长度可能随值变化，平移后再对一次地址
                f2 = copy.deepcopy(force)
                f2["values"][r] = (f2["values"][r] + delta) & MASK
                text, pc2 = _build(stage, customs, custom, prof, f2, seed)
                if not text:
                    break
                yield text
                if pc2 is None or pc2 == pc:
                    break
                delta += pc2 - pc
                pc = pc2


def fill_coverage(stage, customs, target, programs, seed=2026, limit=6):
    """补齐分支覆盖。返回 (新增的 (标题, 汇编) 列表, 覆盖情况)。"""
    cov = measure(stage, programs, customs, target)
    added = []
    for bid, value in cov.missing():
        if len(added) >= limit or (bid, value) in cov.hits:
            continue
        text = next(t for b, t, _ in cov.branches if b == bid)
        title = f"补充覆盖：{text} 为{'真' if value else '假'}"
        for attempt in range(3):
            prof, force = _search(stage, target, cov, (bid, value), seed + 97 * bid + attempt + (1000 if value else 0))
            if not force:
                break
            found = False
            for asm_text in directed_programs(stage, customs, target, prof, force, seed + attempt):
                check = measure(stage, [(title, asm_text)], customs, target)
                if (bid, value) in check.hits:
                    added.append((title, asm_text))
                    cov.hits |= check.hits
                    found = True
                    break
            if found:
                break
    return added, cov


# ---------------------------------------------------------------- 变异测试

SWAP_CMP = {ast.Lt: [(ast.LtE, "<="), (ast.Gt, ">")], ast.LtE: [(ast.Lt, "<"), (ast.GtE, ">=")],
            ast.Gt: [(ast.GtE, ">="), (ast.Lt, "<")], ast.GtE: [(ast.Gt, ">"), (ast.LtE, "<=")],
            ast.Eq: [(ast.NotEq, "!=")], ast.NotEq: [(ast.Eq, "==")]}
CMP_TEXT = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}
SWAP_BIN = {ast.Add: (ast.Sub, "-"), ast.Sub: (ast.Add, "+"), ast.BitAnd: (ast.BitOr, "|"), ast.BitOr: (ast.BitAnd, "&"),
            ast.BitXor: (ast.BitOr, "|"), ast.LShift: (ast.RShift, ">>"), ast.RShift: (ast.LShift, "<<")}
BIN_TEXT = {ast.Add: "+", ast.Sub: "-", ast.BitAnd: "&", ast.BitOr: "|", ast.BitXor: "^", ast.LShift: "<<", ast.RShift: ">>"}
CPU_CALLS = {"set_reg": "写寄存器", "set_hilo": "写 HI/LO", "store": "写内存", "jump": "跳转", "link": "链接",
             "annul": "作废延迟槽", "exception": "产生异常"}


def _mutations(src, fn):
    """枚举变异点：返回 [(描述, 修改函数)]，修改函数作用在一棵新拷贝的树上（按节点序号定位）。"""
    nodes = list(ast.walk(fn))
    out = []

    def at(i, change):
        return lambda tree: change(list(ast.walk(next(n for n in tree.body if isinstance(n, ast.FunctionDef))))[i])

    regs = {n.slice.id if isinstance(getattr(n, "slice", None), ast.Name) else None
            for n in nodes if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "R"}
    for i, n in enumerate(nodes):
        line = getattr(n, "lineno", 0)
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in SWAP_CMP:
            for new, text in SWAP_CMP[type(n.ops[0])]:
                def ch(node, new=new):
                    node.ops = [new()]
                out.append((f"第 {line} 行：比较 `{_seg(src, n)}` 的 {CMP_TEXT[type(n.ops[0])]} 写成 {text}", at(i, ch)))
        elif isinstance(n, ast.BinOp) and type(n.op) in SWAP_BIN:
            new, text = SWAP_BIN[type(n.op)]
            def ch(node, new=new):
                node.op = new()
            out.append((f"第 {line} 行：`{_seg(src, n)}` 的 {BIN_TEXT[type(n.op)]} 写成 {text}", at(i, ch)))
        elif isinstance(n, ast.BoolOp):
            def ch(node):
                node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            out.append((f"第 {line} 行：`{_seg(src, n)}` 的 {'and 写成 or' if isinstance(n.op, ast.And) else 'or 写成 and'}", at(i, ch)))
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            def ch(node):
                node.op = ast.UAdd()
                node.operand = ast.Call(func=ast.Name(id="bool", ctx=ast.Load()), args=[node.operand], keywords=[])
            out.append((f"第 {line} 行：漏掉 `{_seg(src, n)}` 里的 not", at(i, ch)))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("signed", "sext") and n.args:
            what = "当成无符号数（漏了 signed）" if n.func.id == "signed" else "漏了符号扩展（sext）"
            def ch(node):
                node.func = ast.Name(id="u32", ctx=ast.Load())
                node.args = node.args[:1]
            out.append((f"第 {line} 行：`{_seg(src, n)}` {what}", at(i, ch)))
        elif isinstance(n, ast.Constant) and isinstance(n.value, int) and not isinstance(n.value, bool) and 0 < n.value <= 64:
            for d in (1, -1):
                def ch(node, d=d):
                    node.value = node.value + d
                out.append((f"第 {line} 行：常数 {n.value} 差一写成 {n.value + d}", at(i, ch)))
        elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "R" and isinstance(getattr(n, "slice", None), ast.Name):
            for other in sorted(r for r in regs if r and r != n.slice.id):
                def ch(node, other=other):
                    node.slice = ast.Name(id=other, ctx=ast.Load())
                out.append((f"第 {line} 行：R[{n.slice.id}] 写成 R[{other}]", at(i, ch)))
    # 漏写某一句 cpu.xxx(...)
    body_stmts = [n for n in nodes if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                  and isinstance(n.value.func, ast.Attribute) and n.value.func.attr in CPU_CALLS]
    for n in body_stmts:
        i = nodes.index(n)
        def ch(node):
            node.value = ast.Constant(None)
        out.append((f"第 {n.lineno} 行：漏写 `{_seg(src, n)}`（忘了{CPU_CALLS[n.value.func.attr]}）", at(i, ch)))
    return out


def mutation_test(stage, customs, target, programs, limit=60):
    """返回 dict(total, killed, survivors=[描述])。"""
    src = _source(target)
    tree, fn = _func_tree(src)
    used = []
    baseline = run_programs(stage, programs, customs, steps=used)
    limits = [2 * n + 2000 for n in used]
    muts = _mutations(src, fn)[:limit]
    survivors, killed = [], 0
    for desc, change in muts:
        t = copy.deepcopy(tree)
        try:
            change(t)
            func = _compile_func(t, fn.name, target.func.__globals__)
        except Exception:
            continue
        mutant = _with_func(target, func)
        swapped = [mutant if c.name == target.name else c for c in customs]
        result = run_programs(stage, programs, swapped, limits=limits)
        if result != baseline:
            killed += 1
        else:
            survivors.append((desc, mutant))
    return dict(total=killed + len(survivors), killed=killed, survivors=survivors)


def _trace_key(m, ok):
    if not ok:
        return ("失败",)
    t = m.last_custom
    return (tuple(t["writes"]), tuple(t["stores"]), t["jump"], t["annul"], t["hilo"])


def _differ_search(stage, custom, mutant, seed, tries=1500):
    """找一组输入，让原语义和变异体在这一条指令上给出不同的结果（原语义本身得合法）。"""
    rng = random.Random(seed)
    kinds = _operand_kinds(custom.operands)
    prof = _profile(stage, custom, seed)
    cfg = prof.config
    consts = list(cfg.consts) + [0, 1, 2, 0xffffffff, 0x80000000, 0x7fffffff]
    free_jump = prof.target or prof.jump_from or getattr(custom, "imm_label", False)
    for i in range(tries):
        fields, values = instgen._choose_fields(custom, kinds, rng, cfg)
        regs = [fields[f] for f in ("rs", "rt", "rd") if f in fields and cfg.roles.get(f, "data") == "data"]
        style = i % 5
        for r in regs:
            if style == 1:
                values[r] = rng.choice(consts) & MASK
            elif style == 3:
                values[r] = rng.choice([0, 1, 2, 3, 4, 5, 0xffffffff, 0xfffffffe])
            elif style == 4:                       # 让跳转类的数据目标落在指令附近
                values[r] = (0x3400 + 4 * rng.randrange(-2, 24)) if r == regs[0] else rng.choice([0, 4, 8, 0xfffffffc])
        if style == 2 and len(set(regs)) >= 2:
            a, b = rng.sample(sorted(set(regs)), 2)
            values[b] = values[a]
        mem_seed = rng.random()
        keys = []
        for c in (custom, mutant):
            m = instgen._scratch(stage, c, random.Random(mem_seed))
            for r in cfg.implicit:
                m.r[r] = 0x1000
            for r, v in values.items():
                m.r[r] = v & MASK
            try:
                m.execute_custom(c, 0x3400, instgen.encode(custom, fields))
                ok = True
            except (Unsupported, Trap):
                ok = False
            keys.append((_trace_key(m, ok), m))
        (k0, m0), (k1, _) = keys
        if k0 == ("失败",) or k0 == k1:
            continue
        j = m0.last_custom["jump"]
        label_addr = (0x3400 + 4 + 4 * instgen.signed(fields.get("imm", 0), 16)) & MASK
        if j is not None and not free_jump and j != label_addr and not (0 <= j - (0x3400 + 8) <= 0x58 and j % 4 == 0):
            continue
        mem = {a & ~3: int.from_bytes(m0.mem[a & ~3:(a & ~3) + 4], "little") for a, _ in m0.last_custom["loads"] if a < 0x3000}
        return prof, dict(fields=dict(fields), values=dict(values), mem=mem, hilo=(m0.hi, m0.lo))
    return prof, None


def kill_survivors(stage, customs, target, programs, survivors, seed=2026, limit=6):
    """给幸存的变异体各找一个能把它抓出来的测试点。返回 (新增测试, 仍然幸存的描述)。"""
    added, still = [], []
    for n, (desc, mutant) in enumerate(survivors):
        if len(added) >= limit:
            still.append(desc)
            continue
        swapped = [mutant if c.name == target.name else c for c in customs]
        done = False
        for attempt in range(1):
            prof, force = _differ_search(stage, target, mutant, seed + 31 * n + attempt)
            if not force:
                break
            for asm_text in directed_programs(stage, customs, target, prof, force, seed + attempt):
                prog = [("x", asm_text)]
                used = []
                base = run_programs(stage, prog, customs, steps=used)
                if base != run_programs(stage, prog, swapped, limits=[2 * used[0] + 2000]):
                    added.append((f"补充：区分“{desc.split('：', 1)[-1]}”", asm_text))
                    done = True
                    break
            if done:
                break
        if not done:
            still.append(desc)
    # 新加的测试可能顺带杀死了其他幸存者
    return added, still


# ---------------------------------------------------------------- 一次做完

def analyze(stage, decl, seed=2026, fill=True):
    """出题页“检查质量”：生成测试点 → 补覆盖 → 变异测试。返回报告和补充的测试（标题, 汇编）。"""
    from . import custom as custom_mod
    customs = custom_mod.parse_customs(decl)
    if not customs:
        raise ValueError("请先写好新指令声明")
    target = customs[0]
    programs, _ = instgen.generate(stage, customs, seed=seed)
    programs = list(programs) + custom_mod.extra_tests(decl)
    added = []
    if fill:
        added, cov = fill_coverage(stage, customs, target, programs, seed)
    else:
        cov = measure(stage, programs, customs, target)
    mutation = mutation_test(stage, customs, target, programs + added)
    total, killed = mutation["total"], mutation["killed"]
    survivors = mutation["survivors"]
    if fill and survivors:
        more, _ = kill_survivors(stage, customs, target, programs + added, survivors, seed)
        added += more
        if more:                                       # 用全部测试重新数一遍
            again = mutation_test(stage, customs, target, programs + added)
            killed, survivors = again["killed"], again["survivors"]
            total = again["total"]
    if fill:
        cov = measure(stage, programs + added, customs, target)
    from . import probe
    return dict(name=target.name, coverage=cov.summary(), added=[dict(title=t, asm=a) for t, a in added],
                mutation=dict(total=total, killed=killed, survivors=[d for d, _ in survivors]),
                points=len(programs) + len(added),
                mars=probe.mars_warnings(stage, customs, programs + added),
                probe=probe.boundary_probe(stage, customs))
