STAGE = "P6"
ID = "Q34"
TITLE = "movp：rt 为正数时传送 rs"
SOURCE = "仓库 P5-P6_movp_blog"
DESCRIPTION = """当 rt 按 32 位有符号数解释严格大于零时，把 rs 复制到 rd；否则 rd 保持不变，不产生寄存器写。
0 和所有符号位为 1 的数都不满足条件，0x00000001 到 0x7fffffff 满足。传送和判断都使用本条指令执行前的源值。这是“条件写回”的典型题：条件为假时，这条指令不能被当作转发来源。"""
NOTE = """练习编码 R 型 funct=0x2c。编码中 shamt 位 [10:6] 不参与运算。"""

@instr("movp rd, rs, rt", "000000 rs rt rd 00000 101100", writes="rd")
def movp(cpu, rd, rs, rt):
    if signed(R[rt]) > 0:
        cpu.set_reg(rd, R[rs])
