# P6-M04 bparal：将 rs 与 rt 按位异或。异或结果中 1 的个数为偶数时，执行 PC 相对跳转并链接到 31 号寄存器；为奇数时不跳转、不链接。两条路径均执行延迟槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bparal rs, rt, label", "110000 rs rt offset16")
def bparal(cpu, rs, rt, label):
    if ones(R[rs] ^ R[rt]) % 2 == 0:
        cpu.link(31)
        cpu.jump(label)
