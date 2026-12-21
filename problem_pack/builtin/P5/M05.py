# P5-M05 bmeqal：比较两个输入低半字的无符号值。rs 小于等于 rt 时相对跳转并链接，否则不链接。槽总执行。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bmeqal rs, rt, label", "110010 rs rt offset16")
def bmeqal(cpu, rs, rt, label):
    if (R[rs] & 0xffff) <= (R[rt] & 0xffff):
        cpu.link(31)
        cpu.jump(label)
