STAGE = "P5"
ID = "Q30"
TITLE = "bgeal：有符号大于等于则链接并跳转"
SOURCE = "2026 课上回忆（练习册 题目册 43）"
DESCRIPTION = """把 rs、rt 按 32 位有符号数比较。rs 大于等于 rt 时，把本条指令地址加 8 写入 31 号寄存器，并相对跳转（目标 = PC + 4 + offset 左移两位）；否则不链接、不跳转，顺序执行 PC+8。
两条路径都执行延迟槽。比较必须按有符号数：0x80000000 小于 0x7fffffff。"""
NOTE = """练习编码 I 型 op=0x18。rs、rt 都在 D 级读；写目的固定是 $31，且只有条件成立时才写。"""

@instr("bgeal rs, rt, label", "011000 rs rt offset16")
def bgeal(cpu, rs, rt, label):
    if signed(R[rs]) >= signed(R[rt]):
        cpu.link(31)
        cpu.jump(label)
