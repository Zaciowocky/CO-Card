# P6-M12 lhneg：读取一个半字并符号扩展。半字为负数时写入 31 号寄存器，否则写入 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lhneg rt, offset(base)", "110100 base rt offset16")
def lhneg(cpu, rt, base, offset):
    addr = u32(R[base] + offset)
    full = cpu.load(addr & 0xfffffffc, 4)
    half = (full >> (16 * ((addr >> 1) & 1))) & 0xffff
    cpu.set_reg(31 if half & 0x8000 else rt, sext(half, 16))
