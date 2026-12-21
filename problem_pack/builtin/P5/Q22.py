# P5-Q22 ccs：统计读出字高、低半字中 1 的个数。高半字计数更大时目的为 31，否则目的为高半字计数。写入值为读数与旧 rt 的异或。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("ccs rt, offset(base)", "111111 base rt offset16")
def ccs(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset), 4)
    hi = ones(word >> 16)
    lo = ones(word & 0xffff)
    cpu.set_reg(31 if hi > lo else hi, word ^ R[rt])
