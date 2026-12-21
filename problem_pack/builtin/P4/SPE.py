# P4-SPE spe：按低 5 位窗口的 1 的个数奇偶，选择位反转或原值写回 rd。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("spe rs, rt, rd", "000000 rs rt rd 00000 101001")
def spe(cpu, rd, rs, rt):
    s = R[rs] & 31
    b = R[rt]
    if s < 25 and ones((b >> s) & 255) % 2 == 0:
        r = 0
        for i in range(32):
            r = r | (((b >> i) & 1) << (31 - i))
        cpu.set_reg(rd, r)
    else:
        cpu.set_reg(rd, b)
