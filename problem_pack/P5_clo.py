STAGE = "P5"
ID = "Q39"
TITLE = "clo：统计前导 1 的个数"
SOURCE = "教学补充题 E02"
DESCRIPTION = """从 rs 的最高位 bit31 开始向低位检查，统计遇到第一个 0 之前连续的 1 的个数，结果写入 rd。rs 全为 1 时结果为 32，最高位为 0 时结果为 0。
例：0xffffffff 写 32，0x7fffffff 写 0，0xf0000000 写 4。只读 rs。"""
NOTE = """练习编码 SPECIAL2 型 op=0x1c，funct=0x21（与标准 MIPS 的 clo 相同）。这是教学补充题，不是往年真题。"""

@instr("clo rd, rs", "011100 rs 00000 rd 00000 100001", writes="rd")
def clo(cpu, rd, rs):
    cpu.set_reg(rd, clz(u32(~R[rs])))
