# P6-Q13 sbc：把 rs 拆成四个字节，按从最低字节到最高字节的顺序排列。统计每个字节中 1 的个数。rt 为奇数时，按计数从小到大排列；rt 为偶数时，从大到小排列。计数相同的字节保持原先顺序。排好后，第一项仍放在结果的最低字节，最后一项放在最高字节，写入 rd。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("sbc rd, rs, rt", "000000 rs rt rd 00000 110111")
def sbc(cpu, rd, rs, rt):
    a = R[rs]
    v0 = a & 255
    v1 = (a >> 8) & 255
    v2 = (a >> 16) & 255
    v3 = (a >> 24) & 255
    up = (R[rt] & 1) == 1
    for k in range(3):
        for j in range(3 - k):
            if j == 0:
                x = v0
                y = v1
            elif j == 1:
                x = v1
                y = v2
            else:
                x = v2
                y = v3
            swap = (ones(x) > ones(y)) if up else (ones(x) < ones(y))
            if swap:
                if j == 0:
                    v0 = y
                    v1 = x
                elif j == 1:
                    v1 = y
                    v2 = x
                else:
                    v2 = y
                    v3 = x
    cpu.set_reg(rd, v0 | (v1 << 8) | (v2 << 16) | (v3 << 24))
