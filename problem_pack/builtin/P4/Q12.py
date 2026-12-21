# P4-Q12 swrr：按地址低位旋转后存储完整字
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("swrr rt, offset(base)", "110111 base rt offset16")
def swrr(cpu, rt, base, offset):
    ea = u32(R[base] + offset)
    s = 8 * (ea & 3)
    v = R[rt]
    cpu.store(ea & 0xfffffffc, 4, (v >> s) | (v << (32 - s)))
