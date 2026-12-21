# P6-M13 lwxor：清除有效地址最低两位，读出整字。读数与旧 rt 按位异或，取最低五位作为目的寄存器编号，把原始读数写入该寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwxor rt, offset(base)", "110101 base rt offset16")
def lwxor(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    cpu.set_reg((full ^ R[rt]) & 31, full)
