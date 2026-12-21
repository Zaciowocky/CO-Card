# P6-M02 bmax：分别统计 rs 四个字节中 1 的个数，选择计数最大的字节并符号扩展写入 rd。并列时，rt 为偶数选较低字节，rt 为奇数选较高字节。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bmax rd, rs, rt", "000000 rs rt rd 00000 110001")
def bmax(cpu, rd, rs, rt):
    a = R[rs]
    best = -1
    pick = 0
    for i in range(4):
        v = (a >> (8 * i)) & 255
        c = ones(v)
        if c > best or (c == best and R[rt] & 1):
            best = c
            pick = v
    cpu.set_reg(rd, sext(pick, 8))
