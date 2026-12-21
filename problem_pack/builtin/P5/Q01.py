# P5-Q01 cco：统计 rs 与 rt 按位与后结果中 1 的个数，零扩展写入 rd。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("cco rd, rs, rt", "000000 rs rt rd 00000 110000")
def cco(cpu, rd, rs, rt):
    cpu.set_reg(rd, ones(R[rs] & R[rt]))
