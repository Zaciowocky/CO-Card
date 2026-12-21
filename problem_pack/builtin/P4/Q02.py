# P4-Q02 cptl：总是分支，条件选择链接目标
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("cptl rs, rt, label", "110000 rs rt offset16")
def cptl(cpu, rs, rt, label):
    c = False
    for i in range(13):
        if ((R[rs] >> i) & 63) == 63:
            c = True
    if c:
        cpu.link(rt)
    else:
        cpu.link(31)
    cpu.jump(label)
