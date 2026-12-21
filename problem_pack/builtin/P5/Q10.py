# P5-Q10 bltzalx：总是链接并执行延迟槽。rs 为负数时，将有符号偏移加上 2 的 k 次幂，再乘 4，作为相对 PC+4 的位移；k 取 rt 的最低两位。否则顺序继续。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bltzalx rs, rt, label", "110110 rs rt offset16")
def bltzalx(cpu, rs, rt, label):
    cpu.link(31)
    if signed(R[rs]) < 0:
        cpu.jump(label + 4 * (1 << (R[rt] & 3)))
