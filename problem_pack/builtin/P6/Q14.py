# P6-Q14 lwm：计算有效地址后清除最低两位，读出包含该地址的整字。用读出的字减去旧 rt 的值，取差的最低五位作为目的寄存器编号，再把读出的原始字写入该寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwm rt, offset(base)", "110101 base rt offset16")
def lwm(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    cpu.set_reg((full - R[rt]) & 31, full)
