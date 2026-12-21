# P6-Q27 lnb：读取有效地址处的整字，以旧 rt 低八位作参考值，选择绝对差最小的字节。并列选编号最小的字节。将选中字节零扩展写入编号 rt+idx 的寄存器。保证 rt 不超过 28。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lnb rt, offset(base)", "111011 base rt offset16")
def lnb(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    t = R[rt] & 255
    best = 999
    idx = 0
    for i in range(4):
        diff = abs(((full >> (8 * i)) & 255) - t)
        if diff < best:
            best = diff
            idx = i
    cpu.set_reg(rt + idx, (full >> (8 * idx)) & 255)
