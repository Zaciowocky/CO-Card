# P4-Q04 hmo：按 1 的个数选择寄存器编号
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("hmo rd, rs, rt", "000000 rs rt rd 00000 110001")
def hmo(cpu, rd, rs, rt):
    if ones(R[rs]) > ones(R[rt]):
        cpu.set_reg(rd, rs)
    else:
        cpu.set_reg(rd, rt)
