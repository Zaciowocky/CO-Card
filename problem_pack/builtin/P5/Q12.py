# P5-Q12 lbget：读出有效地址处字节并符号扩展。字节为负时写 base，否则写 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lbget rt, offset(base)", "111000 base rt offset16")
def lbget(cpu, rt, base, offset):
    byte = cpu.load(u32(R[base] + offset), 1)
    if byte & 128:
        cpu.set_reg(base, sext(byte, 8))
    else:
        cpu.set_reg(rt, sext(byte, 8))
