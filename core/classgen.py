"""把新指令的参考语义翻译成课程 MARS 可以导入的 .class（实现 mars.mips.instructions.InstructionLoad）。

课上用的专用 MARS 通过 Settings → Load Instruction（命令行 cl 参数）在运行时加载一个 .class 作为新指令。
这里把 CO Card 出题写法（@instr + 受限的 Python）翻译成等价的 Java：
  · 整数统一用 BigInteger，逐位复刻 Python 的整数语义（不溢出，// % >> 都按向下取整）；
  · 寄存器、HI/LO、内存的写入先缓存，语义函数执行完再按 CO Card 的顺序生效（读寄存器读到的是执行前的值）；
  · 跳转、链接、作废延迟槽按课程 MARS 的写法：开启延迟槽时用 DelayedBranch.register，作废延迟槽直接改 PC。
生成的类只有一个 .class 文件（不用内部类、lambda），编译目标 Java 8。
"""
from __future__ import annotations

import ast
import json
import re

from .asm import FIELD_ALIAS, FIELD_WIDTH, _operand_kinds

REG_KINDS = ("rs", "rt", "rd", "base")
IMM_KINDS = ("imm", "simm", "uimm", "offset", "imm16", "offset16")
HELPER_FUNCS = {"u32", "signed", "ones", "clz", "ctz", "bits", "sext", "zext", "cat", "abs", "min", "max", "int", "bool"}
JAVA_WORDS = set("""abstract assert boolean break byte case catch char class const continue default do double else enum extends
final finally float for goto if implements import instanceof int interface long native new package private protected public return
short static strictfp super switch synchronized this throw throws transient try void volatile while true false null var""".split())


class Untranslatable(ValueError):
    """语义里用了翻译器不支持的写法。"""


def _bad(node, what):
    line = getattr(node, "lineno", None)
    raise Untranslatable((f"语义第 {line} 行：" if line else "") + what)


def java_str(s):
    return json.dumps(s, ensure_ascii=True)


# ------------------------------------------------------------------ 指令外形：示例写法、编码掩码、格式

def shape(custom, uses_signed):
    """返回 (template, encoding, format, operands)。operands：[(kind, 字段名)]，按示例写法里的顺序。"""
    kinds = _operand_kinds(custom.operands)
    if len(kinds) > 3:
        raise Untranslatable("课程 MARS 的新指令最多支持 3 个操作数")
    letters = "fst"
    field_letter = {}
    tokens = []
    reg_no = 0
    fmt = "R"
    operands = []
    for i, kind in enumerate(kinds):
        k = kind.lower()
        field = FIELD_ALIAS.get(k, k)
        if k in REG_KINDS:
            reg_no += 1
            tok = f"$t{reg_no}"
        elif k == "label":
            tok, fmt, field = "label", "B", "imm"
        elif k in ("target", "target26", "instr_index"):
            tok, fmt, field = "target", "J", "target"
        elif k in ("shamt", "sa"):
            tok, field = "10", "shamt"
        elif k in IMM_KINDS:
            field = "imm"
            tok = "-100" if (k in ("simm", "offset", "offset16") or uses_signed) else "100"
            if fmt == "R":
                fmt = "I"
        else:
            raise Untranslatable(f"不认识的操作数 {kind}")
        if field in field_letter:
            raise Untranslatable(f"操作数 {field} 出现了两次")
        field_letter[field] = letters[i]
        tokens.append(tok)
        operands.append((k, field))
    # 写法：rt, offset(base) → $t1,-100($t2)
    text = custom.operands
    parts = [x for x in re.split(r"([\s,()]+)", text) if x != ""]
    out, idx = [], 0
    for p in parts:
        if re.fullmatch(r"[\s,()]+", p):
            out.append(re.sub(r"\s+", "", p))
        else:
            out.append(tokens[idx])
            idx += 1
    template = custom.name + (" " + "".join(out) if out else "")
    # 掩码：固定位按 0/1（x 当 0），字段按它在写法里的位置填 f/s/t，写法里没有的字段填 0
    mask = []
    pos = 32
    fields = {name: (p, w) for name, p, w in custom.fields}
    bits_out = ["0"] * 32
    for name, (p, w) in fields.items():
        letter = field_letter.get(name, "0")
        for b in range(p, p + w):
            bits_out[31 - b] = letter
    for b in range(32):
        if custom.fixed_mask >> b & 1:
            bits_out[31 - b] = "1" if custom.fixed_value >> b & 1 else "0"
    for field in field_letter:
        if field not in fields:
            raise Untranslatable(f"写法里有操作数 {field}，但编码里没有对应的字段")
    encoding = "".join(bits_out)
    # 按 6-5-5-5-5-6 分组，方便阅读
    groups = [encoding[0:6], encoding[6:11], encoding[11:16], encoding[16:21], encoding[21:26], encoding[26:32]]
    return template, " ".join(groups), fmt, operands


# ------------------------------------------------------------------ 语义翻译

class Translator:
    def __init__(self, consts, helper_names):
        self.consts = consts               # 模块级的整数常量
        self.helpers = helper_names        # 本题自己定义的辅助函数
        self.const_pool = {}
        self.tmp = 0

    def big(self, value):
        value = int(value)
        if -(1 << 62) < value < (1 << 62):
            if value == 0:
                return "ZERO"
            if value == 1:
                return "ONE"
            return f"V({value}L)"
        name = self.const_pool.setdefault(value, f"K{len(self.const_pool)}")
        return name

    def name(self, n):
        return "v_" + n

    # --- 表达式：结果都是 BigInteger
    def expr(self, node, scope):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                return "ONE" if node.value else "ZERO"
            if isinstance(node.value, int):
                return self.big(node.value)
            _bad(node, f"不支持常量 {node.value!r}（只能用整数）")
        if isinstance(node, ast.Name):
            if node.id in scope:
                return self.name(node.id)
            if node.id == "MASK":
                return self.big(0xffffffff)
            if node.id in self.consts:
                return self.big(self.consts[node.id])
            if node.id in ("True", "False"):
                return "ONE" if node.id == "True" else "ZERO"
            _bad(node, f"不认识的名字 {node.id}")
        if isinstance(node, ast.Subscript):
            if isinstance(node.value, ast.Name) and node.value.id == "R":
                return f"reg({self.expr(node.slice, scope)})"
            _bad(node, "只支持 R[...] 这种下标")
        if isinstance(node, ast.BinOp):
            ops = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.FloorDiv: "fdiv", ast.Mod: "fmod",
                   ast.BitAnd: "and", ast.BitOr: "or", ast.BitXor: "xor", ast.LShift: "shl", ast.RShift: "shr",
                   ast.Pow: "pow"}
            fn = ops.get(type(node.op))
            if not fn:
                _bad(node, f"不支持运算 {type(node.op).__name__}")
            return f"{fn}({self.expr(node.left, scope)}, {self.expr(node.right, scope)})"
        if isinstance(node, ast.UnaryOp):
            inner = self.expr(node.operand, scope)
            if isinstance(node.op, ast.USub):
                return f"{inner}.negate()"
            if isinstance(node.op, ast.UAdd):
                return inner
            if isinstance(node.op, ast.Invert):
                return f"{inner}.not()"
            if isinstance(node.op, ast.Not):
                return f"b(!t({inner}))"
        if isinstance(node, ast.BoolOp):
            joiner = " && " if isinstance(node.op, ast.And) else " || "
            return "b(" + joiner.join(f"t({self.expr(v, scope)})" for v in node.values) + ")"
        if isinstance(node, ast.Compare):
            ops = {ast.Lt: "< 0", ast.LtE: "<= 0", ast.Gt: "> 0", ast.GtE: ">= 0", ast.Eq: "== 0", ast.NotEq: "!= 0"}
            parts, left = [], node.left
            for op, right in zip(node.ops, node.comparators):
                if type(op) not in ops:
                    _bad(node, f"不支持比较 {type(op).__name__}")
                parts.append(f"{self.expr(left, scope)}.compareTo({self.expr(right, scope)}) {ops[type(op)]}")
                left = right
            return "b(" + " && ".join(parts) + ")"
        if isinstance(node, ast.IfExp):
            return f"(t({self.expr(node.test, scope)}) ? {self.expr(node.body, scope)} : {self.expr(node.orelse, scope)})"
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "cpu":
                if node.attr in ("hi", "lo"):
                    return f"{node.attr}Value()"
                if node.attr == "pc":
                    return "V(thisPc & 0xffffffffL)"
            _bad(node, f"不支持属性 {ast.unparse(node)}")
        if isinstance(node, ast.Call):
            return self.call(node, scope)
        _bad(node, f"不支持的写法：{ast.unparse(node)}")

    def args(self, node, scope, names):
        """按位置和关键字把参数排成 names 的顺序（None 表示没给）。"""
        values = [None] * len(names)
        for i, a in enumerate(node.args):
            if i >= len(names):
                _bad(node, f"{ast.unparse(node.func)} 的参数太多")
            values[i] = a
        for kw in node.keywords:
            if kw.arg not in names:
                _bad(node, f"{ast.unparse(node.func)} 没有参数 {kw.arg}")
            values[names.index(kw.arg)] = kw.value
        return values

    def call(self, node, scope):
        f = node.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "cpu":
            if f.attr == "load":
                addr, size, sign = self.args(node, scope, ["addr", "size", "sign"])
                return (f"load({self.expr(addr, scope)}, {self.expr(size, scope) if size else 'V(4L)'}, "
                        f"{('t(' + self.expr(sign, scope) + ')') if sign else 'false'})")
            if f.attr == "reg":
                return f"reg({self.expr(node.args[0], scope)})"
            _bad(node, f"cpu.{f.attr}(...) 不能当作值使用")
        if isinstance(f, ast.Attribute) and f.attr == "bit_length" and not node.args:
            return f"bitLength({self.expr(f.value, scope)})"
        if not isinstance(f, ast.Name):
            _bad(node, f"不支持调用 {ast.unparse(f)}")
        name = f.id
        if node.keywords and name not in ("signed",):
            _bad(node, f"{name}(...) 不支持关键字参数")
        a = [self.expr(x, scope) for x in node.args]
        if name in self.helpers:
            return f"f_{name}({', '.join(a)})"
        if name == "signed":
            bits = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "bits"), None)
            return f"signedOf({a[0]}, {self.expr(bits, scope) if bits else 'V(32L)'})"
        if name in ("u32", "ones", "clz", "ctz", "abs") and len(a) == 1:
            return f"{name}Of({a[0]})"
        if name == "bits" and len(a) in (2, 3):
            return f"bitsOf({a[0]}, {a[1]}, {a[2] if len(a) == 3 else a[1]})"
        if name in ("sext", "zext") and len(a) == 2:
            return f"{name}Of({a[0]}, {a[1]})"
        if name == "cat" and a and len(a) % 2 == 0:
            return f"catOf(new BigInteger[]{{{', '.join(a)}}})"
        if name in ("min", "max") and len(a) >= 2:
            return f"{name}Of(new BigInteger[]{{{', '.join(a)}}})"
        if name == "int" and len(a) == 1:
            return a[0]
        if name == "bool" and len(a) == 1:
            return f"b(t({a[0]}))"
        _bad(node, f"不支持函数 {name}(...)")

    # --- 语句
    def assigned_names(self, body):
        names = []
        for n in ast.walk(ast.Module(body=body, type_ignores=[])):
            targets = []
            if isinstance(n, ast.Assign):
                targets = n.targets
            elif isinstance(n, (ast.AugAssign, ast.For)):
                targets = [n.target]
            for t in targets:
                for x in ast.walk(t):
                    if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store) and x.id not in names:
                        names.append(x.id)
        return names

    def assign_to(self, target, value_java, scope, out, ind):
        if isinstance(target, ast.Name):
            out.append(f"{ind}{self.name(target.id)} = {value_java};")
        elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id == "R":
            out.append(f"{ind}setReg({self.expr(target.slice, scope)}, {value_java});")
        else:
            _bad(target, f"不支持给 {ast.unparse(target)} 赋值")

    def block(self, body, scope, out, ind, in_helper):
        for s in body:
            self.stmt(s, scope, out, ind, in_helper)

    def stmt(self, s, scope, out, ind, in_helper):
        if isinstance(s, ast.Assign):
            if len(s.targets) != 1:
                _bad(s, "不支持连续赋值 a = b = ...")
            target = s.targets[0]
            if isinstance(target, ast.Tuple):
                if not isinstance(s.value, ast.Tuple) or len(s.value.elts) != len(target.elts):
                    _bad(s, "元组赋值两边的个数要一致")
                temps = []
                for v in s.value.elts:
                    self.tmp += 1
                    out.append(f"{ind}BigInteger tmp{self.tmp} = {self.expr(v, scope)};")
                    temps.append(f"tmp{self.tmp}")
                for t, tmp in zip(target.elts, temps):
                    self.assign_to(t, tmp, scope, out, ind)
                return
            self.assign_to(target, self.expr(s.value, scope), scope, out, ind)
            return
        if isinstance(s, ast.AugAssign):
            fake = ast.BinOp(left=ast.Name(id=s.target.id, ctx=ast.Load()) if isinstance(s.target, ast.Name) else s.target,
                             op=s.op, right=s.value)
            ast.copy_location(fake, s)
            if isinstance(s.target, ast.Subscript):
                fake.left = ast.Subscript(value=s.target.value, slice=s.target.slice, ctx=ast.Load())
            self.assign_to(s.target, self.expr(fake, scope), scope, out, ind)
            return
        if isinstance(s, ast.If):
            out.append(f"{ind}if (t({self.expr(s.test, scope)})) {{")
            self.block(s.body, scope, out, ind + "    ", in_helper)
            if s.orelse:
                out.append(f"{ind}}} else {{")
                self.block(s.orelse, scope, out, ind + "    ", in_helper)
            out.append(f"{ind}}}")
            return
        if isinstance(s, ast.For):
            it = s.iter
            if not (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range" and 1 <= len(it.args) <= 3):
                _bad(s, "for 循环只支持 for i in range(...)")
            if not isinstance(s.target, ast.Name):
                _bad(s, "for 循环变量只能是一个名字")
            if s.orelse:
                _bad(s, "不支持 for ... else")
            a = [self.expr(x, scope) for x in it.args]
            start, stop, step = ("ZERO", a[0], "ONE") if len(a) == 1 else (a[0], a[1], "ONE") if len(a) == 2 else a
            self.tmp += 1
            k = self.tmp
            out.append(f"{ind}BigInteger stop{k} = {stop}, step{k} = {step};")
            out.append(f"{ind}if (step{k}.signum() == 0) throw fail(\"range() 的步长不能为 0\");")
            out.append(f"{ind}for (BigInteger i{k} = {start}; inRange(i{k}, stop{k}, step{k}); i{k} = i{k}.add(step{k})) {{")
            out.append(f"{ind}    {self.name(s.target.id)} = i{k};")
            self.block(s.body, scope, out, ind + "    ", in_helper)
            out.append(f"{ind}}}")
            return
        if isinstance(s, ast.While):
            if s.orelse:
                _bad(s, "不支持 while ... else")
            out.append(f"{ind}while (t({self.expr(s.test, scope)})) {{")
            out.append(f"{ind}    if (++loopGuard > 10000000) throw fail(\"循环次数过多\");")
            self.block(s.body, scope, out, ind + "    ", in_helper)
            out.append(f"{ind}}}")
            return
        if isinstance(s, ast.Break):
            out.append(f"{ind}if (true) break;")
            return
        if isinstance(s, ast.Continue):
            out.append(f"{ind}if (true) continue;")
            return
        if isinstance(s, ast.Pass):
            return
        if isinstance(s, ast.Return):
            if in_helper:
                out.append(f"{ind}if (true) return {self.expr(s.value, scope) if s.value else 'ZERO'};")
            else:
                if s.value is not None:
                    _bad(s, "语义函数里的 return 不能带返回值")
                out.append(f"{ind}if (true) return;")
            return
        if isinstance(s, ast.Raise):
            msg = "参考语义报告了题目保证不会出现的情况"
            exc = s.exc
            if isinstance(exc, ast.Call) and exc.args and isinstance(exc.args[0], ast.Constant) and isinstance(exc.args[0].value, str):
                msg = exc.args[0].value
            out.append(f"{ind}if (true) throw fail({java_str(msg)});")
            return
        if isinstance(s, ast.Expr):
            v = s.value
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                return                                 # 文档字符串
            if isinstance(v, ast.Call):
                f = v.func
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "cpu":
                    m = f.attr
                    if m in ("set_reg", "write_reg"):
                        i, val = self.args(v, scope, ["index", "value"])
                        out.append(f"{ind}setReg({self.expr(i, scope)}, {self.expr(val, scope)});")
                        return
                    if m == "set_hilo":
                        h, l = self.args(v, scope, ["hi", "lo"])
                        out.append(f"{ind}setHiLo({self.expr(h, scope)}, {self.expr(l, scope)});")
                        return
                    if m == "store":
                        a, size, val = self.args(v, scope, ["addr", "size", "value"])
                        out.append(f"{ind}store({self.expr(a, scope)}, {self.expr(size, scope)}, {self.expr(val, scope)});")
                        return
                    if m in ("jump", "branch"):
                        (tgt,) = self.args(v, scope, ["target"])
                        out.append(f"{ind}jump({self.expr(tgt, scope)});")
                        return
                    if m == "link":
                        (r,) = self.args(v, scope, ["reg"])
                        out.append(f"{ind}link({self.expr(r, scope) if r else 'V(31L)'});")
                        return
                    if m == "annul":
                        out.append(f"{ind}annul = true;")
                        return
                    if m == "exception":
                        _bad(v, "cpu.exception 是 P7 的异常，课程 MARS 的新指令里没法表达")
                    if m == "load":
                        out.append(f"{ind}{self.expr(v, scope)};")
                        return
                    _bad(v, f"不支持 cpu.{m}(...)")
                if isinstance(f, ast.Name) and f.id in self.helpers:
                    out.append(f"{ind}{self.expr(v, scope)};")
                    return
            _bad(s, f"这行语句没有效果或不支持：{ast.unparse(s)}")
        _bad(s, f"不支持的语句：{type(s).__name__}")


RUNTIME = r'''
    // ======================== 以下是 CO Card 生成的运行时，照抄 Python 的整数语义 ========================
    private static final BigInteger ZERO = BigInteger.ZERO, ONE = BigInteger.ONE;
    private static final BigInteger M32 = BigInteger.ONE.shiftLeft(32).subtract(BigInteger.ONE);

    private ProgramStatement stmt;
    private int thisPc;
    private int[] wReg = new int[64];
    private int[] wVal = new int[64];
    private int nReg;
    private int[] sAddr = new int[64];
    private int[] sSize = new int[64];
    private int[] sVal = new int[64];
    private int nStore;
    private boolean hiloSet, jumpSet, annul;
    private int newHi, newLo, jumpTarget;
    private long loopGuard;

    private static BigInteger V(long x) { return BigInteger.valueOf(x); }
    private static BigInteger u(int x) { return BigInteger.valueOf(x & 0xffffffffL); }
    private static boolean t(BigInteger x) { return x.signum() != 0; }
    private static BigInteger b(boolean x) { return x ? ONE : ZERO; }
    private static int i32(BigInteger x) { return (int) x.and(M32).longValue(); }
    private static int small(BigInteger x) {
        if (x.bitLength() > 31) throw new IllegalArgumentException("数值过大：" + x);
        return x.intValue();
    }

    private ProcessingException fail(String message) { return new ProcessingException(stmt, message); }

    private static BigInteger add(BigInteger a, BigInteger b) { return a.add(b); }
    private static BigInteger sub(BigInteger a, BigInteger b) { return a.subtract(b); }
    private static BigInteger mul(BigInteger a, BigInteger b) { return a.multiply(b); }
    private static BigInteger and(BigInteger a, BigInteger b) { return a.and(b); }
    private static BigInteger or(BigInteger a, BigInteger b) { return a.or(b); }
    private static BigInteger xor(BigInteger a, BigInteger b) { return a.xor(b); }
    private static BigInteger shl(BigInteger a, BigInteger n) { return a.shiftLeft(small(n)); }
    private static BigInteger shr(BigInteger a, BigInteger n) { return a.shiftRight(small(n)); }
    private static BigInteger pow(BigInteger a, BigInteger n) { return a.pow(small(n)); }
    private BigInteger fdiv(BigInteger a, BigInteger b) throws ProcessingException {
        if (b.signum() == 0) throw fail("除数为 0");
        BigInteger[] qr = a.divideAndRemainder(b);
        if (qr[1].signum() != 0 && qr[1].signum() != b.signum()) return qr[0].subtract(ONE);
        return qr[0];
    }
    private BigInteger fmod(BigInteger a, BigInteger b) throws ProcessingException { return a.subtract(fdiv(a, b).multiply(b)); }
    private static boolean inRange(BigInteger i, BigInteger stop, BigInteger step) {
        return step.signum() > 0 ? i.compareTo(stop) < 0 : i.compareTo(stop) > 0;
    }

    private static BigInteger u32Of(BigInteger x) { return x.and(M32); }
    private static BigInteger signedOf(BigInteger x, BigInteger bits) {
        int n = small(bits);
        BigInteger m = ONE.shiftLeft(n).subtract(ONE);
        BigInteger v = x.and(m);
        return v.testBit(n - 1) ? v.subtract(ONE.shiftLeft(n)) : v;
    }
    private static BigInteger onesOf(BigInteger x) { return V(x.and(M32).bitCount()); }
    private static BigInteger clzOf(BigInteger x) { return V(32 - x.and(M32).bitLength()); }
    private static BigInteger ctzOf(BigInteger x) {
        BigInteger v = x.and(M32);
        return v.signum() == 0 ? V(32) : V(v.getLowestSetBit());
    }
    private static BigInteger absOf(BigInteger x) { return x.abs(); }
    private static BigInteger bitLength(BigInteger x) { return V(x.bitLength()); }
    private static BigInteger bitsOf(BigInteger x, BigInteger hi, BigInteger lo) {
        int h = small(hi), l = small(lo);
        return x.shiftRight(l).and(ONE.shiftLeft(h - l + 1).subtract(ONE));
    }
    private static BigInteger sextOf(BigInteger x, BigInteger width) { return signedOf(x, width).and(M32); }
    private static BigInteger zextOf(BigInteger x, BigInteger width) { return x.and(ONE.shiftLeft(small(width)).subtract(ONE)); }
    private static BigInteger catOf(BigInteger[] parts) {
        BigInteger v = ZERO;
        for (int i = 0; i < parts.length; i += 2) {
            int w = small(parts[i + 1]);
            v = v.shiftLeft(w).or(parts[i].and(ONE.shiftLeft(w).subtract(ONE)));
        }
        return v.and(M32);
    }
    private static BigInteger minOf(BigInteger[] xs) { BigInteger m = xs[0]; for (BigInteger x : xs) if (x.compareTo(m) < 0) m = x; return m; }
    private static BigInteger maxOf(BigInteger[] xs) { BigInteger m = xs[0]; for (BigInteger x : xs) if (x.compareTo(m) > 0) m = x; return m; }

    // ---- 读：寄存器读到的是这条指令执行前的值（写入都缓存到最后）
    private static BigInteger reg(BigInteger index) { return u(RegisterFile.getValue(index.and(V(31)).intValue())); }
    private static BigInteger hiValue() { return u(RegisterFile.getValue(33)); }
    private static BigInteger loValue() { return u(RegisterFile.getValue(34)); }
    private BigInteger load(BigInteger addr, BigInteger size, boolean sign) throws ProcessingException {
        int a = i32(addr), n = small(size);
        long v;
        try {
            if (n == 4) v = Globals.memory.getWord(a) & 0xffffffffL;
            else if (n == 2) v = Globals.memory.getHalf(a) & 0xffffL;
            else if (n == 1) v = Globals.memory.getByte(a) & 0xffL;
            else throw fail("cpu.load 的宽度只能是 1、2、4");
        } catch (AddressErrorException e) {
            throw new ProcessingException(stmt, e);
        }
        if (sign && n < 4 && ((v >> (8 * n - 1)) & 1) == 1) v = (v - (1L << (8 * n))) & 0xffffffffL;
        return V(v);
    }

    // ---- 写：先缓存
    private void setReg(BigInteger index, BigInteger value) {
        wReg[nReg] = index.and(V(31)).intValue();
        wVal[nReg] = i32(value);
        nReg++;
    }
    private void setHiLo(BigInteger hi, BigInteger lo) { hiloSet = true; newHi = i32(hi); newLo = i32(lo); }
    private void store(BigInteger addr, BigInteger size, BigInteger value) throws ProcessingException {
        int n = small(size);
        if (n != 1 && n != 2 && n != 4) throw fail("cpu.store 的宽度只能是 1、2、4");
        sAddr[nStore] = i32(addr); sSize[nStore] = n; sVal[nStore] = i32(value); nStore++;
    }
    private void jump(BigInteger target) { jumpSet = true; jumpTarget = i32(target); }
    private void link(BigInteger index) {
        boolean delayed = Globals.getSettings().getDelayedBranchingEnabled();
        setReg(index, u(thisPc + (delayed ? 8 : 4)));
    }

    // ---- 指令结束：按 CO Card 的顺序生效（先写内存，再写 HI/LO，最后写寄存器；然后处理跳转）
    private void commit() throws ProcessingException {
        try {
            for (int i = 0; i < nStore; i++) {
                if (sSize[i] == 4) Globals.memory.setWord(sAddr[i], sVal[i]);
                else if (sSize[i] == 2) Globals.memory.setHalf(sAddr[i], sVal[i] & 0xffff);
                else Globals.memory.setByte(sAddr[i], sVal[i] & 0xff);
            }
        } catch (AddressErrorException e) {
            throw new ProcessingException(stmt, e);
        }
        if (hiloSet) {
            RegisterFile.updateRegister(33, newHi);
            RegisterFile.updateRegister(34, newLo);
        }
        for (int i = 0; i < nReg; i++) RegisterFile.updateRegister(wReg[i], wVal[i]);
        boolean delayed = Globals.getSettings().getDelayedBranchingEnabled();
        if (jumpSet) {
            if (delayed && !annul) DelayedBranch.register(jumpTarget);
            else RegisterFile.setProgramCounter(jumpTarget);
        } else if (annul && delayed) {
            RegisterFile.setProgramCounter(thisPc + 8);       // 作废延迟槽：直接跳过下一条
        }
    }
'''


def _signed_use(func_node):
    """语义里用到了有符号立即数（simm / offset / label 之外按有符号理解）。"""
    params = [a.arg for a in func_node.args.args[1:]]
    return any(p in ("simm", "offset") for p in params)


def generate(text, custom_name=None, description=""):
    """text：题目文件 / 新指令声明全文。返回 dict(name, java, template, encoding, format)。"""
    from .custom import parse_customs
    customs = parse_customs(text)
    if not customs:
        raise Untranslatable("没有找到 @instr 声明的新指令")
    if custom_name:
        customs = [c for c in customs if c.name == custom_name]
        if not customs:
            raise Untranslatable(f"没有找到新指令 {custom_name}")
    custom = customs[0]
    tree = ast.parse(text)
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    sem = funcs.get(getattr(custom.func, "__name__", ""))
    if sem is None:
        raise Untranslatable("找不到语义函数的源码")
    if sem.args.vararg or sem.args.kwarg or sem.args.defaults:
        _bad(sem, "语义函数的参数只能是 cpu 和字段名")
    consts = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            try:
                v = ast.literal_eval(n.value)
            except Exception:
                continue
            if isinstance(v, int) and not isinstance(v, bool):
                consts[n.targets[0].id] = v
    helper_defs = {k: v for k, v in funcs.items()
                   if k != sem.name and not any(isinstance(d, ast.Call) and getattr(d.func, "id", "") == "instr" for d in v.decorator_list)}
    # 语义函数里内嵌的辅助函数（不能引用外层变量）提出来当普通辅助函数
    nested = [n for n in sem.body if isinstance(n, ast.FunctionDef)]
    for n in nested:
        helper_defs[n.name] = n
    sem.body = [n for n in sem.body if not isinstance(n, ast.FunctionDef)]
    tr = Translator(consts, set(helper_defs))
    template, encoding, fmt, operands = shape(custom, _signed_use(sem))
    java_name = custom.name
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", java_name) or java_name in JAVA_WORDS:
        raise Untranslatable(f"指令名 {java_name} 不能作为 Java 类名")

    body = []
    # 参数：从 MARS 的操作数恢复 CO Card 的字段值
    params = [a.arg for a in sem.args.args[1:]]
    field_index = {field: i for i, (_, field) in enumerate(operands)}
    pre = ["        int[] op = statement.getOperands();"]

    def field_val(field):
        if field not in field_index:
            return "0"
        return f"op[{field_index[field]}]"
    imm_kind = next((k for k, f in operands if f == "imm"), None)
    if imm_kind == "label":
        raw_imm = f"({field_val('imm')} & 0xffff)"
    else:
        raw_imm = f"({field_val('imm')} & 0xffff)"
    values = {
        "rs": f"V({field_val('rs')})", "rt": f"V({field_val('rt')})", "rd": f"V({field_val('rd')})",
        "base": f"V({field_val('rs')})", "shamt": f"V({field_val('shamt')} & 31)", "sa": f"V({field_val('shamt')} & 31)",
        "imm": f"V({raw_imm})", "uimm": f"V({raw_imm})", "simm": f"V((short) {raw_imm})", "offset": f"V((short) {raw_imm})",
        "label": f"u(thisPc + 4 + 4 * (short) {raw_imm})",
        "target": f"u(((thisPc + 4) & 0xF0000000) | (({field_val('target')} & 0x3ffffff) << 2))",
        "index": f"V({field_val('target')} & 0x3ffffff)",
    }
    for p in params:
        if p not in values:
            _bad(sem, f"语义函数的参数 {p} 无法识别")
    scope = set(params) | set(tr.assigned_names(sem.body))
    decls = [f"        BigInteger {tr.name(p)} = {values[p]};" for p in params]
    tr.block(sem.body, scope, body, "        ", False)

    helpers_java = []
    for hname, h in helper_defs.items():
        hp = [a.arg for a in h.args.args]
        hscope = set(hp) | set(tr.assigned_names(h.body))
        hb = []
        tr.block(h.body, hscope, hb, "        ", True)
        locals_ = [f"        BigInteger {tr.name(n)} = ZERO;" for n in tr.assigned_names(h.body) if n not in hp]
        sig = ", ".join(f"BigInteger {tr.name(p)}" for p in hp)
        helpers_java.append(f"    private BigInteger f_{hname}({sig}) throws ProcessingException {{\n"
                            + "\n".join(locals_ + hb) + "\n        return ZERO;\n    }\n")

    pool = "\n".join(f"    private static final BigInteger {n} = new BigInteger(\"{v}\");" for v, n in tr.const_pool.items())
    desc = (description or custom.title or custom.name).strip().replace("\n", " ")
    java = f"""import java.math.BigInteger;
import mars.Globals;
import mars.ProcessingException;
import mars.ProgramStatement;
import mars.mips.hardware.AddressErrorException;
import mars.mips.hardware.RegisterFile;
import mars.mips.instructions.InstructionLoad;
import mars.simulator.DelayedBranch;

/**
 * {custom.name}：由 CO Card 根据题目的参考语义自动生成。
 * 在课程 MARS 里用 Settings → Load Instruction 选择本文件（命令行：java -jar Mars.jar cl {custom.name} ...）。
 */
public class {java_name} implements InstructionLoad {{
    public String getTemplate() {{ return {java_str(template)}; }}
    public String getDescription() {{ return {java_str(desc)}; }}
    public String getFormatStr() {{ return {java_str(fmt)}; }}
    public String getEncoding() {{ return {java_str(encoding)}; }}

    public void simulate(ProgramStatement statement) throws ProcessingException {{
        stmt = statement;
        thisPc = RegisterFile.getProgramCounter() - 4;
        nReg = 0; nStore = 0; hiloSet = false; jumpSet = false; annul = false; loopGuard = 0;
{chr(10).join(pre)}
{chr(10).join(decls)}
        run(
{", ".join(tr.name(p) for p in params) if params else ""});
        commit();
    }}

    private void run({", ".join("BigInteger " + tr.name(p) for p in params)}) throws ProcessingException {{
{chr(10).join(f"        BigInteger {tr.name(n)} = ZERO;" for n in tr.assigned_names(sem.body) if n not in params)}
{chr(10).join(body)}
    }}

{"".join(helpers_java)}{pool}
{RUNTIME}}}
"""
    return dict(name=custom.name, java=java, template=template, encoding=encoding, format=fmt, custom=custom)


# ------------------------------------------------------------------ 编译

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

STUBS = Path(__file__).resolve().parent / "mars_stubs"


def find_javac():
    """找 JDK 的 javac。没有 JDK（只有 JRE）时返回 None。"""
    exe = "javac.exe" if os.name == "nt" else "javac"
    candidates = []
    home = os.environ.get("JAVA_HOME")
    if home:
        candidates.append(Path(home) / "bin" / exe)
    found = shutil.which("javac")
    if found:
        candidates.append(Path(found))
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            for vendor in ("Java", "Eclipse Adoptium", "Microsoft", "Zulu", "BellSoft", "Amazon Corretto", "OpenJDK", "Semeru"):
                folder = Path(base) / vendor
                if folder.is_dir():
                    candidates += sorted(folder.glob("*/bin/" + exe), reverse=True)
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def _release_flags(javac):
    try:
        out = subprocess.run([javac, "-version"], capture_output=True, text=True, timeout=30)
        text = (out.stdout + out.stderr).strip()
    except (OSError, subprocess.TimeoutExpired):
        return ["--release", "8"]
    m = re.search(r"javac\s+(\d+)(?:\.(\d+))?", text)
    if m and m.group(1) == "1":
        return ["-source", "8", "-target", "8"] if (m.group(2) or "8") >= "8" else None
    return ["--release", "8"]


def compile_java(name, java_src, javac=None):
    """返回 .class 的字节。失败时抛 ValueError（带中文说明）。"""
    javac = javac or find_javac()
    if not javac:
        raise ValueError("这台电脑上没有找到 JDK（javac）。生成 .class 需要 JDK 8 或更高版本：装好后重启 CO Card 即可。"
                         "题库自带的题已经预先编译好，不需要 JDK。")
    flags = _release_flags(javac)
    if flags is None:
        raise ValueError("javac 版本太旧，需要 JDK 8 或更高版本")
    with tempfile.TemporaryDirectory(prefix="cocard_javac_") as tmp:
        src = Path(tmp) / f"{name}.java"
        src.write_text(java_src, encoding="utf-8")
        out = Path(tmp) / "out"
        out.mkdir()
        cmd = [javac, *flags, "-encoding", "UTF-8", "-nowarn", "-Xlint:none", "-sourcepath", str(STUBS), "-d", str(out), str(src)]
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, **kw)
        target = out / f"{name}.class"
        if proc.returncode or not target.is_file():
            msg = "\n".join(l for l in (proc.stdout + proc.stderr).splitlines() if "warning" not in l.lower())[:1500]
            raise ValueError("编译生成的 Java 代码失败（这是 CO Card 翻译器的问题，请把这段信息反馈给作者）：\n" + msg)
        return target.read_bytes()


def text_hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------ 题库里的题：预编译 / 现场编译

PRE = Path(__file__).resolve().parent.parent / "problem_pack" / "classes"


def _cache_dir():
    from . import toolchain
    d = toolchain.ascii_work_root() / "classcache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build(decl, description="", javac=None, custom_name=None):
    """返回 dict(name, java, class_bytes, template, encoding, format, precompiled)。"""
    info = generate(decl, custom_name=custom_name, description=description)
    h = text_hash(info["java"])
    index = {}
    try:
        index = json.loads((PRE / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    entry = index.get(info["name"])
    if entry and entry.get("hash") == h and (PRE / f"{info['name']}.class").is_file():
        info.update(class_bytes=(PRE / f"{info['name']}.class").read_bytes(), precompiled=True)
        return info
    cached = _cache_dir() / f"{info['name']}-{h}.class"
    if cached.is_file():
        info.update(class_bytes=cached.read_bytes(), precompiled=False)
        return info
    data = compile_java(info["name"], info["java"], javac)
    cached.write_bytes(data)
    info.update(class_bytes=data, precompiled=False)
    return info


USAGE = """把 {name}.class 和课程的 Mars.jar 放在同一个文件夹里（必须同一个文件夹，MARS 只在自己旁边找）。
图形界面：Settings → Load Instruction，选 {name}.class，之后就能在汇编里写 {template}。
命令行：java -jar Mars.jar 程序.asm cl {name}.class …（其他参数照常，如 db、mc CompactLargeText、coL1）。"""


def mars_clash(name):
    """和课程 MARS 自带指令重名时的提示（导入的指令排在自带的后面，汇编时用不上）。"""
    from .probe import MARS_NAMES
    if name.lower() not in MARS_NAMES:
        return ""
    return (f"MARS 自带一条同名的 {name}。导入的指令排在自带指令后面，汇编 {name} 时 MARS 仍按自带的那条出码、执行。"
            f"如果本题语义和 MARS 自带的一样，跑出的写寄存器轨迹可以直接用，但 MARS 导出的机器码不是本题编码，"
            f"喂给 CPU 的机器码请按本题编码手写（或用 CO Card 的汇编器）；语义不一样的话，这个 .class 在 MARS 里起不了作用。")


def builtin_index():
    try:
        return json.loads((PRE / "builtin.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def is_precompiled(info):
    try:
        index = json.loads((PRE / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    entry = index.get(info["name"])
    return bool(entry and entry.get("hash") == text_hash(info["java"]) and (PRE / f"{info['name']}.class").is_file())
