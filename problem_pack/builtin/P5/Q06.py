# P5-Q06 lrm：读出整字，最低五位作为目的寄存器编号，把旧 rt 的值写入该寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lrm rt, offset(base)", "110011 base rt offset16")
def lrm(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset), 4)
    cpu.set_reg(word & 31, R[rt])
