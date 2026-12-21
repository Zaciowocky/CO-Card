# P5-Q26 taddu：两个输入相加，结果保留低 32 位写 rd，不产生溢出异常。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("taddu rd, rs, rt", "000000 rs rt rd 00000 110110")
def taddu(cpu, rd, rs, rt):
    cpu.set_reg(rd, R[rs] + R[rt])
