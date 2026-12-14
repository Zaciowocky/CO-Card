STAGE = "P6"
ID = "Q35"
TITLE = "btheq：最高位 1 的位置相同则跳转"
SOURCE = "往年课上题（btheq）"
DESCRIPTION = """分别找出 GPR[rs] 和 GPR[rt] 中最高位的 1 所在的位置（即 31 减去前导零个数）。两者位置相同时，以 PC+4 为基址，加上符号扩展的 offset 左移两位，相对跳转；否则不跳转。延迟槽始终执行。不链接，不写寄存器。
例如 0x00000005 和 0x00000007 的最高位 1 都在第 2 位，跳转；0x00000008 和 0x00000007 分别在第 3 位和第 2 位，不跳转；负数的最高位 1 都在第 31 位。
两个寄存器都为 0 时都没有 1，按“前导零个数都是 32、相同”处理，跳转。"""
NOTE = """练习编码 I 型 op=0x1d。等价写法：clz(rs) == clz(rt) 时跳转。两个源寄存器都在 D 级读，需要转发或阻塞。"""

@instr("btheq rs, rt, label", "011101 rs rt offset16")
def btheq(cpu, rs, rt, label):
    if clz(R[rs]) == clz(R[rt]):
        cpu.jump(label)

TESTS = [
    ("两个都为 0：跳转", """
    ori $1, $0, 0
    ori $2, $0, 0
    btheq $1, $2, T1
    ori $3, $0, 1
    ori $4, $0, 2
T1: ori $5, $0, 3
"""),
    ("同一位置不同数值：0x5 与 0x7 跳转，0x8 与 0x7 不跳转", """
    ori $1, $0, 5
    ori $2, $0, 7
    btheq $1, $2, T1
    ori $3, $0, 1
    ori $4, $0, 2
T1: ori $1, $0, 8
    btheq $1, $2, T2
    ori $5, $0, 3
    ori $6, $0, 4
T2: ori $7, $0, 5
"""),
    ("负数与 0x80000000 跳转，0 与 1 不跳转", """
    lui $1, 0x8000
    lui $2, 0xffff
    btheq $1, $2, T1
    ori $3, $0, 1
    ori $4, $0, 2
T1: ori $5, $0, 1
    btheq $0, $5, T2
    ori $6, $0, 3
    ori $7, $0, 4
T2: ori $8, $0, 5
"""),
]
