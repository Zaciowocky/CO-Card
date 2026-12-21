# P5-Q23 dsc：只读取 rt。将它左移 imm 的最高五位指定的位数，再与它算术右移 imm 最低五位的结果异或，写入 rs。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("dsc rs, rt, imm", "010000 rs rt imm16")
def dsc(cpu, rs, rt, imm):
    b = R[rt]
    cpu.set_reg(rs, (b << ((imm >> 11) & 31)) ^ (signed(b) >> (imm & 31)))
