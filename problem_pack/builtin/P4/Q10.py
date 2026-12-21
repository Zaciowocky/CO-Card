# P4-Q10 bsoal：1 的个数为奇数时分支并链接
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bsoal rs, label", "110110 rs 00000 offset16")
def bsoal(cpu, rs, label):
    if ones(R[rs]) % 2 == 1:
        cpu.link(31)
        cpu.jump(label)
