# P4-Q07 rlb：低 imm 位按位取反
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("rlb rt, rs, imm", "110100 rs rt imm16")
def rlb(cpu, rt, rs, imm):
    mask = 0xffffffff if imm >= 32 else (1 << imm) - 1
    cpu.set_reg(rt, R[rs] ^ mask)
