# P4-Q14 lha：半字为 4 的倍数时加载，否则写 0
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lha rt, offset(base)", "111001 base rt offset16")
def lha(cpu, rt, base, offset):
    h = cpu.load(u32(R[base] + offset), 2)
    if h & 3 == 0:
        cpu.set_reg(rt, sext(h, 16))
    else:
        cpu.set_reg(rt, 0)
