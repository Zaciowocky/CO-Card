# P5-Q28 bovc：两个输入的有符号加法溢出时相对跳转并链接到 $31，否则不链接。两条路径都执行槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bovc rs, rt, label", "010101 rs rt offset16")
def bovc(cpu, rs, rt, label):
    total = signed(R[rs]) + signed(R[rt])
    if not -0x80000000 <= total <= 0x7fffffff:
        cpu.link(31)
        cpu.jump(label)
