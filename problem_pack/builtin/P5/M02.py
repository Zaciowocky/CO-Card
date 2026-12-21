# P5-M02 bwin：以 rt 最低五位作为起始位号，从 rs 逻辑右移后取低字节，符号扩展写 rd。超过最高位的位置补零。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bwin rd, rs, rt", "000000 rs rt rd 00000 111001")
def bwin(cpu, rd, rs, rt):
    cpu.set_reg(rd, sext((R[rs] >> (R[rt] & 31)) & 255, 8))
