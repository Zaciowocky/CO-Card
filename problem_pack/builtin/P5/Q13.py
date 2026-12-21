# P5-Q13 fz：从 rs 最低位向高位查找 0，依次改成 1，最多修改无符号 rt 指定的数量，结果写 rd。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("fz rd, rs, rt", "000000 rs rt rd 00000 110011")
def fz(cpu, rd, rs, rt):
    v = R[rs]
    left = R[rt]
    for i in range(32):
        if not (v >> i) & 1 and left:
            v = v | (1 << i)
            left -= 1
    cpu.set_reg(rd, v)
