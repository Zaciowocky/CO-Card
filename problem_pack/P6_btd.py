STAGE = "P6"
ID = "Q33"
TITLE = "btd：双寄存器变距无条件跳转"
SOURCE = "仓库 P6_btd_2024_blog"
DESCRIPTION = """先求 rs、rt 的 32 位和 s。取 s 的 bit30 到 bit1 共 30 位，后面补两个 0，得到 32 位数 d；再取 d 的低 30 位，后面再补两个 0，得到变距位移。把这个位移加上符号扩展的 offset（offset 不左移），得到相对 PC+4 的总位移。
执行延迟槽后无条件跳到 PC + 4 + 总位移。不链接，不写寄存器。
小心：offset 直接相加，不要像普通分支那样乘 4；目标地址由两个源寄存器的和算出，可能不是四字节对齐。"""
NOTE = """练习编码 I 型 op=0x3d。自动生成的测试里目标地址总是落在程序里；目标不对齐的情形课程没有要求，不测。"""

@instr("btd rs, rt, imm", "111101 rs rt offset16")
def btd(cpu, rs, rt, simm):
    s = u32(R[rs] + R[rt])
    d = u32(bits(s, 30, 1) << 2)             # s[30:1] 后补两个 0
    displacement = u32((bits(d, 29, 0) << 2) + simm)
    cpu.jump(u32(cpu.pc + 4 + displacement))
