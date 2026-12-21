"""把题面（或同学自己写的 RTL）翻译成 CO Card 的出题写法。

两步：
  parse_statement(text)  从粘贴的题面里认出指令名、写法、编码、RTL 和描述（认不出的留空让人填）
  translate(...)         把宽松写法的 RTL 逐行翻译成 Python 语义；遇到语义有歧义的地方不替人猜，
                         而是生成“问题”（比较按有符号还是无符号、地址不对齐怎么办……），
                         翻译不了的行单独标出来。

RTL 写法尽量宽松：← / <- / := 都算赋值；GPR[rs] / R[rs] / $rs；x_{31..0} / x[31:0] / x31..0 都是取位；
0^{32} 是重复；|| 是拼接；if … then / elif / else / endif（不写 endif 时按缩进）；for i in 0 .. 31 / endfor。
"""
import html as html_mod
import keyword
import re

# ---------------------------------------------------------------- 题面识别

FIELD_WIDTH = {"rs": 5, "rt": 5, "rd": 5, "base": 5, "sa": 5, "shamt": 5, "offset": 16, "immediate": 16, "imm": 16,
               "instr_index": 26, "target": 26, "index": 26, "code": 20}
FIELD_TOKEN = {"rs": "rs", "rt": "rt", "rd": "rd", "base": "base", "sa": "shamt", "shamt": "shamt",
               "offset": "offset16", "immediate": "imm16", "imm": "imm16", "instr_index": "target26",
               "target": "target26", "index": "target26"}



def _zx(code, w):
    """取低 w 位。w 为 32 时写成 u32(x)，和 zext(x, 32) 等价但更好读。"""
    return f"u32({code})" if w == 32 else f"zext({code}, {w})"

def _clean_html(text):
    t = text.replace("\r\n", "\n")
    t = re.sub(r"<sub>\s*(.*?)\s*</sub>", lambda m: "_{" + m.group(1) + "}", t, flags=re.S | re.I)
    t = re.sub(r"<sup>\s*(.*?)\s*</sup>", lambda m: "^{" + m.group(1) + "}", t, flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</(p|tr|pre|div|h\d|li)>", "\n", t, flags=re.I)
    t = re.sub(r"</t[dh]>", " | ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return html_mod.unescape(t)


def _section(text, names):
    """Markdown 标题（## 操作）或表格行里的小标题（操作 / 描述 …）下面的内容，直到下一个标题。"""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        bare = re.sub(r"^[#\s|*]+|[\s|*:：]+$", "", line)
        if bare in names:
            out = []
            for nxt in lines[i + 1:]:
                if re.match(r"^\s*#{1,6}\s", nxt):
                    break
                nb = re.sub(r"^[#\s|*]+|[\s|*:：]+$", "", nxt)
                if nb in SECTION_NAMES and nb not in names:
                    break
                out.append(nxt)
            return "\n".join(out).strip("\n")
    return ""


SECTION_NAMES = {"编码", "格式", "描述", "操作", "RTL", "伪代码", "限制与异常", "其他", "示例", "说明", "Operation",
                 "Description", "Format", "Encoding", "约束", "异常"}


def _strip_fence(block):
    block = re.sub(r"^\s*```\w*\s*\n|\n\s*```\s*$", "", block.strip("\n"))
    return block.strip("\n")


def _encoding_from_cells(cells):
    """cells：一行编码表格的格子文字。返回 (字段列表[(名字或常量, 位宽)], 从格子里读到的指令名)。"""
    out, width, name = [], 0, None
    for cell in cells:
        c = cell.strip().strip("`").strip()
        if not c:
            continue
        m = re.search(r"\b([01xX]{2,26})\b", c)
        word = re.sub(r"[^A-Za-z_ ]", " ", c).split()
        if m:
            out.append((m.group(1).lower(), len(m.group(1))))
            width += len(m.group(1))
            rest = [w for w in word if w.lower() not in ("x", "xx") and not re.fullmatch(r"[xX]+", w)]
            if rest and not name and not re.fullmatch(r"(?i)special|special2|regimm|op|opcode|funct", rest[0]):
                name = rest[0].lower()
            continue
        key = next((w.lower() for w in word if w.lower() in FIELD_WIDTH), None)
        if key is None:
            return None, None
        out.append((key, FIELD_WIDTH[key]))
        width += FIELD_WIDTH[key]
    return (out, name) if width == 32 else (None, None)


def _find_encoding(raw, clean):
    # 1) Markdown 表格的数据行
    for line in clean.split("\n"):
        if line.strip().startswith("|") and ".." not in line and not re.fullmatch(r"[\s|:-]+", line):
            cells = [c for c in line.strip().strip("|").split("|")]
            enc, name = _encoding_from_cells(cells)
            if enc:
                return enc, name
    # 2) HTML 表格：去掉写位号的格子（-top / -bottom）后按顺序取
    tds = re.findall(r'<td([^>]*)>(.*?)</td>', raw, flags=re.S | re.I)
    if tds:
        cells = [_clean_html(body) for attrs, body in tds
                 if not re.search(r'id="td-[a-z]+-(top|bottom)"|id="td-head"', attrs) and "colspan" not in attrs]
        for n in range(len(cells), 0, -1):
            enc, name = _encoding_from_cells(cells[:n])
            if enc:
                return enc, name
    # 3) 一行纯文本：000000 rs rt rd 00000 110000
    for line in clean.split("\n"):
        toks = line.replace("|", " ").split()
        if 3 <= len(toks) <= 8:
            enc, name = _encoding_from_cells(toks)
            if enc:
                return enc, name
    return None, None


FORMAT_RE = re.compile(r"^\s*`?([a-zA-Z][a-zA-Z0-9.]*)\s+((?:\$?[a-zA-Z_]+\s*(?:\(\s*\$?[a-zA-Z_]+\s*\))?\s*,\s*)*"
                       r"\$?[a-zA-Z_]+\s*(?:\(\s*\$?[a-zA-Z_]+\s*\))?)\s*`?\s*$")
OPERAND_WORDS = {"rs", "rt", "rd", "base", "offset", "immediate", "imm", "sa", "shamt", "target", "label", "instr_index", "index"}


def _find_format(clean):
    sec = _section(clean, {"格式", "Format"})
    for src in (sec, clean):
        for line in src.split("\n"):
            m = FORMAT_RE.match(line.strip().strip("|").strip())
            if m:
                ops = re.findall(r"[a-zA-Z_]+", m.group(2).replace("$", ""))
                if ops and all(o.lower() in OPERAND_WORDS for o in ops):
                    return m.group(1).lower(), m.group(2).replace("$", "")
        for line in src.split("\n"):                       # 只有助记符、没有操作数（如 shl）
            m = re.fullmatch(r"\s*`?([a-z][a-z0-9]*)`?\s*", line.strip().strip("|").strip())
            if m and src is sec:
                return m.group(1), ""
    return None, None


def parse_statement(text):
    """返回 dict(name, operands, encoding, stage, rtl, description, notes)。认不出的字段为 None / 空。"""
    raw = text or ""
    clean = _clean_html(raw)
    name_fmt, operands = _find_format(clean)
    enc, name_enc = _find_encoding(raw, clean)
    rtl = _strip_fence(_section(clean, {"操作", "RTL", "伪代码", "Operation"}))
    if not rtl:
        pre = re.search(r"<pre>(.*?)</pre>", raw, flags=re.S | re.I)
        if pre:
            rtl = _clean_html(pre.group(1)).strip("\n")
    if not rtl and re.search(r"←|<-|:=", clean):                 # 整段就是 RTL
        rtl = "\n".join(l for l in clean.split("\n") if l.strip() and not FORMAT_RE.match(l.strip()))
    desc = _section(clean, {"描述", "Description", "说明"}).strip()
    other = "\n".join(s for s in (_section(clean, {"限制与异常", "其他", "约束", "异常"}),) if s).strip()
    stage = None
    m = re.search(r"项目\s*[：:]\s*(P[3-7])|^#\s*(P[3-7])_", clean, flags=re.M)
    if m:
        stage = m.group(1) or m.group(2)
    name = name_fmt or name_enc
    if not name:                                   # 标题里的名字：# P4_swrr_2020_blog / # P5_L4_addei_2022
        m = re.search(r"^#\s*P[3-7]_(?:[LM]\d+_)?([A-Za-z][A-Za-z0-9]*)_", clean, flags=re.M)
        if m:
            name = m.group(1).lower()
    guessed = False
    if operands is None and enc:
        operands, guessed = default_operands(enc), True
    return dict(name=name, operands=operands, operands_guessed=guessed, encoding=enc, stage=stage,
                rtl=rtl.strip("\n"), description=desc, notes=other)


def default_operands(encoding):
    """题面没写指令格式时，按编码里出现的字段猜一个常见写法。"""
    f = [x for x, _ in encoding]
    if "instr_index" in f or "target" in f:
        return "target"
    if "base" in f:
        return "rt, offset(base)" if "rt" in f else "offset(base)"
    if "offset" in f:
        return ", ".join([x for x in ("rs", "rt") if x in f] + ["offset"])
    if "immediate" in f or "imm" in f:
        return ", ".join([x for x in ("rt", "rs") if x in f] + ["immediate"])
    regs = [x for x in ("rd", "rs", "rt") if x in f]
    if "sa" in f:
        regs = [x for x in ("rd", "rt") if x in f] + ["sa"]
    return ", ".join(regs)


def changes_pc(rtl):
    return bool(re.search(r"(?im)\bPC\s*(←|<-|:=)|nullify", rtl or ""))


def syntax_and_pattern(name, operands, encoding, branch=True):
    """题面格式和编码 → 出题写法的 (写法, 编码模式, 需要人填的提示列表)。
    branch：语义里会改 PC 时，单独的 offset 操作数写成 label（汇编里写标签）。"""
    todo = []
    ops = [o.strip() for o in (operands or "").split(",") if o.strip()]
    is_branch = branch and any(o.lower() == "offset" for o in ops) and not any("(" in o for o in ops)
    words = []
    for o in ops:
        m = re.fullmatch(r"(\w+)\s*\(\s*(\w+)\s*\)", o)
        if m:
            words.append("offset(base)" if m.group(2).lower() in ("base", "rs") else f"{m.group(1)}({m.group(2)})")
            continue
        low = o.lower()
        words.append({"immediate": "imm", "imm": "imm", "sa": "shamt", "shamt": "shamt", "instr_index": "target",
                      "index": "target", "target": "target", "label": "label",
                      "offset": "label" if is_branch else "imm"}.get(low, low))
    syntax = f"{name} " + ", ".join(words) if words else name
    pattern = []
    for i, (f, w) in enumerate(encoding or []):
        if re.fullmatch(r"[01x]+", f):
            if "x" in f:
                if i == 0:
                    todo.append("opcode")
                    pattern.append("x" * w)
                elif i == len(encoding) - 1 and w == 6:
                    todo.append("funct")
                    pattern.append("x" * w)
                else:
                    pattern.append("0" * w)
            else:
                pattern.append(f)
        else:
            pattern.append(FIELD_TOKEN.get(f, f))
    return syntax, " ".join(pattern), todo


# ---------------------------------------------------------------- RTL 规范化

SYMBOLS = [("←", "<-"), (":=", "<-"), ("≠", "!="), ("≤", "<="), ("≥", ">="), ("−", "-"), ("–", "-"), ("×", "*"),
           ("÷", "/"), ("⊕", " xor "), ("¬", " not "), ("∧", " and "), ("∨", " or "), ("（", "("), ("）", ")"),
           ("，", ","), ("：", ":"), ("；", ";"), ("‖", "||"), ("…", ".."), ("⋯", ".."), ("...", "..")]


def normalize_line(line):
    s = line.replace("\u00a0", " ")
    s = re.sub(r"^\s*\|\s*$|^\s*\|\s+|\s+\|\s*$", "", s)          # 表格残留的竖线
    for a, b in SYMBOLS:
        s = s.replace(a, b)
    s = re.sub(r"(//|#|--)\s.*$", "", s)
    s = re.sub(r"\s*;\s*$", "", s.rstrip())
    return s


class RtlError(ValueError):
    pass


# ---------------------------------------------------------------- 词法

TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)
  | (?P<num>0[xX][0-9a-fA-F_]+|0[bB][01_]+|\d+)
  | (?P<op><-|\|\||<<|>>>|>>|<=|>=|!=|==|\.\.|&&|[-+*/%&|^~!<>=()\[\]{},_:?$])
  | (?P<id>[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z][A-Za-z0-9]*)*)
""", re.X)


def tokenize(s):
    out, pos = [], 0
    while pos < len(s):
        m = TOKEN_RE.match(s, pos)
        if not m:
            raise RtlError(f"看不懂这个符号：{s[pos]!r}")
        kind = m.lastgroup
        if kind != "ws":
            out.append((kind, m.group()))
        pos = m.end()
    return out


# ---------------------------------------------------------------- 表达式

class E:
    """表达式结点：code 是 Python 代码；width 为 None 表示位宽不定；
    uns 表示明确是无符号（0||x、zero_extend）；sig 表示明确有符号（signed()、sign_extend 后再比较也不算）。"""

    def __init__(self, code, width=None, uns=False, sig=False, const=None, kind=None):
        self.code, self.width, self.uns, self.sig, self.const, self.kind = code, width, uns, sig, const, kind


ARRAYS = {"gpr": "gpr", "r": "gpr", "reg": "gpr", "regs": "gpr", "grf": "gpr", "rf": "gpr",
          "memory": "mem", "mem": "mem", "dm": "mem", "m": "mem"}
FIELDS = {"rs": ("rs", 5), "rt": ("rt", 5), "rd": ("rd", 5), "base": ("base", 5), "sa": ("shamt", 5), "shamt": ("shamt", 5),
          "offset": ("imm", 16), "immediate": ("imm", 16), "imm": ("imm", 16), "imm16": ("imm", 16), "immed": ("imm", 16),
          "instrindex": ("index", 26), "instr": ("index", 26), "index": ("index", 26), "target": ("index", 26)}
FUNCS = {"signextend": "sext", "signext": "sext", "sext": "sext", "signextended": "sext", "sext32": "sext",
         "zeroextend": "zext", "zeroext": "zext", "zext": "zext", "unsignedextend": "zext",
         "abs": "abs", "min": "min", "max": "max", "signed": "signed", "unsigned": "unsigned",
         "countones": "ones", "popcount": "ones", "bitcount": "ones", "ones": "ones", "countone": "ones",
         "countleadingzeros": "clz", "clz": "clz", "leadingzeros": "clz", "countleadingones": "clo", "clo": "clo",
         "counttrailingzeros": "ctz", "ctz": "ctz", "trailingzeros": "ctz",
         "nullifycurrentinstruction": "nullify", "nullify": "nullify", "signalexception": "exception",
         "reverse": "rev", "bitreverse": "rev", "bitwisenot": "bitnot", "bitnot": "bitnot", "invert": "bitnot",
         "countsuffixzeros": "ctz", "suffixzeros": "ctz", "oneextend": "oext", "oneext": "oext", "countones32": "ones",
         "countone": "ones", "sm2tc": "sm2tc"}

# 题面在“def:”里用一句话定义的函数：按说明里的关键词对应到已知函数
FUNC_HINTS = [(r"后缀\s*0|末尾.{0,4}0|尾部.{0,4}0|trailing\s*zero", "ctz"), (r"前导\s*0|leading\s*zero", "clz"),
              (r"前导\s*1|leading\s*one", "clo"), (r"1\s*的(个数|数量)|含\s*1|popcount|one\s*count", "ones"),
              (r"按位取反|取反", "bitnot"), (r"原码.*补码", "sm2tc"), (r"1\s*扩展|高位补\s*1|one[_\s]*extend", "oext"),
              (r"符号扩展", "sext"), (r"零扩展|0\s*扩展", "zext"), (r"(逆序|倒序|反转|翻转)", "rev"), (r"绝对值", "abs")]
BUILTIN_NAMES = set(dir(__builtins__)) if isinstance(__builtins__, dict) is False else set(__builtins__)
RESERVED = {"cpu", "R", "rs", "rt", "rd", "base", "imm", "shamt", "index", "u32", "signed", "ones", "clz", "ctz",
            "bits", "sext", "zext", "cat", "MASK", "hi", "lo", "abs", "min", "max", "range", "len", "sum", "int", "bool"}


WORD_OPS = {"and", "or", "not", "xor", "mod", "div", "then", "else", "bitand", "bitor", "sll", "srl", "sra"}


def _wmax(*ws):
    ws = [w for w in ws if w is not None]
    return max(ws) if ws else None


class Parser:
    def __init__(self, ctx, tokens, line_no):
        self.ctx, self.toks, self.i, self.line = ctx, tokens, 0, line_no

    def peek(self, k=0):
        return self.toks[self.i + k] if self.i + k < len(self.toks) else (None, None)

    def take(self, value=None):
        tok = self.peek()
        if tok[0] is None or (value is not None and tok[1].lower() != value):
            raise RtlError(f"这里应该是 {value!r}" if value else "这一行没写完")
        self.i += 1
        return tok

    def at(self, *values):
        t = self.peek()
        return t[0] is not None and t[1].lower() in values

    def done(self):
        return self.i >= len(self.toks)

    # 优先级从低到高
    def expr(self):
        c = self.logic_or()
        if self.peek()[1] == "?":                     # cond ? a : b
            self.take()
            a = self.expr()
            self.take(":")
            b = self.expr()
            return E(f"({a.code} if {c.code} else {b.code})", _wmax(a.width, b.width) if isinstance(a.width, int) and isinstance(b.width, int) else None)
        return c

    def logic_or(self):
        left = self.logic_and()
        while self.at("or"):
            self.take()
            right = self.logic_and()
            left = E(f"({left.code} or {right.code})", 1, kind="bool")
        return left

    def logic_and(self):
        left = self.logic_not()
        while self.at("and", "&&"):
            self.take()
            right = self.logic_not()
            left = E(f"({left.code} and {right.code})", 1, kind="bool")
        return left

    def logic_not(self):
        if self.at("not"):
            self.take()
            inner = self.logic_not()
            return E(f"(not {inner.code})", 1, kind="bool")
        return self.compare()

    def compare(self):
        left = self.concat()
        ops = {"=": "==", "==": "==", "!=": "!=", "<": "<", ">": ">", "<=": "<=", ">=": ">="}
        if self.peek()[1] in ops:
            op = ops[self.take()[1]]
            right = self.concat()
            return self.ctx.compare(left, op, right, self.line)
        return left

    def concat(self):
        parts = [self.bitor()]
        while self.at("||"):
            self.take()
            parts.append(self.bitor())
        if len(parts) == 1:
            return parts[0]
        return self.ctx.concat(parts, self.line)

    def bitor(self):
        left = self.bitxor()
        while self.peek()[1] == "|" or self.at("bitor"):
            self.take()
            right = self.bitxor()
            left = E(f"({left.code} | {right.code})", _wmax(left.width, right.width))
        return left

    def bitxor(self):
        left = self.bitand()
        while self.at("xor") or (self.peek()[1] == "^" and self.peek(1)[1] != "{"):
            self.take()
            right = self.bitand()
            left = E(f"({left.code} ^ {right.code})", _wmax(left.width, right.width))
        return left

    def bitand(self):
        left = self.shift()
        while self.peek()[1] == "&" or self.at("bitand"):
            self.take()
            right = self.shift()
            left = E(f"({left.code} & {right.code})", _wmax(left.width, right.width))
        return left

    def shift(self):
        left = self.additive()
        while self.peek()[1] in ("<<", ">>", ">>>") or self.at("sll", "srl", "sra"):
            op = self.take()[1].lower()
            right = self.additive()
            if op in (">>>", "sra"):
                w = left.width or 32
                left = E(f"(signed({left.code}, {w}) >> {right.code})", w)
                self.ctx.note(self.line, "“>>>”按算术右移（Verilog 的写法）翻译")
            elif op in ("<<", "sll"):
                lw = left.width if isinstance(left.width, int) else None
                left = E(_zx(f"({left.code} << {right.code})", lw), lw) if lw and lw >= 32 else E(f"({left.code} << {right.code})", None)
            else:
                left = E(f"({left.code} >> {right.code})", left.width)
        return left

    def additive(self):
        left = self.term()
        while self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            right = self.term()
            left = self.ctx.wrap(E(f"({left.code} {op} {right.code})", _wmax(left.width, right.width)), left, right)
        return left

    def term(self):
        left = self.unary()
        while self.peek()[1] in ("*", "/", "%") or self.at("mod", "div"):
            op = self.take()[1].lower()
            right = self.unary()
            if op == "*":
                left = self.ctx.multiply(left, right, self.line)
            else:
                left = self.ctx.divide(left, "%" if op in ("%", "mod") else "/", right, self.line)
        return left

    def unary(self):
        t = self.peek()[1]
        if t == "-":
            self.take()
            inner = self.unary()
            return E(f"(-{inner.code})", inner.width, const=-inner.const if inner.const is not None else None)
        if t in ("~", "!"):
            self.take()
            inner = self.unary()
            if t == "!" and inner.kind == "bool":
                return E(f"(not {inner.code})", 1, kind="bool")
            w = inner.width or 32
            return E(f"(~{inner.code} & 0x{(1 << w) - 1:x})", w)
        return self.postfix(self.atom())

    def postfix(self, e):
        while True:
            t = self.peek()[1]
            nk = self.peek()[0]
            if e.const is not None and nk == "id" and t.lower() not in WORD_OPS:      # 8i → 8*i
                right = self.postfix(self.atom())
                e = E(f"({e.code} * {right.code})", None)
                continue
            if nk in ("num", "id") and t.lower() not in WORD_OPS and e.kind != "bool" and self._slice_ahead():
                hi = self.additive()                       # memword 8*byte-1..0：下标丢了只剩空格
                self.take("..")
                lo = self.additive()
                e = self.ctx.bits(e, hi, lo)
                continue
            if t == "_" or (t == "[" and e.kind not in ("array",)):
                e = self.slice(e)
            elif t == "^" and (self.peek(1)[1] == "{" or e.const in (0, 1) or e.width == 1):
                self.take()
                braced = self.peek()[1] == "{"
                if braced:
                    self.take()
                n = self.expr()
                if braced:
                    self.take("}")
                e = self.ctx.replicate(e, n, self.line)
            else:
                return e

    def _slice_ahead(self):
        depth = 0
        for k in range(self.i, len(self.toks)):
            kind, v = self.toks[k]
            if v == "(":
                depth += 1
            elif v == ")":
                if depth == 0:
                    return False
                depth -= 1
            elif depth == 0 and (v in ("||", ",", "<-", "=", "!=", "<", ">", "<=", ">=") or v.lower() in ("then", "and", "or")):
                return False
            elif depth == 0 and v == "..":
                return True
        return False

    def slice(self, e):
        opener = self.take()[1]
        close = None
        if opener == "_":
            if self.peek()[1] == "{":
                self.take()
                close = "}"
            # x_31 / x_31..0 不带括号
        else:
            close = "]"
        hi = self.additive()
        lo = None
        if self.peek()[1] in ("..", ":"):
            self.take()
            lo = self.additive()
        if close:
            self.take(close)
        return self.ctx.bits(e, hi, lo)

    def atom(self):
        kind, val = self.peek()
        if kind is None:
            raise RtlError("这一行没写完")
        if val == "(":
            self.take()
            e = self.expr()
            self.take(")")
            return E(f"({e.code})", e.width, e.uns, e.sig, e.const, e.kind)
        if val == "{":                                    # Verilog 风格拼接 {a, b}
            self.take()
            parts = [self.expr()]
            while self.peek()[1] == ",":
                self.take()
                parts.append(self.expr())
            self.take("}")
            return self.ctx.concat(parts, self.line) if len(parts) > 1 else parts[0]
        if val == "$":
            self.take()
            return self.ctx.reg_read(self.atom(), self.line)
        if kind == "num":
            self.take()
            if re.fullmatch(r"0[01]+", val):              # 题面里的 00 / 0010：按位串写的常数，位宽就是位数
                return E(str(int(val, 2)), len(val), const=int(val, 2))
            v = int(val.replace("_", ""), 0)
            w = len(val) - 2 if val.lower().startswith("0b") else (4 * (len(val) - 2) if val.lower().startswith("0x") else None)
            return E(str(v) if v < 1024 else hex(v), w, const=v)
        if kind == "id":
            self.take()
            return self.ctx.ident(val, self)
        raise RtlError(f"这里不该出现 {val!r}")


# ---------------------------------------------------------------- 翻译上下文

class Ctx:
    def __init__(self, stage, answers, hints):
        self.stage = stage
        self.answers = answers or {}
        self.hints = hints
        self.questions = []                         # dict(id, line, text, options, default, value)
        self.notes = []                             # (line, text)
        self.params = set()
        self.vars = {}                              # 名字 -> 位宽
        self.helpers = set()
        self.uses_hilo = False
        self.writes_hilo = False
        self.pc_next = False                        # I+1: 前缀时 PC 指延迟槽
        self.qcount = {}
        self.shadow = {}                            # 分段写的寄存器：下标代码 -> 影子变量名
        self.user_funcs = {}                        # 题面 def: 里定义的函数名 -> 已知函数

    # 问题：同一行同一类问题按序号区分
    def ask(self, line, kind, text, options, default):
        n = self.qcount.get((line, kind), 0)
        self.qcount[(line, kind)] = n + 1
        qid = f"{kind}@{line}#{n}"
        value = self.answers.get(qid, default)
        if value not in [o[0] for o in options]:
            value = default
        self.questions.append(dict(id=qid, line=line, text=text, options=[dict(value=v, label=l) for v, l in options],
                                   default=default, value=value))
        return value

    def note(self, line, text):
        if (line, text) not in self.notes:
            self.notes.append((line, text))

    def wrap(self, e, a=None, b=None):
        """+ - << 的结果按操作数位宽截断（32 位寄存器相加仍是 32 位；要 33 位得像手册那样先拼一位）。
        只在两边位宽都已知、且至少有一边是 32 位或更宽时截断：小位段加常数（2 + x_{1..0}）不截。"""
        if a is None:
            return E(_zx(e.code, e.width), e.width) if isinstance(e.width, int) and e.width else e
        # 常数不参与判断：0 - d、GPR[rs] + 1 的位宽取变量那一边
        ws = [x.width for x in (a, b) if x.const is None]
        if not ws or any(not isinstance(w, int) for w in ws):
            return E(e.code, None)
        w = max(ws)
        if w >= 32:
            return E(_zx(e.code, w), w)
        # 小位段相加（popcount(x) + 1、2 + x_{1..0}）：不截；加法的结果多一位一定装得下，减法可能为负，位宽不确定
        if " + " in e.code and " - " not in e.code:
            consts = [x.const for x in (a, b) if x.const is not None]
            return E(e.code, max([w] + [max(c, 1).bit_length() for c in consts if c >= 0]) + 1)
        return E(e.code, None)

    def ident(self, name, p):
        low = name.lower()
        key = re.sub(r"[_\s]", "", low)
        if low in self.vars and p.peek()[1] == "[":         # 变量都是标量：tmp[31] 是取第 31 位，tmp[7:0] 是取位段
            return E(self.pyname(low), self.vars[low])
        if low in self.vars and p.peek()[1] != "(":
            return E(self.pyname(low), self.vars[low])
        # 数组：GPR[...] / memory[...]
        if low in ARRAYS and p.peek()[1] == "[":
            p.take("[")
            idx = p.expr()
            p.take("]")
            if ARRAYS[low] == "gpr":
                return self.reg_read(idx, p.line)
            return self.mem_read(idx, p)
        # 函数调用
        if key in self.user_funcs and p.peek()[1] == "(":
            return self.call(self.user_funcs[key], p)
        if key in FUNCS:
            return self.call(FUNCS[key], p)
        if low in ("pc",):
            return E("u32(cpu.pc + 4)" if self.pc_next else "cpu.pc", 32)
        if low in ("hi", "lo"):
            self.uses_hilo = True
            return E(low, 32)
        if low in ("true", "false"):
            return E("True" if low == "true" else "False", 1, kind="bool")
        fkey = low if low in FIELDS else key
        if fkey in FIELDS and low not in self.vars:
            pname, w = FIELDS[fkey]
            self.params.add(pname)
            return E(pname, w, kind="field")
        # 普通变量；名字后面直接跟数字（temp31 / vAddr1..0）当作取位
        m = re.fullmatch(r"([A-Za-z]+?)(\d+)", name)
        if low not in self.vars and m and (m.group(1).lower() in self.vars or m.group(1).lower() in FIELDS):
            base = self.ident(m.group(1), p)
            hi = E(m.group(2), None, const=int(m.group(2)))
            lo = None
            if p.peek()[1] == "..":
                p.take()
                lo = p.additive()
            return self.bits(base, hi, lo)
        if p.peek()[1] == "[":
            raise RtlError(f"暂不支持数组（{name}[…]）：可以拆成几个变量，或者切到“代码”模式手写")
        raise RtlError(f"不认识 {name}（变量要先赋值再用；字段请写 rs / rt / rd / base / offset / immediate / sa）")

    def pyname(self, name):
        n = name if not keyword.iskeyword(name) and name not in RESERVED and name not in BUILTIN_NAMES else f"v_{name}"
        return n

    def reg_read(self, idx, line):
        if idx.code in self.shadow:                 # 本条指令里分段写过的寄存器，读到的是写过之后的值
            return E(self.shadow[idx.code], 32)
        return E(f"R[{idx.code}]", 32)

    def mem_read(self, addr, p):
        aligned = self.is_aligned(addr)
        code = addr.code
        if not aligned:
            choice = self.ask(p.line, "align",
                              f"memory[{_short(addr.code)}] 的地址可能不是 4 的倍数，这时：",
                              [("trust", "题目保证对齐（不对齐就算输入不合法）"), ("floor", "读这个地址所在的那个字（低两位当 0）")],
                              "trust")
            if choice == "floor":
                code = f"({addr.code}) & 0xfffffffc"
        return E(f"cpu.load(u32({code}), 4)", 32, kind="mem")

    def is_aligned(self, e):
        c = e.code.replace(" ", "")
        return ("0xfffffffc" in c or re.search(r"<<\(2\)\)\)$", c) is not None or "<<2" in c
                or bool(re.search(r"bits\(.*,31,2\)", c) and "cat(" in c))

    def bits(self, e, hi, lo):
        if lo is None:
            return E(f"bits({e.code}, {hi.code})", 1)
        if hi.const is not None and lo.const is not None:
            return E(f"bits({e.code}, {hi.code}, {lo.code})", hi.const - lo.const + 1)
        w = _const_width(hi.code, lo.code)
        return E(f"bits({e.code}, {hi.code}, {lo.code})", w if w is not None else f"(({hi.code}) - ({lo.code}) + 1)")

    def replicate(self, e, n, line):
        w = e.width if isinstance(e.width, int) else None
        if e.const in (0, 1) and w is None:
            w = 1
        if w is None:
            raise RtlError("重复（x^n）的 x 要是 0、1 或某一位，比如 GPR[rs]_31^16")
        width = n.const * w if n.const is not None else f"(({n.code}) * {w})"
        if e.const == 0:
            return E("0", width, const=0)
        self.helpers.add("rep")
        return E(f"rep({e.code}, {w}, {n.code})", width)

    def concat(self, parts, line):
        args = []
        parts = [E(p.code, 1, const=p.const) if p.width is None and p.const in (0, 1) else p for p in parts]
        if parts[0].const == 0 and parts[0].width == 1:
            self.note(line, "“0 || x”按手册惯例理解为在前面补一位 0（当无符号数用）")
        for part in parts:
            if part.width is None:
                raise RtlError(f"拼接（||）的每一段都要知道位宽，{_short(part.code)} 看不出是几位；可以写成取位形式，比如 x_{{15..0}}")
            args += [part.code, str(part.width)]
        if all(isinstance(p.width, int) for p in parts):
            total = sum(p.width for p in parts)
        else:
            total = "(" + " + ".join(str(p.width) for p in parts) + ")"
        uns = parts[0].const == 0
        # 不用 cat()：它会把结果截成 32 位，而 33 位、64 位的拼接很常见（溢出判断、HI || LO）
        terms = []
        for i, part in enumerate(parts):
            later = [str(q.width) for q in parts[i + 1:]]
            shift = " + ".join(later) if later else "0"
            if part.const == 0:
                continue
            t = part.code if _fits(part) else _zx(part.code, part.width)
            terms.append(t if shift == "0" else f"({t} << ({shift}))")
        return E("(" + " | ".join(terms or ["0"]) + ")", total, uns=uns)

    def call(self, fn, p):
        args = []
        if p.peek()[1] == "(":
            p.take("(")
            if p.peek()[1] != ")":
                args.append(p.expr())
                while p.peek()[1] == ",":
                    p.take()
                    args.append(p.expr())
            p.take(")")
        else:
            args.append(p.unary())
        if fn in ("sext", "zext") and isinstance(args[0].width, str):      # 位宽是表达式（0^{2+k} 这种拼接）
            return E(f"{fn}({args[0].code}, {args[0].width})", 32, uns=fn == "zext")
        if fn in ("sext", "zext"):
            x = args[0]
            w = x.width
            if len(args) > 1:            # sign_extend(x, 32)：第二个参数是目标位宽，原位宽仍按 x
                pass
            if not isinstance(w, int):
                if x.kind == "field" or "imm" in x.code:
                    w = 16
                elif fn == "zext":
                    return E(f"u32({x.code})", 32, uns=True)
                else:
                    raise RtlError(f"{'符号' if fn == 'sext' else '零'}扩展的 {_short(x.code)} 看不出原来是几位，写成取位形式会更清楚，比如 x_{{15..0}}")
            if fn == "sext":
                return E(f"sext({x.code}, {w})", 32)
            return E(_zx(x.code, w), 32, uns=True)
        if fn == "signed":
            return E(f"signed({args[0].code}, {args[0].width if isinstance(args[0].width, int) else 32})", args[0].width, sig=True)
        if fn == "unsigned":
            return E(args[0].code, args[0].width, uns=True)
        if fn == "abs":
            return E(f"abs({args[0].code})", args[0].width)
        if fn in ("min", "max"):
            return E(f"{fn}({', '.join(a.code for a in args)})", _wmax(*[a.width for a in args]))
        if fn == "ones":
            return E(f"ones({args[0].code})", 6)
        if fn == "clz":
            return E(f"clz({args[0].code})", 6)
        if fn == "clo":
            return E(f"clz(u32(~{args[0].code}))", 6)
        if fn == "ctz":
            return E(f"ctz({args[0].code})", 6)
        if fn == "rev":
            self.helpers.add("rev")
            return E(f"rev32({args[0].code})", 32)
        if fn == "oext":
            x = args[0]
            w = x.width if isinstance(x.width, int) else 16
            self.helpers.add("oext")
            return E(f"oext({x.code}, {w})", 32)
        if fn == "sm2tc":
            self.helpers.add("sm2tc")
            return E(f"sm2tc({args[0].code})", 32)
        if fn == "bitnot":
            w = args[0].width if isinstance(args[0].width, int) else None
            if isinstance(args[0].width, str):
                return E(f"(~{args[0].code} & ((1 << {args[0].width}) - 1))", args[0].width)
            w = w or 32
            return E(f"(~{args[0].code} & 0x{(1 << w) - 1:x})", w)
        if fn == "nullify":
            return E("__NULLIFY__", kind="stmt")
        if fn == "exception":
            return E("__EXCEPTION__", kind="stmt")
        raise RtlError(f"不支持的函数 {fn}")

    def compare(self, a, op, b, line):
        if op in ("==", "!="):
            return E(f"({a.code} {op} {b.code})", 1, kind="bool")
        # 大小比较：两边都明确无符号 / 有符号，或一边是常数且另一边位宽很小（计数之类）就不问
        def small(x):
            return (isinstance(x.width, int) and x.width <= 6 and not x.sig) or x.kind == "field"
        if a.sig or b.sig:
            mode = "signed"
        elif (a.const == 0 and b.const is None) or (b.const == 0 and a.const is None):
            mode = "signed" if not (a.uns or b.uns) else "unsigned"     # 和 0 比大小，只有按有符号才有意义
        elif (a.uns or a.const is not None or small(a)) and (b.uns or b.const is not None or small(b)) \
                and not (a.const is not None and a.const < 0) and not (b.const is not None and b.const < 0):
            mode = "unsigned"
        else:
            default = "unsigned" if self.hints.get("unsigned") and not self.hints.get("signed") else "signed"
            mode = self.ask(line, "cmp", f"{_short(a.code)} {op} {_short(b.code)} 这个比较按：",
                            [("signed", "有符号（补码）"), ("unsigned", "无符号")], default)
        if mode == "signed":
            def sg(x):
                if x.const is not None or x.sig:
                    return x.code
                return f"signed({x.code}, {x.width if isinstance(x.width, int) else 32})"
            return E(f"({sg(a)} {op} {sg(b)})", 1, kind="bool")
        def ug(x):
            if x.const is not None or isinstance(x.width, int):
                return x.code
            return f"u32({x.code})"
        return E(f"({ug(a)} {op} {ug(b)})", 1, kind="bool")

    def multiply(self, a, b, line):
        w = a.width + b.width if isinstance(a.width, int) and isinstance(b.width, int) else None
        regs = [x for x in (a, b) if "R[" in x.code and not x.uns and not x.sig]
        if not regs:                                   # 和常数相乘、或已经写明有 / 无符号：不问
            return E(f"({a.code} * {b.code})", w)
        default = "unsigned" if self.hints.get("unsigned") and not self.hints.get("signed") else "signed"
        mode = self.ask(line, "mul", f"{_short(a.code)} × {_short(b.code)} 这个乘法按：",
                        [("signed", "有符号（补码）"), ("unsigned", "无符号")], default)
        if mode == "signed":
            sg = lambda x: x.code if (x.const is not None or x.sig) else f"signed({x.code}, {x.width if isinstance(x.width, int) else 32})"
            return E(f"({sg(a)} * {sg(b)})", w, sig=True)
        return E(f"({a.code} * {b.code})", w)

    def divide(self, a, op, b, line):
        if (a.uns or (a.const is not None and a.const >= 0)) and (b.uns or (b.const is not None and b.const > 0)):
            wa = a.width if isinstance(a.width, int) else 32
            return E(f"({a.code} {'//' if op == '/' else '%'} {b.code})", wa)
        mode = self.ask(line, "div", f"{_short(a.code)} {'除以' if op == '/' else '对'} {_short(b.code)} {'' if op == '/' else '取余'}按：",
                        [("signed", "有符号（商向 0 取整，余数和被除数同号）"), ("unsigned", "无符号")],
                        "unsigned" if self.hints.get("unsigned") and not self.hints.get("signed") else "signed")
        if mode == "unsigned":
            wa = a.width if isinstance(a.width, int) else 32
            wb = b.width if isinstance(b.width, int) else 32
            return E(f"({_zx(a.code, wa)} {'//' if op == '/' else '%'} {_zx(b.code, wb)})", wa)
        self.helpers.add("tdiv")
        wa = a.width if isinstance(a.width, int) else 32
        wb = b.width if isinstance(b.width, int) else 32
        fn = "tdiv" if op == "/" else "tmod"
        return E(f"{fn}(signed({a.code}, {wa}), signed({b.code}, {wb}))", wa)


def _const_width(hi, lo):
    """取位的上下界都带变量时（8*byte+7 .. 8*byte），把变量分别取 0、1、5 算宽度；都一样就当常数。"""
    from .isa_sim import HELPERS
    out = set()
    for v in (0, 1, 5):
        class Fill(dict):
            def __missing__(self, key):
                return v
        try:
            out.add(eval(f"({hi}) - ({lo}) + 1", dict(HELPERS), Fill()))
        except Exception:
            return None
    return out.pop() if len(out) == 1 else None


def _fits(e):
    """值一定落在声明的位宽里（寄存器读出值、取位、字段、读内存、按位与之类）：拼接时不用再截。"""
    if not isinstance(e.width, int) or e.sig:
        return False
    c = e.code
    if e.kind in ("field", "mem"):
        return True
    if c.startswith("R[") and e.width >= 32:
        return True
    if c.startswith("bits(") and c.endswith(")") and c.count("bits(") == 1:
        return True
    if c in ("hi", "lo"):
        return e.width >= 32
    if e.const is not None:
        return 0 <= e.const < (1 << e.width)
    return False


def _short(code, n=40):
    """问题里给人看的写法：尽量还原成 RTL 的样子。"""
    c = re.sub(r"zext\((.*), \d+\)$", r"\1", code)
    c = re.sub(r"\bR\[", "GPR[", c)
    c = re.sub(r"\bv_(\w+)", r"\1", c)
    c = c.replace("cpu.pc", "PC").replace("imm", "offset/immediate" if False else "imm")
    return c if len(c) <= n else c[:n - 1] + "…"


HELPER_SRC = {
    "rep": "def rep(x, w, n):\n    v = 0\n    for _ in range(n):\n        v = (v << w) | (x & ((1 << w) - 1))\n    return v\n",
    "tdiv": ("def tdiv(a, b):\n    if b == 0:\n        raise ValueError(\"除数为 0\")\n    q = abs(a) // abs(b)\n"
             "    return -q if (a < 0) != (b < 0) else q\n\n\n"
             "def tmod(a, b):\n    return a - tdiv(a, b) * b\n"),
    "oext": "def oext(x, w):\n    return (x & ((1 << w) - 1)) | (0xffffffff ^ ((1 << w) - 1))\n",
    "sm2tc": "def sm2tc(x):\n    if (x >> 31) & 1:\n        return (-(x & 0x7fffffff)) & 0xffffffff\n    return x\n",
    "rev": "def rev32(x):\n    r = 0\n    for i in range(32):\n        r = r | (((x >> i) & 1) << (31 - i))\n    return r\n",
}


# ---------------------------------------------------------------- 语句

BITSUM = re.compile(r"(\S+?)_\{(\d+)\}\s*\+\s*\1_\{(\d+)\}\s*\+\s*\.\.\s*\+\s*\1_\{(\d+)\}")


def _lines(rtl):
    out = []
    for no, raw in enumerate((rtl or "").split("\n"), 1):
        s = normalize_line(raw)
        if not s.strip():
            continue
        s = BITSUM.sub(lambda m: f"popcount({m.group(1)}_{{{m.group(2)}..{m.group(4)}}})", s)
        # 一条语句被拆成两行：这一行以运算符开头，或上一行以运算符 / 左括号结尾
        if out and (re.match(r"^\s*(\|\||[+\-*&|^]|and\b|or\b)", s) and not re.match(r"^\s*\|\s*$", s)
                    or re.search(r"(\|\||[+\-*&(^,]|<-)\s*$", out[-1][2])):
            pno, pind, ptext, praw = out[-1]
            out[-1] = (pno, pind, ptext + " " + s.strip(), praw + " " + raw.strip())
            continue
        indent = len(re.match(r"[ \t]*", s).group().replace("\t", "    "))
        text = re.sub(r"\s*;\s*$", "", s.strip())            # C 风格：行尾分号
        if text == "{":
            continue
        if re.match(r"^\}\s*(else|elif|elsif)\b", text, flags=re.I):      # } else {
            text = text[1:].strip()
        if re.match(r"^(if|else|elif|elsif|for|while)\b", text, flags=re.I) and text.endswith("{"):
            text = text[:-1].rstrip()                                  # if (…) {
        out.append((no, indent, text, raw.strip()))
    return out


def translate(rtl, stage="P5", name="newinstr", syntax=None, pattern=None, description="", answers=None):
    """返回 dict(decl, lines, questions, notes, ok)。
    lines：[dict(no, rtl, code, status: ok|ask|error|skip, msg)]。"""
    hints = dict(signed=bool(re.search(r"有符号|补码|signed", description or "")),
                 unsigned=bool(re.search(r"无符号|unsigned", description or "")))
    ctx = Ctx(stage, answers, hints)
    rows = []
    body = []                     # (缩进层数, 代码)
    stack = []                    # (kind, rtl 缩进, 是否显式 end)
    explicit_end = bool(re.search(r"(?im)^\s*end\s*(if|for|while)\b|^\s*endif|^\s*endfor|^\s*endwhile|^\s*fi\b|^\s*\}\s*;?\s*$", rtl or ""))
    items = _lines(rtl)
    for it in items:                               # def: 里的一句话函数定义
        m = re.match(r"^\s*([A-Za-z_]\w*)\s*\(\s*\w+(?:\s*,\s*\w+)*\s*\)\s*[:：]\s*(.+)$", it[3])
        if m:
            for pat, fn in FUNC_HINTS:
                if re.search(pat, m.group(2), flags=re.I):
                    ctx.user_funcs[re.sub(r"[_\s]", "", m.group(1).lower())] = fn
                    break
    code_items = [it for it in items if not _is_prose(it[2])]
    # 分段写同一个寄存器（GPR[rd]_{…} ← …）时，按顺序语义要在前一次写的基础上继续写：建影子变量
    for it in code_items:
        m = re.match(r"^\s*(?:gpr|r|reg|grf)\s*\[\s*(\w+)\s*\]\s*(?:_|\[)", normalize_line(it[2]), flags=re.I)
        if m and "<-" in normalize_line(it[2]):
            key = m.group(1).lower()
            pname = FIELDS.get(key, (key,))[0] if not key.isdigit() else key
            if pname in ("rs", "rt", "rd", "base") or key.isdigit():
                ctx.shadow[pname] = f"g_{pname}"
                if not key.isdigit():
                    ctx.params.add(pname)
    flat = not explicit_end and len({it[1] for it in code_items}) <= 1 and \
        any(re.match(r"(?i)^(if|for|while)\b", it[2]) for it in code_items)
    if flat:
        explicit_end = True                      # 没有缩进也没有 endif：块一直到 else / 结尾

    def level():
        return len(stack)

    def close_by_indent(indent, keep_else=False):
        while stack and not explicit_end and indent <= stack[-1][1]:
            if keep_else and indent == stack[-1][1] and stack[-1][0] == "if":
                return
            stack.pop()

    for no, indent, s, raw in items:
        s0 = s
        row = dict(no=no, rtl=raw, code=[], status="ok", msg="")
        rows.append(row)
        if _is_prose(s):
            row["status"] = "skip"
            row["msg"] = "看起来是说明文字，已跳过"
            continue
        nq = len(ctx.questions)
        try:
            low = s.lower()
            m = re.match(r"^i\s*(\+\s*1)?\s*:\s*(.*)$", low)
            if m:                                      # I: / I+1: 对后面整段都有效，直到下一个前缀
                ctx.pc_next = bool(m.group(1))
                s = s[s.index(":") + 1:].strip()
                low = s.lower()
                if not s:
                    row["status"] = "skip"
                    continue
            if re.fullmatch(r"(end\s*(if|for|while)|endif|endfor|endwhile|fi|done|end|\})", low):
                if not stack:
                    raise RtlError("多出来一个结束标记")
                stack.pop()
                row["status"] = "skip"
                row["msg"] = "块结束"
                continue
            m = re.match(r"^(else\s*if|elsif|elif)\s+(.*?)(\s+then)?\s*:?\s*$", s, flags=re.I)
            if m:
                close_by_indent(indent, keep_else=True)
                if not stack or stack[-1][0] != "if":
                    raise RtlError("elif 前面没有对应的 if")
                cond = _cond(ctx, m.group(2), no)
                body.append((level() - 1, f"elif {cond}:"))
                row["code"].append(f"elif {cond}:")
                body.append((level(), "pass"))
                continue
            m = re.match(r"^else\b\s*:?\s*(.*)$", s, flags=re.I)
            if m:
                close_by_indent(indent, keep_else=True)
                if not stack or stack[-1][0] != "if":
                    raise RtlError("else 前面没有对应的 if")
                body.append((level() - 1, "else:"))
                row["code"].append("else:")
                body.append((level(), "pass"))
                rest = m.group(1).strip()
                if rest:                                   # else 后面直接跟语句
                    for c in _stmt(ctx, rest, no):
                        body.append((level(), c))
                        row["code"].append("    " + c)
                    if not explicit_end or stack[-1][2] == "oneline":
                        stack.pop()
                continue
            close_by_indent(indent)
            m = re.match(r"^if\s+(.*?)\s+then\b\s*(.*)$", s, flags=re.I) or re.match(r"^if\s*\((.*)\)\s*:?\s*$", s, flags=re.I) \
                or re.match(r"^if\s+(.*?)\s*:?\s*$", s, flags=re.I)
            if m:
                cond = _cond(ctx, m.group(1), no)
                rest = m.group(2).strip() if m.lastindex and m.lastindex >= 2 else ""
                body.append((level(), f"if {cond}:"))
                row["code"].append(f"if {cond}:")
                body.append((level() + 1, "pass"))
                rest = re.sub(r"\s*\b(end\s*if|endif|fi)\s*$", "", rest, flags=re.I)
                if rest:                                   # if c then 语句 [else 语句]
                    parts = re.split(r"\s+else\s+", rest, maxsplit=1, flags=re.I)
                    for c in _stmt(ctx, parts[0], no):
                        body.append((level() + 1, c))
                        row["code"].append("    " + c)
                    if len(parts) > 1:
                        body.append((level(), "else:"))
                        row["code"].append("else:")
                        for c in _stmt(ctx, parts[1], no):
                            body.append((level() + 1, c))
                            row["code"].append("    " + c)
                    else:                                  # 下一行是 else：这个 if 先别关
                        k = items.index((no, indent, s0, raw))
                        nxt = next((x for x in items[k + 1:] if not _is_prose(x[2])), None)
                        if nxt and nxt[1] == indent and re.match(r"(?i)^else\b", nxt[2]):
                            stack.append(("if", indent, "oneline"))
                    continue
                stack.append(("if", indent, explicit_end))
                continue
            m = re.match(r"^for\s+(?:each\s+)?([A-Za-z]\w*)\s*(?:in|<-|=|from)\s*(.+?)\s*(?:\.\.|to|downto|~)\s*(.+?)(?:\s+step\s+(-?\s*\d+))?\s*(?:do)?\s*:?\s*$", s, flags=re.I)
            if m:
                var = m.group(1).lower()
                step = int(m.group(4).replace(" ", "")) if m.group(4) else None
                down = bool(re.search(r"\bdownto\b", s, flags=re.I)) or (step is not None and step < 0)
                lo_e = _expr(ctx, m.group(2), no)
                hi_e = _expr(ctx, m.group(3), no)
                ctx.vars[var] = None
                pv = ctx.pyname(var)
                code = f"for {pv} in range({lo_e.code}, ({hi_e.code}) - 1, -1):" if down else f"for {pv} in range({lo_e.code}, ({hi_e.code}) + 1):"
                body.append((level(), code))
                row["code"].append(code)
                body.append((level() + 1, "pass"))
                stack.append(("for", indent, explicit_end))
                continue
            m = re.match(r"^while\s+(.*?)\s*(?:do)?\s*:?\s*$", s, flags=re.I)
            if m:
                cond = _cond(ctx, m.group(1), no)
                body.append((level(), f"while {cond}:"))
                row["code"].append(f"while {cond}:")
                body.append((level() + 1, "pass"))
                stack.append(("while", indent, explicit_end))
                continue
            if low in ("break", "continue"):
                body.append((level(), low))
                row["code"].append(low)
                continue
            for c in _stmt(ctx, s, no):
                body.append((level(), c))
                row["code"].append(c)
        except RtlError as error:
            row["status"] = "error"
            row["msg"] = str(error)
        except RecursionError:
            row["status"] = "error"
            row["msg"] = "这一行太复杂了"
        if row["status"] == "ok" and len(ctx.questions) > nq:
            row["status"] = "ask"
    if flat:
        first = next((r for r in rows if r["status"] != "skip"), None)
        if first and not first["msg"]:
            first["msg"] = "题面没有缩进也没有 endif：if / else 的范围按“一直到下一个 else 或结尾”理解，请核对"
    while stack:                                   # 结尾自动收尾
        stack.pop()
    for line, text in ctx.notes:
        for r in rows:
            if r["no"] == line and not r["msg"]:
                r["msg"] = text
    ok = all(r["status"] != "error" for r in rows) and any(r["code"] for r in rows)
    decl = _assemble(ctx, body, name, syntax, pattern) if ok else ""
    return dict(decl=decl, lines=rows, questions=ctx.questions, ok=ok,
                errors=[f"第 {r['no']} 行：{r['msg']}" for r in rows if r["status"] == "error"])


def _bracket_slice(p):
    """var[…] 里有 : 或 .. 时是取位（addr[31:2]），否则当数组。"""
    depth = 0
    for k in range(p.i, len(p.toks)):
        v = p.toks[k][1]
        if v == "[":
            depth += 1
        elif v == "]":
            depth -= 1
            if depth == 0:
                return False
        elif depth == 1 and v in (":", ".."):
            return True
    return False


def _is_prose(s):
    if re.match(r"(?i)^def\s*:?\s*$", s):
        return True
    if re.match(r"^\s*[A-Za-z_]\w*\s*\(\s*\w+(?:\s*,\s*\w+)*\s*\)\s*[:：]", s) and "<-" not in s:
        return True
    if re.search(r"[\u4e00-\u9fff]", s) and "<-" not in s and not re.match(r"(?i)^(if|else|elif|for|while|end)", s):
        return True
    return False


def _expr(ctx, text, line):
    p = Parser(ctx, tokenize(text), line)
    e = p.expr()
    if not p.done():
        raise RtlError(f"看不懂 {' '.join(t[1] for t in p.toks[p.i:])!r} 这部分")
    return e


def _cond(ctx, text, line):
    e = _expr(ctx, text, line)
    return e.code


def _stmt(ctx, s, line):
    """一条语句 → [Python 代码行]。"""
    toks = tokenize(s)
    # 单独的函数调用
    if len(toks) >= 1 and toks[0][0] == "id" and re.sub(r"[_\s]", "", toks[0][1].lower()) in FUNCS and "<-" not in [t[1] for t in toks]:
        e = _expr(ctx, s, line)
        if e.code == "__NULLIFY__":
            return ["cpu.annul()"]
        if e.code == "__EXCEPTION__":
            return [f'raise ValueError("触发异常（{_short(s, 30)}），题目保证测试里不会出现")']
        raise RtlError("这一行只有一个表达式，没有赋值")
    if "<-" not in [t[1] for t in toks]:
        # 也接受 = 作赋值（左边是变量、寄存器、内存、PC、HI、LO）
        m = re.match(r"^\s*([^=<>!]+?)\s*=\s*([^=].*)$", s)
        if m and not re.search(r"[<>!]$", m.group(1)):
            return _assign(ctx, m.group(1), m.group(2), line)
        raise RtlError("看不出这一行在做什么（赋值请用 ←、<- 或 :=）")
    i = [t[1] for t in toks].index("<-")
    left = s[:_tok_pos(s, toks, i)].strip()
    right = s[_tok_pos(s, toks, i) + 2:].strip()
    return _assign(ctx, left, right, line)


def _tok_pos(s, toks, idx):
    pos = 0
    for k, (kind, val) in enumerate(toks):
        pos = s.index(val, pos)
        if k == idx:
            return pos
        pos += len(val)
    return pos


def _assign(ctx, left, right, line):
    val = _expr(ctx, right, line)
    if val.code in ("__NULLIFY__", "__EXCEPTION__"):
        raise RtlError("函数调用不能赋值")
    l = left.strip()
    low = l.lower().replace(" ", "")
    # PC
    if low == "pc":
        r = right.replace(" ", "").lower()
        if r in ("pc+4",):
            return ["pass  # PC ← PC + 4：顺序执行"]
        return [f"cpu.jump(u32({val.code}))"]
    if low in ("hi", "lo"):
        ctx.writes_hilo = ctx.uses_hilo = True
        return [f"{low} = u32({val.code})"]
    if low in ("hi||lo", "(hi,lo)", "{hi,lo}"):
        ctx.writes_hilo = ctx.uses_hilo = True
        return [f"_t = {val.code}", "hi = u32(_t >> 32)", "lo = u32(_t)"]
    m = re.match(r"^(\w+)\s*\[(.+)\]\s*(?:_\s*\{(.+?)\}|\[(.+?)\]|_(\S+))?$", l)
    if m and m.group(1).lower() in ARRAYS:
        arr = ARRAYS[m.group(1).lower()]
        idx = _expr(ctx, m.group(2), line)
        sl = m.group(3) or m.group(4) or m.group(5)
        if arr == "gpr":
            sh = ctx.shadow.get(idx.code)
            if sl:
                hi, lo = _range(ctx, sl, line)
                if sh:
                    return [f"_m = ((1 << (({hi}) - ({lo}) + 1)) - 1) << ({lo})",
                            f"{sh} = ({sh} & ~_m) | ((({val.code}) << ({lo})) & _m)", f"w{sh} = True"]
                return [f"_old = R[{idx.code}]", f"_m = ((1 << (({hi}) - ({lo}) + 1)) - 1) << ({lo})",
                        f"cpu.set_reg({idx.code}, (_old & ~_m) | (({val.code}) << ({lo}) & _m))"]
            if sh:
                return [f"{sh} = u32({val.code})", f"w{sh} = True"]
            return [f"cpu.set_reg({idx.code}, {val.code})"]
        # 内存
        aligned = ctx.is_aligned(idx)
        addr = idx.code
        if not sl:
            if not aligned:
                choice = ctx.ask(line, "salign", f"写 memory[{_short(idx.code)}] 时地址可能不是 4 的倍数，这时：",
                                 [("trust", "题目保证对齐（不对齐就算输入不合法）"), ("floor", "写到这个地址所在的那个字（低两位当 0）")], "trust")
                if choice == "floor":
                    addr = f"({idx.code}) & 0xfffffffc"
            return [f"cpu.store(u32({addr}), 4, {val.code})"]
        hi, lo = _range(ctx, sl, line)
        try:
            from .isa_sim import HELPERS

            class Zero(dict):
                def __missing__(self, key):
                    return 0
            width = eval(f"({hi}) - ({lo}) + 1", dict(HELPERS), Zero())
        except Exception:
            width = None
        if width not in (8, 16):
            raise RtlError("写内存的一部分只支持一个字节（8 位）或半字（16 位）")
        return [f"cpu.store(u32(({idx.code}) + ({lo}) // 8), {width // 8}, {val.code})"]
    # 变量的一部分：temp_{15..0} ← …
    m = re.match(r"^([A-Za-z]\w*?)\s*(?:_\s*\{(.+?)\}|_(\d+(?:\.\.\d+)?)|\[(.+?)\])$", l)
    if m and m.group(1).lower() not in ARRAYS:
        var = m.group(1).lower()
        sl = m.group(2) or m.group(3) or m.group(4)
        if m.group(4) and ".." not in sl and ":" not in sl and var not in ctx.vars:
            raise RtlError(f"暂不支持数组（{m.group(1)}[…]）：可以拆成几个变量，或者切到“代码”模式手写")
        hi, lo = _range(ctx, sl, line)
        pv = ctx.pyname(var)
        out = []
        if var not in ctx.vars:
            out.append(f"{pv} = 0")
            ctx.vars[var] = None
        out += [f"_m = ((1 << (({hi}) - ({lo}) + 1)) - 1) << ({lo})", f"{pv} = ({pv} & ~_m) | ((({val.code}) << ({lo})) & _m)"]
        try:
            top = int(hi) + 1
            if isinstance(ctx.vars[var], int):
                top = max(top, ctx.vars[var])
            ctx.vars[var] = top
        except ValueError:
            pass
        return out
    # 变量
    if not re.fullmatch(r"[A-Za-z]\w*", l):
        raise RtlError(f"不能给 {l} 赋值")
    var = l.lower()
    ctx.vars[var] = val.width if isinstance(val.width, int) else None
    if val.kind == "bool":
        ctx.vars[var] = 1
    return [f"{ctx.pyname(var)} = {val.code}"]


def _range(ctx, text, line):
    parts = re.split(r"\.\.|:", text)
    hi = _expr(ctx, parts[0], line).code
    lo = _expr(ctx, parts[1], line).code if len(parts) > 1 else hi
    return hi, lo


def _assemble(ctx, body, name, syntax, pattern):
    params = ["cpu"]
    order = ["rd", "rs", "rt", "base", "shamt", "imm", "index"]
    # base 字段在编码里和 rs 是同一个位置：语义里用了 base 就要求写法里有 base
    used = [p for p in order if p in ctx.params]
    params += used
    out = []
    for h in sorted(ctx.helpers):
        out.append(HELPER_SRC[h])
        out.append("")
    out.append(f'@instr("{syntax}", "{pattern}")')
    fname = re.sub(r"\W", "_", name) or "newinstr"
    if keyword.iskeyword(fname) or fname in RESERVED:
        fname += "_"
    out.append(f"def {fname}({', '.join(params)}):")
    lines = []
    for k, v in ctx.shadow.items():                # 分段写的寄存器：先在影子变量里改，最后只写一次
        lines += [(0, f"{v} = R[{k}]"), (0, f"w{v} = False")]
    if ctx.uses_hilo:
        lines.append((0, "hi = cpu.hi"))
        lines.append((0, "lo = cpu.lo"))
    lines += body
    if ctx.writes_hilo:
        lines.append((0, "cpu.set_hilo(hi, lo)"))
    for k, v in ctx.shadow.items():
        lines += [(0, f"if w{v}:"), (1, f"cpu.set_reg({k}, {v})")]
    # 去掉多余的 pass（块里已经有别的语句时）
    cleaned = []
    for i, (lv, code) in enumerate(lines):
        if code == "pass":
            nxt = next(((l2, c2) for l2, c2 in lines[i + 1:]), None)
            if nxt and nxt[0] >= lv:
                continue
        cleaned.append((lv, code))
    for lv, code in cleaned:
        out.append("    " * (lv + 1) + code)
    return "\n".join(out) + "\n"
