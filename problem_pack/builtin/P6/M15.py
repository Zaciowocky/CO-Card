# P6-M15 lwprime：清除有效地址最低两位，读出整字。读数与旧 rt 按位异或，取最低五位，寻找不大于它的最大质数作为目的寄存器编号，写入原始读数。最低五位为 0 或 1 时目的为 0。
# 内置题参考语义的出题写法版本，只用来生成课程 MARS 的 .class；已和该题原评测的期望逐个测试点核对一致。
@instr("lwprime rt, offset(base)", "110111 base rt offset16")
def lwprime(cpu, rt, base, offset):
    full = cpu.load(u32(R[base] + offset) & 0xfffffffc, 4)
    x = (full ^ R[rt]) & 31
    p = 0
    for q in range(2, x + 1):
        prime = True
        for t in range(2, q):
            if q % t == 0:
                prime = False
        if prime:
            p = q
    cpu.set_reg(p, full)
