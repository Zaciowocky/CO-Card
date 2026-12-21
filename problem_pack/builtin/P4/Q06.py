# P4-Q06 sgray：分组格雷码条件字节存储
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("sgray rt, offset(base)", "110011 base rt offset16")
def sgray(cpu, rt, base, offset):
    ea = u32(R[base] + offset)
    k = ea & 3
    m = cpu.load(ea, 1)
    g = R[rt] ^ ((R[rt] >> 1) & 0x55555555)
    hit = False
    for j in range(4):
        if ((g >> (8 * j)) & 255) == m:
            hit = True
    if hit:
        cpu.store(ea, 1, (g >> (8 * k)) & 255)
    else:
        cpu.store(ea, 1, 0xff)
