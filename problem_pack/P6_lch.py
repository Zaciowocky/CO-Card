STAGE = "P6"
ID = "Q30"
TITLE = "lch：在字内循环取半字并符号扩展"
SOURCE = "2026-12-06 课上回忆（Q30）"
DESCRIPTION = """计算有效地址 Addr = base + 符号扩展的 offset。以 Addr[31:2] 为字地址读出整个字，再用 Addr[1:0] 作 idx，在字内循环取一个半字：
idx=0 取 word[15:0]；idx=1 取 word[23:8]；idx=2 取 word[31:16]；idx=3 取 {word[7:0], word[31:24]}。
取出的半字符号扩展成 32 位写入 rt。Addr 可以不对齐，读内存时只按字读取。写入目的固定是 rt。"""
NOTE = """练习编码 I 型 op=0x3f。课上原编码为 op=0x2d。
等价写法：把整个字循环右移 8×idx 位，取低 16 位再符号扩展。"""

@instr("lch rt, offset(base)", "111111 base rt offset16")
def lch(cpu, rt, base, offset):
    addr = u32(R[base] + offset)
    word = cpu.load(addr & ~3, 4)
    k = 8 * (addr & 3)
    rotated = u32((word >> k) | (word << (32 - k))) if k else word
    cpu.set_reg(rt, sext(rotated & 0xffff, 16))

TESTS = [
    ("字 0x80123456 的四个 idx", """
    li $1, 0x80123456
    sw $1, 0x100($0)
    lch $2, 0x100($0)
    lch $3, 0x101($0)
    lch $4, 0x102($0)
    lch $5, 0x103($0)
"""),
    ("半字最高位为 0 / 1，rt 与 base 相同，rt 为 $0", """
    li $1, 0x7fff8001
    sw $1, 0x104($0)
    li $2, 0x104
    lch $2, 0($2)
    li $3, 0x105
    lch $3, 0($3)
    li $4, 0x106
    lch $0, 0($4)
    lch $5, 0x107($0)
    lch $6, 7($4)
"""),
]
