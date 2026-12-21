# P6-Q26 bel：逐对比较 rs 和 rt 的对应字节。恰好一对相等时，执行延迟槽后跳到 PC 相对目标，把 PC+8 写入 rs 命中字节低五位指定的寄存器。其余情况取消延迟槽，不链接，继续执行 PC+8。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bel rs, rt, label", "111010 rs rt offset16")
def bel(cpu, rs, rt, label):
    x = R[rs] ^ R[rt]
    n = 0
    k = 0
    for i in range(4):
        if (x >> (8 * i)) & 255 == 0:
            n += 1
            k = i
    if n == 1:
        cpu.link((R[rs] >> (8 * k)) & 31)
        cpu.jump(label)
    else:
        cpu.annul()
