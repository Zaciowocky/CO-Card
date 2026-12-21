# P5-M10 lwxsel：以字偏移读数，与旧 rt 异或。异或最高位为 1 时目的为 rt，否则为异或低四位。实际写回原始读数。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwxsel rt, offset(base)", "110111 base rt offset16")
def lwxsel(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset * 4), 4)
    mixed = word ^ R[rt]
    cpu.set_reg(rt if mixed >> 31 else mixed & 15, word)
