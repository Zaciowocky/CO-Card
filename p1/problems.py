"""P1 Verilog 题库：端口、Python 参考模型、测试向量生成。

时序题的约定（和课程平台一致的 Moore 写法）：
  每个周期先在时钟低电平时给出输入，然后时钟上升沿到来，上升沿之后立即采样输出。
  也就是说：输出反映的是“读入这个周期的输入之后”的状态。
  异步复位题还会在某些周期的低电平期间打一个复位脉冲（上升沿到来前撤销），用来区分同步/异步复位。

模型接口：
  组合题：comb(inp: dict) -> dict
  时序题：init() -> state；step(state, inp) -> state；out(state) -> dict
"""
import random
import re

DIG = "0123456789"
LOW = "abcdefghijklmnopqrstuvwxyz"
UP = LOW.upper()


def popcount(x):
    return bin(x).count("1")


def u32(x):
    return x & 0xFFFFFFFF


def s32(x):
    x &= 0xFFFFFFFF
    return x - (1 << 32) if x >> 31 else x


def edge32(rng):
    return rng.choice([0, 1, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFF, 0x10000,
                       rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(8), u32(-rng.getrandbits(8))])


# ---------------------------------------------------------------- 组合逻辑

def splitter_comb(i):
    a = i["A"]
    return dict(O1=a >> 24 & 255, O2=a >> 16 & 255, O3=a >> 8 & 255, O4=a & 255)


def splitter_gen(rng):
    vs = [0, 0xFFFFFFFF, 0x12345678, 0x80000001] + [rng.getrandbits(32) for _ in range(60)]
    return [("all", "随机与边界", [dict(A=v) for v in vs])]


def ext_comb(i):
    imm, op = i["imm"], i["EOp"]
    sx = imm | 0xFFFF0000 if imm >> 15 else imm
    return dict(ext=[sx, imm, imm << 16 & 0xFFFFFFFF, u32(sx << 2)][op])


def ext_gen(rng):
    imms = [0, 1, 0x7FFF, 0x8000, 0xFFFF, 0x1234, 0xC000, 0x4000]
    out = []
    for op in range(4):
        vecs = [dict(imm=v, EOp=op) for v in imms + [rng.getrandbits(16) for _ in range(16)]]
        out.append((f"op{op}", ["符号扩展", "零扩展", "加载到高位", "符号扩展后左移 2 位"][op], vecs))
    return out


def alu_comb(i):
    a, b, op = i["A"], i["B"], i["ALUOp"]
    if op == 0:
        c = a + b
    elif op == 1:
        c = a - b
    elif op == 2:
        c = a & b
    elif op == 3:
        c = a | b
    elif op == 4:
        c = a >> b if b < 32 else 0
    elif op == 5:
        c = s32(a) >> min(b, 31)
    elif op == 6:
        c = int(a < b)
    else:
        c = int(s32(a) < s32(b))
    return dict(C=u32(c))


def alu_gen(rng):
    names = ["加法", "减法", "与", "或", "逻辑右移", "算术右移", "无符号比较", "有符号比较"]
    out = []
    for op in range(8):
        vecs = []
        for _ in range(28):
            a = edge32(rng)
            b = rng.randrange(32) if op in (4, 5) else edge32(rng)
            vecs.append(dict(A=a, B=b, ALUOp=op))
        if op >= 6:
            vecs += [dict(A=5, B=5, ALUOp=op), dict(A=0x80000000, B=1, ALUOp=op), dict(A=1, B=0x80000000, ALUOp=op),
                     dict(A=0xFFFFFFFF, B=0, ALUOp=op)]
        out.append((f"op{op}", names[op], vecs))
    return out


def float_comb(i):
    n = i["num"]
    e, m = n >> 23 & 0xFF, n & 0x7FFFFF
    if e == 0:
        t = 1 if m == 0 else 4
    elif e == 0xFF:
        t = 8 if m == 0 else 16
    else:
        t = 2
    return dict(float_type=t)


def float_gen(rng):
    def mk(s, e, m):
        return dict(num=s << 31 | e << 23 | m)
    vecs = [mk(s, e, m) for s in (0, 1) for e in (0, 1, 0x7F, 0xFE, 0xFF) for m in (0, 1, 0x400000, 0x7FFFFF)]
    vecs += [dict(num=rng.getrandbits(32)) for _ in range(40)]
    vecs += [mk(rng.getrandbits(1), rng.choice([0, 0xFF]), rng.getrandbits(23)) for _ in range(20)]
    return [("all", "五类浮点数与随机数", vecs)]


def cmp_comb(i):
    a, b = i["A"], i["B"]
    sa = a - 16 if a >> 3 else a
    sb = b - 16 if b >> 3 else b
    return dict(Out=int(sa < sb))


def cmp_gen(rng):
    return [("all", "全部 256 种输入", [dict(A=a, B=b) for a in range(16) for b in range(16)])]


def parity_comb(i):
    d, f = i["data"], i["funct"]
    p = popcount(d & 0x7FFFFFFF) & 1
    top = p if f == 0 else p ^ 1
    return dict(result=top << 31 | d & 0x7FFFFFFF)


def parity_gen(rng):
    out = []
    for f in (0, 1):
        vs = [0, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 1, 3] + [rng.getrandbits(32) for _ in range(30)]
        out.append((f"f{f}", "偶校验" if f == 0 else "奇校验", [dict(data=v, funct=f) for v in vs]))
    return out


# ---------------------------------------------------------------- 时序：字符串类（状态 = 复位后读到的全部字符）

def text_state():
    return ""


def text_step(s, i):
    return s + chr(i["in"])


def regex_out(pattern, name="out"):
    rx = re.compile(pattern)
    return lambda s: {name: int(bool(rx.fullmatch(s)))}


EXPR = r"[0-9]([+*][0-9])*"
ATOM = r"(?:[0-9]|\([0-9](?:[+*][0-9])*\))"
STRING2 = ATOM + r"(?:[+*]" + ATOM + r")*"


def equation_out(s):
    t = s.replace(" ", "")
    side = r"[0-9A-Za-z](?:[-+*/][0-9A-Za-z])*"
    return {"out": int(bool(re.fullmatch(side + "=" + side, t)))}


INT_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
INT_STMT = re.compile(r"[ \t]*int[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*(?:,[ \t]*([A-Za-z_][A-Za-z0-9_]*)[ \t]*)*")


def int_ok(stmt):
    if not INT_STMT.fullmatch(stmt):
        return False
    body = stmt.strip(" \t")[3:]
    return all(x.strip(" \t") != "int" for x in body.split(","))


def intcheck_out(s):
    if not s.endswith(";"):
        return {"out": 0}
    stmt = s[:-1].split(";")[-1]
    return {"out": int(int_ok(stmt))}


def seq110011_out(s):
    return {"out": int(s.endswith("110011"))}


def bits_step(s, i):
    return s + str(i["in"])


# ---------------------------------------------------------------- 时序：其他

def gray_init():
    return (0, 0)


def gray_step(s, i):
    c, ov = s
    if i["En"]:
        if c == 7:
            return (0, 1)
        return (c + 1, ov)
    return s


def gray_out(s):
    c, ov = s
    return dict(Output=c ^ (c >> 1), Overflow=ov)


def drink_init():
    return (0, 0, 0)          # (已投入几个 5 角, drink, back)


def drink_step(s, i):
    have = s[0]
    coin = i["coin"]
    if coin == 3:
        return (0, 0, have)
    total = have + coin
    if total >= 4:
        return (0, 1, total - 4)
    return (total, 0, 0)


def drink_out(s):
    return dict(drink=s[1], back=s[2])


def vote_init():
    return (0, 0, 0)


def vote_step(s, i):
    return (s[0] | i["np"], s[1] | i["vip"], s[2] | i["vvip"])


def vote_out(s):
    return dict(result=popcount(s[0]) + 4 * popcount(s[1]) + 16 * s[2])


# ---------------------------------------------------------------- 向量生成工具

def chars(text, rst=None):
    """把字符串变成逐周期的输入；rst 为 {下标: 'level'|'pulse'}。"""
    return [dict(**{"in": ord(c)}, **({"_rst": rst[k]} if rst and k in rst else {})) for k, c in enumerate(text)]


def stream(rng, parts, n):
    return "".join(rng.choice(parts) for _ in range(n))


def text_cases(rng, valid, invalid, alphabet, reset="async", total=6):
    """valid/invalid: 生成合法/不合法串的函数。"""
    cases = []
    for k in range(total):
        segs = []
        rst = {}
        text = ""
        for _ in range(rng.randint(2, 5)):
            piece = valid(rng) if rng.random() < 0.6 else (invalid(rng) if rng.random() < 0.6 else stream(rng, alphabet, rng.randint(1, 8)))
            if text:
                rst[len(text)] = "level" if reset == "sync" or rng.random() < 0.5 else "pulse"
            text += piece
            segs.append(piece)
        cases.append((f"r{k + 1}", "随机：" + " | ".join(segs)[:60], chars(text, rst)))
    return cases


def expr_valid(rng, n=None):
    n = n or rng.randint(1, 6)
    return rng.choice(DIG) + "".join(rng.choice("+*") + rng.choice(DIG) for _ in range(n - 1))


def expr_gen(rng):
    fixed = [("legal", "合法表达式逐步读入", chars("1+2*3+4*5*6+7")),
             ("bad_op", "连续两个运算符后不可能恢复", chars("1+*2+3")),
             ("bad_start", "以运算符开头", chars("+1+2")),
             ("two_digit", "两位数不合法", chars("12+3")),
             ("other", "出现其他字符", chars("1+a+2")),
             ("clr", "异步清零后重新开始", chars("1+2++3+4", {4: "pulse"}) )]
    return fixed + text_cases(rng, expr_valid, lambda r: expr_valid(r) + r.choice(["+", "++", "a", "*+"]) + expr_valid(r),
                              DIG + "+*a ")


def s2_atom(rng):
    return rng.choice(DIG) if rng.random() < 0.6 else "(" + expr_valid(rng, rng.randint(1, 4)) + ")"


def s2_valid(rng):
    return s2_atom(rng) + "".join(rng.choice("+*") + s2_atom(rng) for _ in range(rng.randint(0, 4)))


def string2_gen(rng):
    fixed = [("sample", "(1+2)*(3+4)", chars("(1+2)*(3+4)")),
             ("nested", "括号嵌套不合法", chars("((1+2)*(3+4))")),
             ("empty", "空括号", chars("()+1")),
             ("unclosed", "括号没闭合时输出 0", chars("(1+2*3")),
             ("paren_digit", "括号后直接跟数字", chars("(1)2")),
             ("clr", "异步清零", chars("(1+2)+((3", {5: "pulse"}))]
    return fixed + text_cases(rng, s2_valid, lambda r: s2_valid(r) + r.choice(["(", ")", "((", "+)", "2"]) + s2_valid(r),
                              DIG + "+*()")


def eq_side(rng):
    t = lambda: rng.choice(DIG + LOW + UP)
    sp = lambda: " " * rng.choice([0, 0, 0, 1, 2])
    return t() + "".join(sp() + rng.choice("+-*/") + sp() + t() for _ in range(rng.randint(0, 3)))


def eq_valid(rng):
    return eq_side(rng) + " " * rng.randint(0, 2) + "=" + " " * rng.randint(0, 2) + eq_side(rng)


def equation_gen(rng):
    fixed = [("sample", "1+2=a+b", chars("1+2=a+b")),
             ("bad_op", "1++=b", chars("1++=b")),
             ("bad_start", "+a+b=1+2", chars("+a+b=1+2")),
             ("spaces", "带空格", chars("  x * 3 =   y - 2  ")),
             ("two_eq", "两个等号", chars("a=b=c")),
             ("adjacent", "两个字母相邻", chars("ab=1")),
             ("reset", "异步复位后重新开始", chars("1+2=3+a=b=c", {7: "pulse"}))]
    return fixed + text_cases(rng, eq_valid, lambda r: eq_valid(r) + r.choice(["=", "+", "a", "=1"]), DIG + "ab+-*/= ")


def int_valid(rng):
    def ident():
        while True:
            s = rng.choice(LOW + UP + "_") + "".join(rng.choice(LOW + UP + DIG + "_") for _ in range(rng.randint(0, 5)))
            if s != "int":
                return s
    ws = lambda: "".join(rng.choice(" \t") for _ in range(rng.randint(0, 2)))
    ids = [ident() for _ in range(rng.randint(1, 4))]
    return ws() + "int" + " " * rng.randint(1, 2) + (ws() + "," + ws()).join(ids) + ws() + ";"


def int_invalid(rng):
    good = int_valid(rng)
    kind = rng.randrange(6)
    if kind == 0:
        return good.replace("int", "int", 1).replace("int ", "int", 1).replace("int\t", "int", 1) if " " in good else "intx;"
    if kind == 1:
        return "int 9abc;"
    if kind == 2:
        return "int a b;"
    if kind == 3:
        return "int int;"
    if kind == 4:
        return "int a,,b;"
    return "Int a;"


def intcheck_gen(rng):
    fixed = [("basic", "int a; int b,c;", chars("int a;int b,c;")),
             ("spaces", "各种空白", chars(" \tint \t a1 , _b\t,C_2 ;")),
             ("keyword", "标识符不能是 int", chars("int int;int int1;int a,int;")),
             ("digit", "以数字开头", chars("int 1a;int a1;")),
             ("nospace", "int 后没有空白", chars("inta;int\ta;")),
             ("comma", "逗号问题", chars("int a,;int ,a;int a,,b;int a,b;")),
             ("other", "非法字符", chars("int a-b;int a$;int ab;")),
             ("reset", "同步复位", chars("int a;int b;", {3: "level", 4: "level"}))]
    cases = []
    for k in range(6):
        text, rst = "", {}
        for _ in range(rng.randint(3, 7)):
            text += int_valid(rng) if rng.random() < 0.55 else int_invalid(rng)
        if rng.random() < 0.4:
            rst[rng.randrange(len(text))] = "level"
        cases.append((f"r{k + 1}", "随机语句", chars(text, rst)))
    return fixed + cases


def bits(text, rst=None):
    return [dict(**{"in": int(c)}, **({"_rst": rst[k]} if rst and k in rst else {})) for k, c in enumerate(text)]


def check110011_gen(rng):
    fixed = [("sample", "样例 1100110011", bits("1100110011")),
             ("overlap", "重叠出现", bits("110011001100110011")),
             ("near", "差一位", bits("11001011000111001110011")),
             ("reset", "中途异步复位", bits("1100110011", {4: "pulse"})),
             ("reset_hold", "复位持续一个上升沿", bits("110011110011", {5: "level", 6: "level"}))]
    rand = []
    for k in range(5):
        n = 60
        s = "".join(rng.choice(["0", "1", "110011", "11", "0011"]) for _ in range(n))[:n]
        rst = {rng.randrange(n): rng.choice(["pulse", "level"])} if k % 2 else {}
        rand.append((f"r{k + 1}", "随机 01 串", bits(s, rst)))
    return fixed + rand


def gray_gen(rng):
    def vec(ens, rst=()):
        return [dict(En=e, **({"_rst": "level"} if k in rst else {})) for k, e in enumerate(ens)]
    return [("count", "连续计数", vec([1] * 7)),
            ("overflow", "溢出后保持 Overflow", vec([1] * 20)),
            ("enable", "En 为 0 时保持", vec([1, 0, 0, 1, 1, 0, 1, 0, 1, 1, 1, 1, 1, 0, 1])),
            ("reset", "同步复位清零 Overflow", vec([1] * 12 + [1, 1, 1], rst=(10, 11))),
            ("rand", "随机", vec([rng.randint(0, 1) for _ in range(60)], rst=(rng.randrange(10, 50),)))]


def drink_gen(rng):
    def vec(coins, rst=None):
        return [dict(coin=c, **({"_rst": rst[k]} if rst and k in rst else {})) for k, c in enumerate(coins)]
    return [("exact", "1 元 + 1 元", vec([2, 2, 0, 0])),
            ("halves", "四个 5 角", vec([1, 1, 1, 1, 0])),
            ("change", "找零 5 角", vec([1, 2, 2, 0, 0])),
            ("refund", "退币", vec([1, 2, 3, 0, 3, 0, 1, 3, 0])),
            ("refund15", "退 1.5 元", vec([2, 1, 3, 0])),
            ("continue", "出货那个周期继续投币", vec([2, 2, 2, 2, 1, 1, 2, 1, 0])),
            ("reset", "异步复位", vec([2, 1, 1, 2, 2, 0], {2: "pulse"})),
            ("rand", "随机", vec([rng.randrange(4) for _ in range(80)], {rng.randrange(80): "pulse"}))]


def vote_gen(rng):
    def v(np=0, vip=0, vvip=0, r=None):
        d = dict(np=np, vip=vip, vvip=vvip)
        if r:
            d["_rst"] = r
        return d
    seqs = [("np", "普通投票累计", [v(np=1), v(np=1), v(np=2), v(np=0xFFFFFFFF), v()]),
            ("vip", "vip 与 vvip", [v(vip=1), v(vip=0x81), v(vvip=1), v(), v(vvip=1, vip=0xFF)]),
            ("full", "全部投满（80）", [v(0xFFFFFFFF, 0xFF, 1), v()]),
            ("reset", "异步复位清空", [v(0xF, 3, 1), v(), v(1, r="pulse"), v(), v(2, r="level"), v(4)])]
    rand = []
    for _ in range(40):
        rand.append(v(1 << rng.randrange(32) if rng.random() < 0.7 else 0, 1 << rng.randrange(8) if rng.random() < 0.3 else 0,
                      int(rng.random() < 0.05), "pulse" if rng.random() < 0.05 else None))
    return seqs + [("rand", "随机", rand)]


def simple(name, title, group, source, module, inputs, outputs, description, other="", **kw):
    return dict(name=name, title=title, group=group, source=source, module=module, inputs=inputs, outputs=outputs,
                description=description, other=other, **kw)


PROBLEMS = [
    simple("splitter", "Splitter", "practice", "课下 P1 练习", "splitter", [("A", 32)],
           [("O1", 8), ("O2", 8), ("O3", 8), ("O4", 8)],
           "把 32 位输入 A 按字节拆开：O1 = A[31:24]，O2 = A[23:16]，O3 = A[15:8]，O4 = A[7:0]。",
           comb=splitter_comb, gen=splitter_gen),
    simple("ext", "EXT 立即数扩展", "practice", "课下 P1 练习", "ext", [("imm", 16), ("EOp", 2)], [("ext", 32)],
           "EOp = 00：符号扩展；01：零扩展；10：imm 放到高 16 位、低 16 位补 0；11：符号扩展后左移 2 位。",
           comb=ext_comb, gen=ext_gen),
    simple("alu", "ALU", "practice", "课下 P1_L6_ALU（1202-102）", "alu", [("A", 32), ("B", 32), ("ALUOp", 3)], [("C", 32)],
           "ALUOp：000 加，001 减，010 与，011 或，100 逻辑右移（A >> B），101 算术右移（A >>> B），"
           "110 无符号比较（A < B 时 C = 1，否则 0），111 有符号比较。",
           other="原题截图下半部分（功能表细节）没截到。移位测试只用 0 ≤ B ≤ 31；比较的结果按 32 位的 0/1 判。模块名按你的代码用 alu，名字不同也能按端口自动匹配。",
           comb=alu_comb, gen=alu_gen),
    simple("FloatType", "浮点数类型", "practice", "课下 P1_L1_FloatType（1202-405）", "FloatType", [("num", 32)],
           [("float_type", 5)],
           "判断单精度浮点数的类型，用 5 位独热码输出：0 为 00001，规格化数 00010，非规格化数 00100，无穷大 01000，NaN 10000。",
           other="模块内不要包含任何 $display 语句。", comb=float_comb, gen=float_gen),
    simple("comparator", "四位有符号比较器", "practice", "课下 P1_L9_Comparator（1202-202）", "comparator",
           [("A", 4), ("B", 4)], [("Out", 1)],
           "A、B 是 4 位补码有符号数，A < B 时 Out = 1，否则 Out = 0。",
           other="写代码时不能直接用 > 或 <，非阻塞赋值 <= 也要避免。评测会检查源码（注释除外）里有没有单独的 < 或 >（<< 和 >> 不算）。",
           comb=cmp_comb, gen=cmp_gen, forbid=r"(?<![<>])[<>](?![<>])"),
    simple("gray", "格雷码计数器", "practice", "课下 P1 练习", "gray", [("En", 1)], [("Output", 3), ("Overflow", 1)],
           "3 位格雷码计数器。时钟上升沿时：Reset 有效则计数和 Overflow 清零（同步复位）；否则 En 为 1 时计数加一，"
           "从 7（格雷码 100）再加一时回到 0 并把 Overflow 置 1。Overflow 置 1 后一直保持，直到复位。",
           other="端口名大小写：Clk、Reset、En、Output、Overflow。", clock="Clk", reset=("Reset", "sync"),
           init=gray_init, step=gray_step, out=gray_out, gen=gray_gen),
    simple("expr", "表达式状态机", "practice", "课下 P1 练习", "expr", [("in", 8)], [("out", 1)],
           "每个时钟上升沿读入一个字符。若复位以来读入的字符串是合法表达式，out = 1，否则 out = 0。"
           "合法表达式：单个数字 0-9，或者用 + 、* 连接的合法表达式（如 1+2*3）。",
           other="clr 为异步复位。模块名按你的代码用 expr，名字不同也能按端口自动匹配。", clock="clk", reset=("clr", "async"),
           init=text_state, step=text_step, out=regex_out(EXPR), gen=expr_gen),
    simple("drink", "饮料售卖机", "practice", "课下 P1_L1_drink（1202-327）", "drink", [("coin", 2)],
           [("drink", 1), ("back", 2)],
           "饮料 2 元。coin：00 未投币，01 投 5 角，10 投 1 元，11 按退币。累计达到 2 元时 drink 为 1 保持一个周期，"
           "多出的钱同时从 back 找回；按退币时把已投的钱从 back 退回，保持一个周期。back：00 不返还，01 5 角，10 1 元，11 1.5 元。",
           other="reset 为异步复位，复位后回到初始状态、所有输出为 0。出货的那个周期仍然可以投币。", clock="clk",
           reset=("reset", "async"), init=drink_init, step=drink_step, out=drink_out, gen=drink_gen),
    simple("vote_plus", "投票表决器 Plus", "practice", "课下 P1_L1_vote_plus（1202-424）", "vote_plus",
           [("np", 32), ("vip", 8), ("vvip", 1)], [("result", 8)],
           "np 有 32 人、每票 1 分；vip 8 人、每票 4 分；vvip 1 人、每票 16 分。每个时钟上升沿读取投票信号并更新权值；"
           "某人投过一次票后，以后每个周期都视为投票。result 是当前总权值。",
           other="reset 为异步复位，复位时清空投票记录。截图没截到模块名，这里用 vote_plus，名字不同也能按端口自动匹配。",
           clock="clk", reset=("reset", "async"), init=vote_init, step=vote_step, out=vote_out, gen=vote_gen),
    simple("check110011", "检测 110011", "practice", "课下 P1_L2_check110011（1202-334）", "check110011", [("in", 1)],
           [("out", 1)],
           "检测输入序列中的 110011（可以重叠）。读入的最后 6 位是 110011 时 out = 1，否则 out = 0。"
           "样例：输入 1100110011，输出 0000010001。",
           other="reset 为异步复位；时钟上升沿时如果 reset 仍有效，状态仍然置零。截图没截到模块名，这里用 check110011，名字不同也能按端口自动匹配。",
           clock="clk", reset=("reset", "async"), init=text_state, step=bits_step, out=seq110011_out, gen=check110011_gen),
    simple("intcheck", "int 变量定义检查", "practice", "课下 P1_L2_intcheck（1202-336）", "intcheck", [("in", 8)],
           [("out", 1)],
           "判断串行读入的语句是否符合 C 语言定义 int 变量的语法：int <标识符>{,<标识符>};。标识符由字母、数字、下划线组成，"
           "不能以数字开头，不能是 int。int 之前、标识符和逗号之间、逗号和标识符之间、标识符和分号之间可以有零个或多个空格或 Tab，"
           "int 和标识符之间至少一个。读到分号时，若这条语句合法 out = 1，否则 out = 0；没读到分号时 out = 0。语句之间以分号分隔。",
           other="reset 为同步复位。截图没截到模块名，这里用 intcheck，名字不同也能按端口自动匹配。", clock="clk",
           reset=("reset", "sync"), init=text_state, step=text_step, out=intcheck_out, gen=intcheck_gen),
    simple("string2", "允许括号的表达式", "practice", "课下 P1_L7（1202-145）", "string2", [("in", 8)], [("out", 1)],
           "在表达式状态机的基础上允许一重括号：单个数字是 F；X、Y 是 F 时 X+Y、X*Y 也是 F；X 是 F 且不含括号时 (X) 也是 F。"
           "复位以来读入的字符串是合法 F 时 out = 1，否则 out = 0。例如 (1+2)*(3+4) 合法，((1+2)*(3+4)) 不合法。",
           other="clr 为异步复位。", clock="clk", reset=("clr", "async"), init=text_state, step=text_step,
           out=regex_out(STRING2), gen=string2_gen),

    simple("parity", "奇偶校验", "past", "2021 P1 课上 T1（游记回忆）", "parity", [("data", 32), ("funct", 1)], [("result", 32)],
           "result 的低 31 位等于 data 的低 31 位，最高位是校验位：funct = 0 时偶校验（result 中 1 的个数为偶数），"
           "funct = 1 时奇校验（1 的个数为奇数）。",
           other="游记作者说“记得是 funct 为 0 时偶校验”，模块名没记，这里用 parity，名字不同也能按端口自动匹配。",
           comb=parity_comb, gen=parity_gen),
    simple("equation", "方程匹配", "past", "2021 P1 课上 T3（游记回忆）", "equation", [("in", 8)], [("out", 1)],
           "一个数字或一个字母是表达式；表达式之间用 + - * / 连接仍是表达式；表达式 = 表达式 是方程。"
           "任意两个字符之间可以有任意多个空格。复位以来读入的字符串是方程时 out = 1，否则 out = 0。"
           "例：1+2=a+b 是方程，1++=b、+a+b=1+2 不是。",
           other="reset 为异步复位。开头和结尾的空格也忽略。模块名没记，这里用 equation，名字不同也能按端口自动匹配。",
           clock="clk", reset=("reset", "async"), init=text_state, step=text_step, out=equation_out, gen=equation_gen),
]

for k, p in enumerate([x for x in PROBLEMS if x["group"] == "practice"], 1):
    p["id"] = f"L{k:02d}"
for k, p in enumerate([x for x in PROBLEMS if x["group"] == "past"], 1):
    p["id"] = f"Q{k:02d}"
BY_ID = {p["id"]: p for p in PROBLEMS}
