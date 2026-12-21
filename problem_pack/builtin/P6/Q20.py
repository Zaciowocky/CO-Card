# P6-Q20 fmultu：先求两个 32 位无符号数的 64 位乘积。若高 32 位为零，直接写入 HI、LO。否则在这个 64 位乘积中寻找最高的 1 的位号和最低的 0 的位号，取两位号差的绝对值，翻转乘积中该位号的位，再写入 HI、LO。位号从最低位 0 开始。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("fmultu rs, rt", "000000 rs rt 00000 00000 111001")
def fmultu(cpu, rs, rt):
    p = R[rs] * R[rt]
    if p >> 32:
        h = p.bit_length() - 1
        z = 0
        while (p >> z) & 1:
            z += 1
        p = p ^ (1 << abs(h - z))
    cpu.set_hilo(p >> 32, p)
