# P6-Q07 clz：从 rs 的最高位 bit31 开始向低位检查，统计遇到第一个 1 之前连续的零位数，结果写入 rd。输入全零时结果为 32。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("clz rd, rs", "000000 rs 00000 rd 00000 110011")
def clz_(cpu, rd, rs):
    cpu.set_reg(rd, clz(R[rs]))
