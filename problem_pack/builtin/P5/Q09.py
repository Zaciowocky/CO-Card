# P5-Q09 lhogez：读取半字，1 的个数严格大于 8 时零扩展写入 rt；否则向 $31 写入本条指令地址加 4。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lhogez rt, offset(base)", "110101 base rt offset16")
def lhogez(cpu, rt, base, offset):
    half = cpu.load(u32(R[base] + offset), 2)
    if ones(half) > 8:
        cpu.set_reg(rt, half)
    else:
        cpu.set_reg(31, cpu.pc + 4)
