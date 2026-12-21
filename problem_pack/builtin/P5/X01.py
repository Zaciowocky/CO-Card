# P5-X01 blztal：有符号 rs 为负时相对跳转并链接，否则不链接。位移为有符号 offset 乘以 2 的 2+k 次幂，k 取旧 rt 最低两位。槽总执行。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("blztal rs, rt, label", "100111 rs rt offset16")
def blztal(cpu, rs, rt, offset):
    if signed(R[rs]) < 0:
        cpu.link(31)
        cpu.jump(cpu.pc + 4 + (offset << (2 + (R[rt] & 3))))
