# P4-Q01 eam：有符号取模与条件扩展
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("eam rd, rs, rt", "000000 rs rt rd 00000 110000")
def eam(cpu, rd, rs, rt):
    t = signed(R[rs] & 0xffff, 16) % 17
    if (R[rt] >> 31) & 1:
        cpu.set_reg(rd, t)
    else:
        cpu.set_reg(rd, 0xffff0000 | t)
