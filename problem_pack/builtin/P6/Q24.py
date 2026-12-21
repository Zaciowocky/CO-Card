# P6-Q24 madd：先求两个 32 位有符号数的完整 64 位乘积，再加到旧 HI、LO 拼接值中，结果保留低 64 位写回 HI、LO。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("madd rs, rt", "000000 rs rt 00000 00000 111011")
def madd(cpu, rs, rt):
    v = ((cpu.hi << 32) | cpu.lo) + signed(R[rs]) * signed(R[rt])
    cpu.set_hilo(v >> 32, v)
