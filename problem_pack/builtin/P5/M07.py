# P5-M07 lwnz：整字读数非零才写 rt，为零保留旧值。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwnz rt, offset(base)", "110100 base rt offset16")
def lwnz(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset), 4)
    if word:
        cpu.set_reg(rt, word)
