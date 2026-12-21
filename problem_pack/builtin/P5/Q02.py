# P5-Q02 bgezall：总是链接到 $31。rs 按有符号数解释大于等于零时执行延迟槽并相对跳转；否则清空延迟槽，从本条地址加 8 继续。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bgezall rs, label", "110000 rs 00000 offset16")
def bgezall(cpu, rs, label):
    cpu.link(31)
    if signed(R[rs]) >= 0:
        cpu.jump(label)
    else:
        cpu.annul()
