# P6-Q06 lhsb：基址与符号扩展的偏移相加得到字节地址。只有地址为偶数时才读取该地址的一个字节，符号扩展到 32 位写入 rt；奇地址不写寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lhsb rt, offset(base)", "110010 base rt offset16")
def lhsb(cpu, rt, base, offset):
    addr = u32(R[base] + offset)
    byte = cpu.load(addr, 1)
    if addr & 1 == 0:
        cpu.set_reg(rt, sext(byte, 8))
