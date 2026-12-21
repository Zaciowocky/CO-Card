# P6-Q21 jmv：把 rs、rt 相加，和只保留低 32 位。取和的 bit30 到 bit1 组成一个 30 位无符号数，将它乘 4 后加到普通 PC 相对分支地址上。不写寄存器，执行一个延迟槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("jmv rs, rt, label", "111010 rs rt offset16")
def jmv(cpu, rs, rt, label):
    cpu.jump(label + (((u32(R[rs] + R[rt]) >> 1) & 0x3fffffff) << 2))
