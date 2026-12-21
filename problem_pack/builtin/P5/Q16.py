# P5-Q16 xe：只保留 rt 的偶数位，再与 rs 按位异或，写入 rd。最低位 bit0 是偶数位。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("xe rd, rs, rt", "000000 rs rt rd 00000 110100")
def xe(cpu, rd, rs, rt):
    cpu.set_reg(rd, R[rs] ^ (R[rt] & 0x55555555))
