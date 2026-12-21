# P6-M10 lbnez：读取有效地址处的一个字节。该字节非零时，将其符号扩展后写入 rt；为零时不写回。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lbnez rt, offset(base)", "110010 base rt offset16")
def lbnez(cpu, rt, base, offset):
    byte = cpu.load(u32(R[base] + offset), 1)
    if byte:
        cpu.set_reg(rt, sext(byte, 8))
