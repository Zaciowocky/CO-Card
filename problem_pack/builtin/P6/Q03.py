# P6-Q03 lwld：按普通 lw 的方法读出一个字。若读出的数据按无符号数比较大于等于 0x3000，且数据的最低两位均为零，则写入 31 号寄存器；否则写入 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwld rt, offset(base)", "110001 base rt offset16")
def lwld(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    cpu.set_reg(31 if full >= 0x3000 and full & 3 == 0 else rt, full)
