# P5-Q20 ccc：比较 rs 的前导零数与 rt 的前导一数。前者严格更大时，结果用 rs 高半字、rt 低半字；否则交换半字来源。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("ccc rd, rs, rt", "000000 rs rt rd 00000 110101")
def ccc(cpu, rd, rs, rt):
    a = R[rs]
    b = R[rt]
    if clz(a) > clz(u32(~b)):
        cpu.set_reg(rd, (a & 0xffff0000) | (b & 0xffff))
    else:
        cpu.set_reg(rd, (b & 0xffff0000) | (a & 0xffff))
