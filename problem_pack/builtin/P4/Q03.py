# P4-Q03 olw：满足 0*1* 位模式时加载
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("olw rt, offset(base)", "110001 base rt offset16")
def olw(cpu, rt, base, offset):
    v = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    if v & u32(v + 1) == 0:
        cpu.set_reg(rt, v)
