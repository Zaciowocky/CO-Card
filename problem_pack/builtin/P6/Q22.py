# P6-Q22 crt：对每个输入分别执行以下计算：把该 32 位输入循环右移 0 至 31 位，共得到 32 个数，将这些数相加，累加结果始终保留低 32 位。将两个累加值按有符号数比较。rs 的累加值更小写 0xffffffff，更大写 1，相等写 0。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("crt rd, rs, rt", "000000 rs rt rd 00000 111010")
def crt(cpu, rd, rs, rt):
    x = ones(R[rs])
    y = ones(R[rt])
    if x > y:
        cpu.set_reg(rd, 0xffffffff)
    elif x < y:
        cpu.set_reg(rd, 1)
    else:
        cpu.set_reg(rd, 0)
