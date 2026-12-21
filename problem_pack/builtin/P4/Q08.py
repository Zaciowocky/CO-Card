# P4-Q08 bnezalc：非零时分支并链接
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bnezalc rs, label", "000001 rs 10011 offset16")
def bnezalc(cpu, rs, label):
    if R[rs] != 0:
        cpu.link(31)
        cpu.jump(label)
