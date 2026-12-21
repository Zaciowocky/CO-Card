# P6-Q05 msub：先计算 rs 与 rt 的 64 位有符号乘积，再用旧的 HI、LO 拼接值减去这个积，结果保留低 64 位写回 HI、LO。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("msub rs, rt", "000000 rs rt 00000 00000 110010")
def msub(cpu, rs, rt):
    v = ((cpu.hi << 32) | cpu.lo) - signed(R[rs]) * signed(R[rt])
    cpu.set_hilo(v >> 32, v)
