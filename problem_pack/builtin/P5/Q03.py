# P5-Q03 lwso：读出整字，与旧 $31 按有符号数求和。没有有符号溢出时写回 $31；溢出时取消本条写回。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwso rt, offset(base)", "110001 base rt offset16")
def lwso(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset), 4)
    total = signed(R[31]) + signed(word)
    if -0x80000000 <= total <= 0x7fffffff:
        cpu.set_reg(31, total)
