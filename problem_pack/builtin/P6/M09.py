# P6-M09 multfold：先进行 32 位无符号乘法。若 64 位积的最低位为 1，交换积的高低 32 位；否则保持。最终高半写 HI，低半写 LO，运算需要 3 个周期。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("multfold rs, rt", "000000 rs rt 00000 00000 110110")
def multfold(cpu, rs, rt):
    p = R[rs] * R[rt]
    if p & 1:
        p = ((p & 0xffffffff) << 32) | (p >> 32)
    cpu.set_hilo(p >> 32, p)
