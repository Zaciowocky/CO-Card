STAGE = "P6"
ID = "Q28"
TITLE = "dhl：商与余数按位号比较后写 HI/LO"
SOURCE = "2026-12-06 课上回忆（Q28）"
DESCRIPTION = """对 rs、rt 作 32 位无符号除法，得到商 Q 和余数 R。设 hQ 为 Q 中最高位 1 的位号（Q 为 0 时取 −1），lR 为 R 中最低位 0 的位号（R 全为 1 时取 32）。把 hQ 与 lR 按有符号整数比较：
大于时，HI 写 Q，LO 写 R；
小于时，HI 写 R，LO 写 Q；
相等时，HI 写 Q 异或 R，LO 写 Q + R 的低 32 位。
这条指令不写通用寄存器。运算占用乘除部件 11 个周期，期间读写 HI/LO 的指令要等它完成，不依赖 HI/LO 的指令可以继续执行。保证 R[rt] ≠ 0。"""
NOTE = """练习编码 R 型 funct=0x3d。课上原编码为 funct=0x2d，与本题库已有题不冲突时也可以改回原值。
hQ、lR 要用带符号的变量比较：按无符号比较时，Q=0 对应的 −1 会被当成很大的数。"""

@instr("dhl rs, rt", "000000 rs rt 00000 00000 111101")
def dhl(cpu, rs, rt):
    a, b = R[rs], R[rt]
    if b == 0:
        raise ValueError("除数为 0，课程保证不会出现")
    q, r = a // b, a % b
    hq = q.bit_length() - 1              # Q 为 0 时是 -1
    lr = ctz(u32(~r))                    # R 全 1 时是 32
    if hq > lr:
        cpu.set_hilo(q, r)
    elif hq < lr:
        cpu.set_hilo(r, q)
    else:
        cpu.set_hilo(q ^ r, u32(q + r))

TESTS = [
    ("题面例子：100/7、7/8、6/4、13/4", """
    li $1, 100
    li $2, 7
    dhl $1, $2
    mfhi $3
    mflo $4
    li $1, 7
    li $2, 8
    dhl $1, $2
    mfhi $5
    mflo $6
    li $1, 6
    li $2, 4
    dhl $1, $2
    mfhi $7
    mflo $8
    li $1, 13
    li $2, 4
    dhl $1, $2
    mfhi $9
    mflo $10
"""),
    ("三种比较结果各取一个边界值", """
    li $1, 0xffffffff
    li $2, 1
    dhl $1, $2
    mfhi $3
    mflo $4
    li $1, 0xffffffff
    li $2, 0xffffffff
    dhl $1, $2
    mfhi $5
    mflo $6
    li $1, 0x80000000
    li $2, 3
    dhl $1, $2
    mfhi $7
    mflo $8
    li $1, 0
    li $2, 5
    dhl $1, $2
    mfhi $9
    mflo $10
    li $1, 1
    li $2, 0xffffffff
    dhl $1, $2
    mfhi $11
    mflo $12
"""),
    ("11 周期期间读写 HI/LO", """
    li $1, 1000
    li $2, 33
    li $5, 0x12345678
    dhl $1, $2
    mfhi $3
    mflo $4
    mtlo $5
    mfhi $6
    mflo $7
    dhl $2, $1
    add $8, $1, $2
    mflo $9
    mfhi $10
    dhl $1, $2
    mthi $5
    mfhi $11
    mflo $12
"""),
]
