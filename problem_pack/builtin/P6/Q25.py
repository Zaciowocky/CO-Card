# P6-Q25 mrb：将旧 rs 加旧 LO，保留低 32 位后循环左移 LO[4:0] 位，结果写 rd。结果再与旧 rt 作无符号乘法，在每个字节内反转位序，最终写 HI、LO。乘法和反转共 6 周期。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("mrb rd, rs, rt", "000000 rs rt rd 00000 111010")
def mrb(cpu, rd, rs, rt):
    total = u32(R[rs] + cpu.lo)
    s = cpu.lo & 31
    v = u32((total << s) | (total >> (32 - s)))
    cpu.set_reg(rd, v)
    p = v * R[rt]
    res = 0
    for i in range(8):
        b = (p >> (8 * i)) & 255
        r = 0
        for j in range(8):
            r = r | (((b >> j) & 1) << (7 - j))
        res = res | (r << (8 * i))
    cpu.set_hilo(res >> 32, res)
