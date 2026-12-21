# P5-M08 lbsel：字节符号扩展，负数写 base，否则写 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lbsel rt, offset(base)", "110101 base rt offset16")
def lbsel(cpu, rt, base, offset):
    byte = cpu.load(u32(R[base] + offset), 1)
    if byte & 128:
        cpu.set_reg(base, sext(byte, 8))
    else:
        cpu.set_reg(rt, sext(byte, 8))
