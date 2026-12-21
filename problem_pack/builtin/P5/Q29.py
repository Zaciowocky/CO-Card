# P5-Q29 lweo：读出整字，偶数写 rt，奇数写 $31；实际写回值始终是原始读数。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lweo rt, offset(base)", "010110 base rt offset16")
def lweo(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset), 4)
    cpu.set_reg(31 if word & 1 else rt, word)
