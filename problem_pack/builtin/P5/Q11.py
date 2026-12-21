# P5-Q11 addei：立即数高 16 位固定补 1，与 rs 作有符号加法。没有有符号溢出则写和的低 32 位；有溢出则写扩展后的立即数。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("addei rt, rs, imm", "110111 rs rt imm16")
def addei(cpu, rt, rs, imm):
    ext = 0xffff0000 | imm
    total = signed(R[rs]) + signed(ext)
    if -0x80000000 <= total <= 0x7fffffff:
        cpu.set_reg(rt, total)
    else:
        cpu.set_reg(rt, ext)
