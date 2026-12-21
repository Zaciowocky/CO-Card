# P5-Q15 lwrev：读出整字，最低四位作为目的号，向该寄存器写入指令 rt 字段中直接编码的 5 位数 n。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwrev rt, offset(base)", "111010 base rt offset16")
def lwrev(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset), 4)
    cpu.set_reg(word & 15, rt)
