# P4-Q09 lwrr：加载包含字并按字节循环右移
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwrr rt, offset(base)", "110101 base rt offset16")
def lwrr(cpu, rt, base, offset):
    ea = u32(R[base] + offset)
    s = 8 * (ea & 3)
    d = cpu.load(ea & 0xfffffffc, 4)
    cpu.set_reg(rt, (d >> s) | (d << (32 - s)))
