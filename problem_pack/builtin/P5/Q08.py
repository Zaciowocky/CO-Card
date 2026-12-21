# P5-Q08 bonall：总是链接到 $31。两个有符号输入的数学和为零时，执行延迟槽并相对跳转；否则清槽并顺序继续。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bonall rs, rt, label", "110100 rs rt offset16")
def bonall(cpu, rs, rt, label):
    cpu.link(31)
    if signed(R[rs]) + signed(R[rt]) == 0:
        cpu.jump(label)
    else:
        cpu.annul()
