# P5-Q14 bsveall：按有符号数选两个输入的较小值。较小值为偶数时执行槽并相对跳转，否则清槽顺序继续；两种情况都链接。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bsveall rs, rt, label", "111001 rs rt offset16")
def bsveall(cpu, rs, rt, label):
    cpu.link(31)
    if min(signed(R[rs]), signed(R[rt])) % 2 == 0:
        cpu.jump(label)
    else:
        cpu.annul()
