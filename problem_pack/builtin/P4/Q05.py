# P4-Q05 bnoal：有符号加法不溢出时分支并链接
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bnoal rs, rt, label", "110010 rs rt offset16")
def bnoal(cpu, rs, rt, label):
    s = signed(R[rs]) + signed(R[rt])
    if -0x80000000 <= s <= 0x7fffffff:
        cpu.link(31)
        cpu.jump(label)
