# P4-CABC cabc：交叉字节异或后，按两半零的个数相等与否决定分支或写回 rt。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("cabc rs, rt, label", "111100 rs rt offset16")
def cabc(cpu, rs, rt, label):
    a = R[rs]
    b = R[rt]
    first = (((a >> 16) & 255) << 24) | ((b & 255) << 16) | (((a >> 24) & 255) << 8) | ((b >> 8) & 255)
    second = ((b & 255) << 24) | (((a >> 16) & 255) << 16) | (((b >> 24) & 255) << 8) | ((a >> 8) & 255)
    v = first ^ second
    if ones(v >> 16) == ones(v & 0xffff):
        cpu.jump(label)
    else:
        cpu.set_reg(rt, v)
