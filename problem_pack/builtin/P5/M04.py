# P5-M04 bopz：有符号数学和严格小于零时执行槽并相对跳转，否则清槽顺序继续。不写寄存器。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bopz rs, rt, label", "110001 rs rt offset16")
def bopz(cpu, rs, rt, label):
    if signed(R[rs]) + signed(R[rt]) < 0:
        cpu.jump(label)
    else:
        cpu.annul()
