STAGE = "P5"
ID = "Q35"
TITLE = "bmoal：1 比 0 多则链接并跳转"
SOURCE = "2024 回忆（仓库 P5_bmoal_2024_blog）"
DESCRIPTION = """统计 rs 的 32 位中 1 的个数。1 的个数严格大于 0 的个数（也就是至少 17 个 1）时，把本条指令地址加 8 写入 31 号寄存器，并相对跳转（目标 = PC + 4 + offset 左移两位）；否则不链接、不跳转。
恰有 16 个 1 时不跳转也不链接；符号位参与计数。两条路径都执行延迟槽。"""
NOTE = """练习编码 I 型 op=0x1b，rt 字段固定为 0。"""

@instr("bmoal rs, label", "011011 rs 00000 offset16")
def bmoal(cpu, rs, label):
    if ones(R[rs]) > 16:
        cpu.link(31)
        cpu.jump(label)

TESTS = [
    ("16 个 1 与 17 个 1 的边界", """
    li $1, 0x0000ffff
    bmoal $1, m1
    ori $2, $0, 0x22
m1: li $3, 0x0001ffff
    bmoal $3, m2
    ori $4, $0, 0x44
    ori $5, $0, 0x55
m2: li $6, 0xffffffff
    bmoal $6, m3
    ori $7, $0, 0x77
    ori $8, $0, 0x88
m3: bmoal $0, m4
    ori $9, $0, 0x99
m4: ori $10, $0, 0xaa
"""),
]
