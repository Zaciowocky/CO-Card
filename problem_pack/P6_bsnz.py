STAGE = "P6"
ID = "Q32"
TITLE = "bsnz：两个非零且同号则跳转"
SOURCE = "仓库 P5-P6_bsnz_blog"
DESCRIPTION = """当 rs、rt 都不为零，并且符号位（bit31）相同时，以 PC+4 为基址，加上符号扩展的 offset 左移两位，相对跳转。延迟槽始终执行。不链接，不写寄存器。
rs 或 rt 为零时一律不跳转；0 和负数、0 和正数都不满足条件。"""
NOTE = """练习编码 I 型 op=0x3c。两个源寄存器都在 D 级读，需要转发或阻塞。"""

@instr("bsnz rs, rt, label", "111100 rs rt offset16")
def bsnz(cpu, rs, rt, label):
    a, b = R[rs], R[rt]
    if a != 0 and b != 0 and bits(a, 31) == bits(b, 31):
        cpu.jump(label)
