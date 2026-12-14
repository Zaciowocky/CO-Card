STAGE = "P5"
ID = "Q34"
TITLE = "ae：立即数与相邻位异或结果拼接，写 rs"
SOURCE = "2024 回忆（练习册 题单 15）"
DESCRIPTION = """把 16 位立即数 imm 放在结果的低 16 位。结果的第 16 位等于 imm 的最低位，往上每一位（第 16+i 位，i 从 1 到 15）等于 imm[i] 与 imm[i−1] 的异或。把这个 32 位结果写入 rs。
注意：目的寄存器是 rs（不是 rt 或 rd），而且 rs 的旧值不参与运算，所以这条指令只写不读；立即数按 16 位位串使用，不做符号扩展。
例：imm=0xffff 时结果为 0x0001ffff；imm=0 时结果为 0。"""
NOTE = """练习编码 I 型 op=0x1f，rt 字段固定为 0。因为 rs 只写不读，rs 字段不会产生阻塞。"""

@instr("ae rs, imm", "011111 rs 00000 imm16", writes="rs")
def ae(cpu, rs, uimm):
    high = (uimm ^ (uimm << 1)) & 0xffff      # 第 16+i 位 = imm[i] ^ imm[i-1]，imm[-1] 取 0
    cpu.set_reg(rs, (high << 16) | uimm)
