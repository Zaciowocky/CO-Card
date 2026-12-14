STAGE = "P6"
ID = "Q31"
TITLE = "wtd：循环移位和的无符号比较"
SOURCE = "仓库 P6_wtd_2024_blog"
DESCRIPTION = """对 rs 的 32 种循环移位结果（包括原数本身）逐个累加，每次累加保留低 32 位，得到 L；对 rt 同样得到 R。把 L 与 R 按无符号数比较：L 较大写 1，L 较小写 0xffffffff（即 −1），相等写 0，结果写入 rd。
提示：每个为 1 的位在 32 次循环里恰好在每个位置出现一次，所以 L 等于 rs 中 1 的个数取负再取低 32 位。这题和 crt 是“有符号 / 无符号比较”的一对。"""
NOTE = """练习编码 R 型 funct=0x3c。编码中 shamt 位 [10:6] 不参与运算。"""

@instr("wtd rd, rs, rt", "000000 rs rt rd 00000 111100", writes="rd")
def wtd(cpu, rd, rs, rt):
    def rotate_sum(x):
        total = 0
        for _ in range(32):
            total = (total + x) & MASK
            x = ((x & 1) << 31) | (x >> 1)
        return total
    left, right = rotate_sum(R[rs]), rotate_sum(R[rt])
    cpu.set_reg(rd, 1 if left > right else MASK if left < right else 0)
