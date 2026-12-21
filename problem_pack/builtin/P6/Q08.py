# P6-Q08 lhsh：只有有效字节地址为偶数时，才读取该地址开始的 16 位半字，符号扩展到 32 位写入 rt；奇地址不写寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lhsh rt, offset(base)", "110011 base rt offset16")
def lhsh(cpu, rt, base, offset):
    addr = u32(R[base] + offset)
    full = cpu.load(addr & 0xfffffffc, 4)
    half = (full >> (16 * ((addr >> 1) & 1))) & 0xffff
    if addr & 1 == 0:
        cpu.set_reg(rt, sext(half, 16))
