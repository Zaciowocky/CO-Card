# P6-M03 bgezalx：rs 按有符号数解释大于等于零时，延迟槽后跳到旧 rt 指定的地址，同时链接到 31 号寄存器；否则顺序执行且不链接。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bgezalx rs, rt", "000000 rs rt 00000 00000 110010")
def bgezalx(cpu, rs, rt):
    if signed(R[rs]) >= 0:
        cpu.link(31)
        cpu.jump(R[rt])
