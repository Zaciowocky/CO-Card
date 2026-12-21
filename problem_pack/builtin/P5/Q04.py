# P5-Q04 cmco：找出 rs 中最长的一段连续的 1，段长写入 rd，不连接最高位与最低位。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("cmco rd, rs", "000000 rs 00000 rd 00000 110001")
def cmco(cpu, rd, rs):
    best = 0
    run = 0
    for i in range(32):
        if (R[rs] >> i) & 1:
            run += 1
            best = max(best, run)
        else:
            run = 0
    cpu.set_reg(rd, best)
