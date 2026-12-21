# P6-M14 lwcmp：清除有效地址最低两位，读出整字。按无符号数比较读数与旧 rt。读数严格大于旧 rt 时向 rt 写入读数，否则向 base 写入读数。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwcmp rt, offset(base)", "110110 base rt offset16")
def lwcmp(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    cpu.set_reg(rt if full > R[rt] else base, full)
