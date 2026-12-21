# P5-Q24 bloc：rs 的前导一数严格大于 rt 最低六位时相对跳转，否则顺序继续。两条路径均链接到 $31 并执行槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bloc rs, rt, label", "010001 rs rt offset16")
def bloc(cpu, rs, rt, label):
    cpu.link(31)
    if clz(u32(~R[rs])) > (R[rt] & 63):
        cpu.jump(label)
