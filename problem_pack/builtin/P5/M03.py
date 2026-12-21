# P5-M03 sathi：rs 加符号扩展立即数。有符号数学和超范围时写该方向的边界，否则写和。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("sathi rt, rs, imm", "110000 rs rt imm16")
def sathi(cpu, rt, rs, simm):
    cpu.set_reg(rt, min(0x7fffffff, max(-0x80000000, signed(R[rs]) + simm)))
