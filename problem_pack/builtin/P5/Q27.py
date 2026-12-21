# P5-Q27 blezals：总是链接并执行延迟槽。rs 按有符号数解释小于等于零时相对跳转，否则顺序继续。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("blezals rs, label", "010011 rs 00000 offset16")
def blezals(cpu, rs, label):
    cpu.link(31)
    if signed(R[rs]) <= 0:
        cpu.jump(label)
