# P6-Q02 multc：当 rs 按有符号数解释严格大于零时，对 rs、rt 进行 32 位有符号乘法，完整的 64 位积写入 HI、LO。否则保留 HI、LO。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("multc rs, rt", "000000 rs rt 00000 00000 110000")
def multc(cpu, rs, rt):
    if signed(R[rs]) > 0:
        p = signed(R[rs]) * signed(R[rt])
        cpu.set_hilo(p >> 32, p)
