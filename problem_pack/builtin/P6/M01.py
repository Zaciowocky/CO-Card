# P6-M01 ctz：从最低位 bit0 向高位统计连续的零，遇到第一个 1 停止，计数写入 rd。全零输入写 32。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("ctz rd, rs", "000000 rs 00000 rd 00000 110000")
def ctz_(cpu, rd, rs):
    cpu.set_reg(rd, ctz(R[rs]))
