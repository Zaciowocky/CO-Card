# P6-Q09 bds：把两个输入都看作 32 位无符号数，用较大的数除以较小的数。商写入 LO，余数写入 HI。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bds rs, rt", "000000 rs rt 00000 00000 110100")
def bds(cpu, rs, rt):
    n = max(R[rs], R[rt])
    m = min(R[rs], R[rt])
    if m == 0:
        raise ValueError("bds 输入为零")
    cpu.set_hilo(n % m, n // m)
