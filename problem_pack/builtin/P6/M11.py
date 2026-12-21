# P6-M11 shodd：rt 为奇数时，把 rt 的低 16 位写到有效地址指定的半字，只修改相应的两个字节；rt 为偶数时不写内存。本指令不写寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("shodd rt, offset(base)", "110011 base rt offset16")
def shodd(cpu, rt, base, offset):
    if R[rt] & 1:
        cpu.store(u32(R[base] + offset), 2, R[rt])
