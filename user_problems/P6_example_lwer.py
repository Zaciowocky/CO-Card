STAGE = "P6"
TITLE = "lwer（示例）：读字后按和选择偶数目的寄存器"
DESCRIPTION = """清除有效地址最低两位后读出整字。读数加上旧 rt，结果与 0x1e 按位与，得到目的寄存器编号，把原始读数写入该寄存器。
这是一道示例题，演示“目的寄存器由数据决定”的写法：writes 声明了所有可能的目的。"""

@instr("lwer rt, offset(base)", "111001 base rt offset16", writes="0..30")
def lwer(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset) & ~3, 4)
    cpu.set_reg((word + R[rt]) & 0x1e, word)
