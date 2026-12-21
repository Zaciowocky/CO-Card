# P5-Q25 lhp：以字偏移读出整字，与旧 rt 异或。异或结果高低半字相同时，目的为最高 1 的位号；否则目的为 31。写入原始读数。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lhp rt, offset(base)", "010010 base rt offset16")
def lhp(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset * 4), 4)
    mixed = word ^ R[rt]
    if (mixed >> 16) == (mixed & 0xffff):
        cpu.set_reg(max(0, mixed.bit_length() - 1), word)
    else:
        cpu.set_reg(31, word)
