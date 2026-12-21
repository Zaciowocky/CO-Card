# P5-Q21 cjoc：以 offset 最低三位为起始位号，从 rs 中取向高位的 8 位无符号窗口。窗口大于 21 时向 rt 链接并执行槽、相对跳转；否则不链接且清槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("cjoc rs, rt, label", "111110 rs rt offset16")
def cjoc(cpu, rs, rt, label, imm):
    if ((R[rs] >> (imm & 7)) & 255) > 21:
        cpu.link(rt)
        cpu.jump(label)
    else:
        cpu.annul()
