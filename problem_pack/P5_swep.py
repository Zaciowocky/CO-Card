STAGE = "P5"
ID = "Q31"
TITLE = "swep：四字节两两乘积相等才写内存"
SOURCE = "2026 P5X 课上回忆（练习册 题目册 70）"
DESCRIPTION = """有效地址 = base + 符号扩展的 offset。把 rt 的四个字节从高到低记为 a、b、c、d（a=rt[31:24]，d=rt[7:0]）。当 a×d 等于 b×c 时，把 rt 整个字写入有效地址指定的内存字；否则不写内存。
乘积按无符号数、保留完整的 16 位比较，不要被 8 位表达式截断：例如 a=0x10、b=0、c=0、d=0x10 时 256 不等于 0，不写。
这条指令不写通用寄存器。地址保证字对齐。要点：写使能是“条件写内存”，不能只在寄存器写回级过滤。"""
NOTE = """练习编码 I 型 op=0x1d。rt 作为待存数据在 M 级才用到，base 在 E 级用到。"""

@instr("swep rt, offset(base)", "011101 base rt offset16")
def swep(cpu, rt, base, offset):
    value = R[rt]
    a, b, c, d = bits(value, 31, 24), bits(value, 23, 16), bits(value, 15, 8), bits(value, 7, 0)
    addr = u32(R[base] + offset)
    if a * d == b * c:
        cpu.store(addr, 4, value)

TESTS = [
    ("条件成立：几组乘积相等的值", """
    li $1, 0x200
    li $2, 0x02030203
    swep $2, 0($1)
    lw $3, 0($1)
    li $4, 0
    swep $4, 4($1)
    lw $5, 4($1)
    li $6, 0xffff0101
    swep $6, 8($1)
    lw $7, 8($1)
    li $8, 0x12000012
    swep $8, 12($1)
    lw $9, 12($1)
"""),
    ("条件不成立不写，包括 8 位截断会误判的值", """
    li $1, 0x200
    li $2, 0x11111111
    sw $2, 0($1)
    sw $2, 4($1)
    sw $2, 8($1)
    li $3, 0x10000010
    swep $3, 0($1)
    lw $4, 0($1)
    li $5, 0x02030204
    swep $5, 4($1)
    lw $6, 4($1)
    li $7, 0x01020304
    swep $7, 8($1)
    lw $8, 8($1)
"""),
]
