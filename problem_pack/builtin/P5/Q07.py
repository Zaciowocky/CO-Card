# P5-Q07 swc：rt 为奇数时将 rs 循环左移，为偶数时循环右移。移位量只取 rt 最低五位，结果写 rd。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("swc rd, rs, rt", "000000 rs rt rd 00000 110010")
def swc(cpu, rd, rs, rt):
    a = R[rs]
    s = R[rt] & 31
    if s == 0:
        v = a
    elif R[rt] & 1:
        v = (a << s) | (a >> (32 - s))
    else:
        v = (a >> s) | (a << (32 - s))
    cpu.set_reg(rd, v)
