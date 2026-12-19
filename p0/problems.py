"""P0 Logisim 题库：顶层引脚、Python 参考模型、测试脚本生成。

mode:
  comb       组合电路：设输入 → 读输出
  clockpin   顶层有 clk 输入引脚：设输入 → (异步复位脉冲) → clk 上升沿 → 读输出（Moore，读的是沿后的状态）
  mealy      电路里用内置 Clock：设输入 → 读输出（Mealy，取决于当前状态和当前输入）→ 推进到下一个上升沿
  settle     电路里用内置 Clock，输入固定后跑若干个周期，检查输出最终稳定为正确值、中途只出现 0 或正确值
"""
import random

# ---------------------------------------------------------------- CRC

def crc_comb(i):
    a, b = i["A"], i["B"]
    x = a << 3
    for k in range(10, 2, -1):
        if x >> k & 1:
            x ^= b << (k - 3)
    return dict(C=a << 3 | x & 7)


def crc_gen(rng):
    vs = [dict(A=a, B=b) for a in (0, 1, 0x80, 0xFF, 0x5A, 0xA5) for b in (8, 9, 0xB, 0xD, 0xF)]
    vs += [dict(A=rng.randrange(256), B=8 | rng.randrange(8)) for _ in range(60)]
    return [("fixed", "边界组合", vs[:30]), ("rand", "随机", vs[30:])]


# ---------------------------------------------------------------- ftoi

def ftoi_comb(i):
    f = i["float"]
    s, e, m = f >> 15, f >> 10 & 31, f & 1023
    if e == 0 or e == 31:
        return {"int": 0}
    v = 1024 | m
    v = v << (e - 25) if e >= 25 else v >> (25 - e)
    return {"int": (-v) & 0xFFFFFFFF if s else v}


def ftoi_gen(rng):
    def mk(s, e, m):
        return {"float": s << 15 | e << 10 | m}
    edge = [mk(s, e, m) for s in (0, 1) for e in (0, 1, 14, 15, 16, 24, 25, 26, 30, 31) for m in (0, 1, 0x200, 0x3FF)]
    rnd = [{"float": rng.randrange(65536)} for _ in range(80)]
    return [("edge", "零、非规格化、1 附近、最大值、无穷/NaN", edge), ("rand", "随机", rnd)]


# ---------------------------------------------------------------- GRF

def grf_init():
    return [0] * 32


def grf_step(regs, i):
    regs = list(regs)
    if i["WE"] and i["A3"]:
        regs[i["A3"]] = i["WD"]
    return regs


def grf_out(regs, i):
    return dict(RD1=regs[i["A1"]], RD2=regs[i["A2"]])


def grf_gen(rng):
    def op(we, a3, wd, a1, a2, r=None):
        d = dict(WE=we, A3=a3, WD=wd, A1=a1, A2=a2)
        if r:
            d["_rst"] = r
        return d
    basic = [op(1, r, 0x11111111 * (r % 15 + 1) ^ r, r, 0) for r in range(1, 32)] + \
            [op(0, 0, 0, r, 31 - r) for r in range(32)]
    zero = [op(1, 0, 0xFFFFFFFF, 0, 0), op(1, 5, 7, 0, 5), op(0, 5, 9, 5, 0)]
    reset = [op(1, 3, 0xABCD, 3, 3), op(0, 0, 0, 3, 3, "pulse"), op(1, 4, 1, 4, 3), op(0, 0, 0, 4, 4, "level"),
             op(0, 0, 0, 4, 3)]
    rnd = [op(rng.randint(0, 1), rng.randrange(32), rng.getrandbits(32), rng.randrange(32), rng.randrange(32),
              "pulse" if rng.random() < 0.03 else None) for _ in range(150)]
    return [("basic", "依次写 31 个寄存器再读出", basic), ("zero", "0 号寄存器与写使能", zero),
            ("reset", "异步复位清零", reset), ("rand", "随机读写", rnd)]


# ---------------------------------------------------------------- FSM（Mealy）

def fsm_init():
    return ()


def fsm_step(h, i):
    return (h + (i["In"],))[-2:]


def fsm_mealy(h, i):
    return dict(Z=int(len(h) == 2 and h[0] == 1 and h[1] in (0, 2) and i["In"] in (0, 2)))


def fsm_gen(rng):
    def seq(xs, rst=()):
        return [dict(In=x, **({"_rst": "level"} if k in rst else {})) for k, x in enumerate(xs)]
    return [("basic", "1 0 0 / 1 2 2 / 1 0 2", seq([1, 0, 0, 3, 1, 2, 2, 3, 1, 0, 2])),
            ("near", "差一个的情况", seq([1, 1, 0, 3, 0, 1, 3, 0, 1, 0, 1, 2, 3, 2, 0])),
            ("chain", "连续出现", seq([1, 0, 0, 1, 2, 0, 0, 1, 0, 2, 2, 2])),
            ("clr", "同步清零", seq([1, 0, 0, 1, 0, 0, 1, 2], rst=(4,))),
            ("rand", "随机", seq([rng.choice([0, 1, 1, 2, 3]) for _ in range(120)], rst=(rng.randrange(20, 100),)))]


# ---------------------------------------------------------------- navigation

#   C  G        坐标 (x, y)：A(0,0) B(0,1) C(0,2) D(1,1) G(1,2)，(1,0) 是墙
#   B  D        dir：0 上，1 右，2 下，3 左
#   A  #
CELLS = {(0, 0), (0, 1), (0, 2), (1, 1), (1, 2)}
GOAL = (1, 2)
MOVES = {0: (0, 1), 1: (1, 0), 2: (0, -1), 3: (-1, 0)}


def nav_init():
    return ((0, 0), 0, 0)      # (位置, arrive, hit)


def nav_step(s, i):
    pos, arrive, _ = s
    if arrive:
        return ((0, 0), 0, 0)
    dx, dy = MOVES[i["dir"]]
    nxt = (pos[0] + dx, pos[1] + dy)
    if nxt not in CELLS:
        return (pos, 0, 1)
    if nxt == GOAL:
        return (nxt, 1, 0)
    return (nxt, 0, 0)


def nav_out(s, i=None):
    return dict(arrive=s[1], hit=s[2])


def nav_gen(rng):
    def seq(xs, rst=None):
        return [dict(dir=x, **({"_rst": rst[k]} if rst and k in rst else {})) for k, x in enumerate(xs)]
    return [("path1", "上上右到达", seq([0, 0, 1, 0, 0, 1])),
            ("path2", "上右上到达", seq([0, 1, 0, 3, 1])),
            ("walls", "撞墙", seq([1, 2, 3, 0, 3, 0, 0, 0, 3, 2, 1, 1, 2])),
            ("back", "走回头路", seq([0, 2, 0, 0, 2, 1, 3, 1, 0])),
            ("reset", "异步复位回到起点", seq([0, 0, 2, 1, 0, 1, 2], {3: "pulse"})),
            ("rand", "随机", seq([rng.randrange(4) for _ in range(150)], {rng.randrange(150): "pulse"}))]


# ---------------------------------------------------------------- 递推数列

def seq_value(n):
    a = [0, 1, 1, 1]
    for k in range(4, n + 1):
        a.append((a[k - 1] + (a[k - 2] & a[k - 3])) & 0xFFFFFFFF)
    return a[n]


def recursive_gen(rng):
    ns = [0, 1, 2, 3, 4, 5, 6, 10, 17, 25, 30, 31]
    return [(f"n{n}", f"n = {n}", [dict(n=n)]) for n in ns]


PROBLEMS = [
    dict(id="L01", name="CRC", title="CRC 校验码", group="practice", source="课下 P0_L0_CRC", top="CRC", mode="comb",
         inputs=[("A", 8), ("B", 4)], outputs=[("C", 11)], comb=crc_comb, gen=crc_gen,
         description="A 是 8 位原数据，B 是 4 位除数（生成多项式，最高位保证为 1）。在 A 后面补 3 个 0 得到 11 位数，"
                     "做模 2 除法（异或代替减法）除以 B，得到 3 位余数。输出 C = {A, 余数}，共 11 位。",
         other="规则核对过：你的 crc.circ 和 2021 级学长的 P0_L0_CRC.circ 在 B 最高位为 1 的全部 2048 种输入上都与上面一致。"),
    dict(id="L02", name="GRF", title="寄存器堆", group="practice", source="课下 P0_L0_GRF", top="grf", mode="clockpin",
         inputs=[("A1", 5), ("A2", 5), ("A3", 5), ("WD", 32), ("WE", 1)], outputs=[("RD1", 32), ("RD2", 32)],
         clock="clk", reset=("reset", "async"), init=grf_init, step=grf_step, out=grf_out, gen=grf_gen,
         description="32 个 32 位寄存器。RD1、RD2 组合读出 A1、A2 号寄存器；时钟上升沿时若 WE = 1，把 WD 写入 A3 号寄存器。"
                     "0 号寄存器恒为 0（写入无效）。reset 为异步复位，所有寄存器清零。"),
    dict(id="L03", name="FSM", title="Mealy 状态机", group="practice", source="课下 P0_L0_FSM", top="fsm", mode="mealy",
         inputs=[("In", 2)], outputs=[("Z", 1)], reset=("CLR", "sync"), aliases={"In": ["in"], "CLR": ["clr"], "Z": ["out"]},
         init=fsm_init, step=fsm_step, mealy=fsm_mealy, gen=fsm_gen,
         description="用内置时钟驱动的 Mealy 型状态机，In 为 2 位输入。当之前最近读入的两个输入依次是 1、偶数（0 或 2），"
                     "并且当前输入也是偶数时，Z = 1；其余情况 Z = 0。CLR 为同步清零。",
         other="原题题面没有找到，这条规则是用你的 fsm.circ 和 2021 级学长的 P0_L0_FSM.circ 反推的：两份电路在长度 4 以内的所有输入历史上"
               "输出完全一致，并且都满足上面的描述。端口名按你的电路用 In、CLR、Z（学长的电路用 in、clr、out，也能识别）。"
               "评测方式：每个周期先给输入、读 Z（Mealy 输出取决于当前输入），再推进内置时钟到下一个上升沿。"),
    dict(id="L04", name="ftoi", title="半精度浮点转整数", group="practice", source="课下 P0_L1_ftoi", top="ftoi", mode="comb",
         inputs=[("float", 16)], outputs=[("int", 32)], comb=ftoi_comb, gen=ftoi_gen,
         description="float 是 16 位浮点数：1 位符号、5 位阶码（偏置 15）、10 位尾数。输出向零取整后的 32 位有符号整数（补码）。"
                     "阶码为 0（零和非规格化数）输出 0；阶码全 1（无穷大和 NaN）也输出 0。",
         other="规则核对过：你的 ftoi.circ 和 2021 级学长的 P0_L1_ftoi.circ 在全部 65536 种输入上输出相同，并且都与上面一致。"),
    dict(id="L05", name="navigation", title="导航", group="practice", source="课下 P0_L1_navigation_2020", top="navigation",
         mode="clockpin", inputs=[("dir", 2)], outputs=[("arrive", 1), ("hit", 1)], clock="clk", reset=("reset", "async"),
         init=nav_init, step=nav_step, out=nav_out, gen=nav_gen,
         description="在下面的地图里走迷宫，起点 A，终点 G，# 是墙，地图外面也是墙：\n\n    C  G\n    B  D\n    A  #\n\n"
                     "dir：0 上，1 右，2 下，3 左。每个时钟上升沿按 dir 走一步：撞墙则留在原地并且 hit = 1（保持一个周期）；"
                     "走到 G 时 arrive = 1（保持一个周期），下一个上升沿无论 dir 是什么都回到起点 A。reset 为异步复位，回到起点、输出清零。",
         other="原题题面没有找到，地图和规则是用你的 navigation.circ 和 2021 级学长的电路反推的：两份电路的状态转移完全相同（9 个状态）。"),
    dict(id="Q01", name="recursive", title="递推数列", group="past", source="2021 P0 课上 T3（游记回忆）", top="main",
         mode="settle", inputs=[("n", 5)], outputs=[("out", 32)], cycles=45, gen=recursive_gen, value=seq_value,
         description="a0 = 0，a1 = a2 = a3 = 1，an = a(n-1) + (a(n-2) & a(n-3))（& 为按位与，结果取低 32 位）。"
                     "输入 n（5 位），输出 an（32 位）。电路用内置时钟，算出结果之前输出保持 0，算出之后一直保持 an。",
         other="评测方式：给定 n 后推进 45 个时钟周期，要求中途只出现 0 或 an，最后稳定为 an。"),
]
BY_ID = {p["id"]: p for p in PROBLEMS}
