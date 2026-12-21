# P6-Q10 lhonez：读出一个半字，统计其中 1 的个数。严格大于 8 时，把该半字符号扩展后写入 rt；否则把本条指令地址加 4 写入 31 号寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lhonez rt, offset(base)", "110100 base rt offset16")
def lhonez(cpu, rt, base, offset):
    addr = u32(R[base] + offset)
    full = cpu.load(addr & 0xfffffffc, 4)
    half = (full >> (16 * ((addr >> 1) & 1))) & 0xffff
    if ones(half) > 8:
        cpu.set_reg(rt, sext(half, 16))
    else:
        cpu.set_reg(31, cpu.pc + 4)
