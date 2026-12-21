# P4-LHBOC lhboc：按内存字两半 1 的个数选择低/高半字符号扩展写回 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lhboc rt, offset(base)", "101101 base rt offset16")
def lhboc(cpu, rt, base, offset):
    w = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    lo = w & 0xffff
    hi = w >> 16
    cpu.set_reg(rt, sext(lo if ones(lo) >= ones(hi) else hi, 16))
