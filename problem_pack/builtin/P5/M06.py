# P5-M06 joddal：总是链接。rs 为奇数时执行槽并相对跳转；为偶数时清槽，跳到旧 rt 加 rs 的 bit3、bit2 对应地址增量。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("joddal rs, rt, label", "110011 rs rt offset16")
def joddal(cpu, rs, rt, label):
    cpu.link(31)
    if R[rs] & 1:
        cpu.jump(label)
    else:
        cpu.jump(R[rt] + (R[rs] & 12))
        cpu.annul()
