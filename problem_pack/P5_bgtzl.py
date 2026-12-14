STAGE = "P5"
ID = "Q37"
TITLE = "bgtzl：大于零则跳转，否则作废延迟槽"
SOURCE = "教学补充题 E03"
DESCRIPTION = """rs 按有符号数解释严格大于零时，延迟槽执行后相对跳转（目标 = PC + 4 + offset 左移两位）；否则不跳转，并且作废延迟槽（紧随的指令不执行），直接执行 PC+8。
不链接，不写寄存器。rs 为 0 时不跳转，延迟槽也不执行。这是典型的 likely 分支。"""
NOTE = """练习编码 I 型 op=0x17，rt 字段固定为 0。这是教学补充题，不是往年真题。"""

@instr("bgtzl rs, label", "010111 rs 00000 offset16")
def bgtzl(cpu, rs, label):
    if signed(R[rs]) > 0:
        cpu.jump(label)
    else:
        cpu.annul()
