# P5-M01 pcxor：统计两个输入异或后 1 的个数，写 rd。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("pcxor rd, rs, rt", "000000 rs rt rd 00000 111000")
def pcxor(cpu, rd, rs, rt):
    cpu.set_reg(rd, ones(R[rs] ^ R[rt]))
