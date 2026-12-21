# P6-Q12 bezal：当 rt 等于零时，跳到旧 rs 指定的地址，并向 31 号寄存器写入本条指令地址加 8；否则不跳转也不链接。两条路径都执行延迟槽。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bezal rs, rt", "000000 rs rt 00000 00000 110110")
def bezal(cpu, rs, rt):
    if R[rt] == 0:
        cpu.link(31)
        cpu.jump(R[rs])
