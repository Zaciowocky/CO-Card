# P5-Q05 blezalc：rs 按有符号数解释小于等于零时，相对跳转并链接到 $31；否则不链接。两条路径都执行延迟槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("blezalc rs, label", "110010 rs 00000 offset16")
def blezalc(cpu, rs, label):
    if signed(R[rs]) <= 0:
        cpu.link(31)
        cpu.jump(label)
