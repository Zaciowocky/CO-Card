# P6-Q04 bgezalr：无论条件是否成立，都把本条指令地址加 8 写入 rd。若 rs 按有符号数解释大于等于零，延迟槽后跳到旧 rt 的值指定的地址；否则顺序执行。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("bgezalr rd, rs, rt", "000000 rs rt rd 00000 110001")
def bgezalr(cpu, rd, rs, rt):
    cpu.link(rd)
    if signed(R[rs]) >= 0:
        cpu.jump(R[rt])
