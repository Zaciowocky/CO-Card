# P5-Q17 jtl：计算普通相对分支地址和两个寄存器的 32 位和，按无符号地址比较。分支地址严格更小时执行槽并跳到它；否则清槽并跳到寄存器和。总是链接。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("jtl rs, rt, label", "111011 rs rt offset16")
def jtl(cpu, rs, rt, label):
    s = u32(R[rs] + R[rt])
    cpu.link(31)
    if label < s:
        cpu.jump(label)
    else:
        cpu.jump(s)
        cpu.annul()
