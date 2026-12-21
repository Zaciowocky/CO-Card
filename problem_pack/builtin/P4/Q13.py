# P4-Q13 bszeal：后导零相等则分支，总是链接
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bszeal rs, rt, label", "111000 rs rt offset16")
def bszeal(cpu, rs, rt, label):
    cpu.link(31)
    if ctz(R[rs]) == ctz(R[rt]):
        cpu.jump(label)
