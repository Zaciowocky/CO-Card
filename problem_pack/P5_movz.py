STAGE = "P5"
ID = "Q38"
TITLE = "movz：rt 为零时传送 rs"
SOURCE = "教学补充题 E04"
DESCRIPTION = """rt 的值等于 0 时，把 rs 复制到 rd；否则 rd 保持不变，不产生寄存器写。判断和传送都使用本条指令执行前的源值。
例：旧 rd=9、rs=5：rt=0 时 rd 变为 5；rt=1 时 rd 仍为 9。条件为假时这条指令不能作为转发来源。"""
NOTE = """练习编码 R 型 funct=0x0a（与标准 MIPS 的 movz 相同）。这是教学补充题，不是往年真题。"""

@instr("movz rd, rs, rt", "000000 rs rt rd 00000 001010", writes="rd")
def movz(cpu, rd, rs, rt):
    if R[rt] == 0:
        cpu.set_reg(rd, R[rs])

TESTS = [
    ("rt 为 0 与非 0，rd 与源相同", """
    li $1, 5
    li $2, 9
    move $3, $0
    movz $2, $1, $3
    add $4, $2, $0
    li $5, 1
    li $6, 9
    movz $6, $1, $5
    add $7, $6, $0
    movz $1, $1, $0
    movz $8, $2, $0
    movz $0, $2, $0
    movz $9, $2, $2
    add $10, $9, $0
"""),
    ("rt 由 load、运算刚刚产生为 0 / 非 0", """
    li $1, 0x11111111
    li $2, 0x22222222
    li $9, 0x200
    sw $0, 0($9)
    lw $3, 0($9)
    movz $2, $1, $3
    add $4, $2, $0
    li $5, 7
    sw $5, 4($9)
    lw $6, 4($9)
    movz $2, $5, $6
    sw $2, 8($9)
    sub $7, $5, $5
    movz $8, $1, $7
    add $10, $8, $0
    add $11, $1, $0
    movz $11, $2, $0
    add $12, $11, $0
"""),
]
