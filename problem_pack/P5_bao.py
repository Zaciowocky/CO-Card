STAGE = "P5"
ID = "Q32"
TITLE = "bao：有符号加法溢出则跳转"
SOURCE = "2022 P5X 回忆（练习册 题单 24）"
DESCRIPTION = """把 rs、rt 按有符号数相加，判断结果是否超出 32 位有符号范围。
溢出时：跳到 PC + 4 + offset 左移两位，并且取消延迟槽（紧随的那条指令不执行）。
不溢出时：顺序执行 PC+4，延迟槽照常执行。
不写任何寄存器。例：0x7fffffff + 1、0x80000000 + 0x80000000 溢出；1 + 1、0xffffffff + 0xffffffff（即 −1 + −1）不溢出。"""
NOTE = """练习编码 I 型 op=0x19。本题库口径：命中时“跳转并取消延迟槽”，未命中时延迟槽正常执行。"""

@instr("bao rs, rt, label", "011001 rs rt offset16")
def bao(cpu, rs, rt, label):
    total = signed(R[rs]) + signed(R[rt])
    if not -(1 << 31) <= total < (1 << 31):
        cpu.jump(label)
        cpu.annul()
