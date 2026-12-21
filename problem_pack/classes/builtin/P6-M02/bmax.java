import java.math.BigInteger;
import mars.Globals;
import mars.ProcessingException;
import mars.ProgramStatement;
import mars.mips.hardware.AddressErrorException;
import mars.mips.hardware.RegisterFile;
import mars.mips.instructions.InstructionLoad;
import mars.simulator.DelayedBranch;

/**
 * bmax：由 CO Card 根据题目的参考语义自动生成。
 * 在课程 MARS 里用 Settings → Load Instruction 选择本文件（命令行：java -jar Mars.jar cl bmax ...）。
 */
public class bmax implements InstructionLoad {
    public String getTemplate() { return "bmax $t1,$t2,$t3"; }
    public String getDescription() { return "P6-M02 bmax\uff1a\u5206\u522b\u7edf\u8ba1 rs \u56db\u4e2a\u5b57\u8282\u4e2d 1 \u7684\u4e2a\u6570\uff0c\u9009\u62e9\u8ba1\u6570\u6700\u5927\u7684\u5b57\u8282\u5e76\u7b26\u53f7\u6269\u5c55\u5199\u5165 rd\u3002\u5e76\u5217\u65f6\uff0crt \u4e3a\u5076\u6570\u9009\u8f83\u4f4e\u5b57\u8282\uff0crt \u4e3a\u5947\u6570\u9009\u8f83\u9ad8\u5b57\u8282\u3002"; }
    public String getFormatStr() { return "R"; }
    public String getEncoding() { return "000000 sssss ttttt fffff 00000 110001"; }

    public void simulate(ProgramStatement statement) throws ProcessingException {
        stmt = statement;
        thisPc = RegisterFile.getProgramCounter() - 4;
        nReg = 0; nStore = 0; hiloSet = false; jumpSet = false; annul = false; loopGuard = 0;
        int[] op = statement.getOperands();
        BigInteger v_rd = V(op[0]);
        BigInteger v_rs = V(op[1]);
        BigInteger v_rt = V(op[2]);
        run(
v_rd, v_rs, v_rt);
        commit();
    }

    private void run(BigInteger v_rd, BigInteger v_rs, BigInteger v_rt) throws ProcessingException {
        BigInteger v_a = ZERO;
        BigInteger v_best = ZERO;
        BigInteger v_pick = ZERO;
        BigInteger v_i = ZERO;
        BigInteger v_v = ZERO;
        BigInteger v_c = ZERO;
        v_a = reg(v_rs);
        v_best = ONE.negate();
        v_pick = ZERO;
        BigInteger stop1 = V(4L), step1 = ONE;
        if (step1.signum() == 0) throw fail("range() 的步长不能为 0");
        for (BigInteger i1 = ZERO; inRange(i1, stop1, step1); i1 = i1.add(step1)) {
            v_i = i1;
            v_v = and(shr(v_a, mul(V(8L), v_i)), V(255L));
            v_c = onesOf(v_v);
            if (t(b(t(b(v_c.compareTo(v_best) > 0)) || t(b(t(b(v_c.compareTo(v_best) == 0)) && t(and(reg(v_rt), ONE))))))) {
                v_best = v_c;
                v_pick = v_v;
            }
        }
        setReg(v_rd, sextOf(v_pick, V(8L)));
    }



    // ======================== 以下是 CO Card 生成的运行时，照抄 Python 的整数语义 ========================
    private static final BigInteger ZERO = BigInteger.ZERO, ONE = BigInteger.ONE;
    private static final BigInteger M32 = BigInteger.ONE.shiftLeft(32).subtract(BigInteger.ONE);

    private ProgramStatement stmt;
    private int thisPc;
    private int[] wReg = new int[64];
    private int[] wVal = new int[64];
    private int nReg;
    private int[] sAddr = new int[64];
    private int[] sSize = new int[64];
    private int[] sVal = new int[64];
    private int nStore;
    private boolean hiloSet, jumpSet, annul;
    private int newHi, newLo, jumpTarget;
    private long loopGuard;

    private static BigInteger V(long x) { return BigInteger.valueOf(x); }
    private static BigInteger u(int x) { return BigInteger.valueOf(x & 0xffffffffL); }
    private static boolean t(BigInteger x) { return x.signum() != 0; }
    private static BigInteger b(boolean x) { return x ? ONE : ZERO; }
    private static int i32(BigInteger x) { return (int) x.and(M32).longValue(); }
    private static int small(BigInteger x) {
        if (x.bitLength() > 31) throw new IllegalArgumentException("数值过大：" + x);
        return x.intValue();
    }

    private ProcessingException fail(String message) { return new ProcessingException(stmt, message); }

    private static BigInteger add(BigInteger a, BigInteger b) { return a.add(b); }
    private static BigInteger sub(BigInteger a, BigInteger b) { return a.subtract(b); }
    private static BigInteger mul(BigInteger a, BigInteger b) { return a.multiply(b); }
    private static BigInteger and(BigInteger a, BigInteger b) { return a.and(b); }
    private static BigInteger or(BigInteger a, BigInteger b) { return a.or(b); }
    private static BigInteger xor(BigInteger a, BigInteger b) { return a.xor(b); }
    private static BigInteger shl(BigInteger a, BigInteger n) { return a.shiftLeft(small(n)); }
    private static BigInteger shr(BigInteger a, BigInteger n) { return a.shiftRight(small(n)); }
    private static BigInteger pow(BigInteger a, BigInteger n) { return a.pow(small(n)); }
    private BigInteger fdiv(BigInteger a, BigInteger b) throws ProcessingException {
        if (b.signum() == 0) throw fail("除数为 0");
        BigInteger[] qr = a.divideAndRemainder(b);
        if (qr[1].signum() != 0 && qr[1].signum() != b.signum()) return qr[0].subtract(ONE);
        return qr[0];
    }
    private BigInteger fmod(BigInteger a, BigInteger b) throws ProcessingException { return a.subtract(fdiv(a, b).multiply(b)); }
    private static boolean inRange(BigInteger i, BigInteger stop, BigInteger step) {
        return step.signum() > 0 ? i.compareTo(stop) < 0 : i.compareTo(stop) > 0;
    }

    private static BigInteger u32Of(BigInteger x) { return x.and(M32); }
    private static BigInteger signedOf(BigInteger x, BigInteger bits) {
        int n = small(bits);
        BigInteger m = ONE.shiftLeft(n).subtract(ONE);
        BigInteger v = x.and(m);
        return v.testBit(n - 1) ? v.subtract(ONE.shiftLeft(n)) : v;
    }
    private static BigInteger onesOf(BigInteger x) { return V(x.and(M32).bitCount()); }
    private static BigInteger clzOf(BigInteger x) { return V(32 - x.and(M32).bitLength()); }
    private static BigInteger ctzOf(BigInteger x) {
        BigInteger v = x.and(M32);
        return v.signum() == 0 ? V(32) : V(v.getLowestSetBit());
    }
    private static BigInteger absOf(BigInteger x) { return x.abs(); }
    private static BigInteger bitLength(BigInteger x) { return V(x.bitLength()); }
    private static BigInteger bitsOf(BigInteger x, BigInteger hi, BigInteger lo) {
        int h = small(hi), l = small(lo);
        return x.shiftRight(l).and(ONE.shiftLeft(h - l + 1).subtract(ONE));
    }
    private static BigInteger sextOf(BigInteger x, BigInteger width) { return signedOf(x, width).and(M32); }
    private static BigInteger zextOf(BigInteger x, BigInteger width) { return x.and(ONE.shiftLeft(small(width)).subtract(ONE)); }
    private static BigInteger catOf(BigInteger[] parts) {
        BigInteger v = ZERO;
        for (int i = 0; i < parts.length; i += 2) {
            int w = small(parts[i + 1]);
            v = v.shiftLeft(w).or(parts[i].and(ONE.shiftLeft(w).subtract(ONE)));
        }
        return v.and(M32);
    }
    private static BigInteger minOf(BigInteger[] xs) { BigInteger m = xs[0]; for (BigInteger x : xs) if (x.compareTo(m) < 0) m = x; return m; }
    private static BigInteger maxOf(BigInteger[] xs) { BigInteger m = xs[0]; for (BigInteger x : xs) if (x.compareTo(m) > 0) m = x; return m; }

    // ---- 读：寄存器读到的是这条指令执行前的值（写入都缓存到最后）
    private static BigInteger reg(BigInteger index) { return u(RegisterFile.getValue(index.and(V(31)).intValue())); }
    private static BigInteger hiValue() { return u(RegisterFile.getValue(33)); }
    private static BigInteger loValue() { return u(RegisterFile.getValue(34)); }
    private BigInteger load(BigInteger addr, BigInteger size, boolean sign) throws ProcessingException {
        int a = i32(addr), n = small(size);
        long v;
        try {
            if (n == 4) v = Globals.memory.getWord(a) & 0xffffffffL;
            else if (n == 2) v = Globals.memory.getHalf(a) & 0xffffL;
            else if (n == 1) v = Globals.memory.getByte(a) & 0xffL;
            else throw fail("cpu.load 的宽度只能是 1、2、4");
        } catch (AddressErrorException e) {
            throw new ProcessingException(stmt, e);
        }
        if (sign && n < 4 && ((v >> (8 * n - 1)) & 1) == 1) v = (v - (1L << (8 * n))) & 0xffffffffL;
        return V(v);
    }

    // ---- 写：先缓存
    private void setReg(BigInteger index, BigInteger value) {
        wReg[nReg] = index.and(V(31)).intValue();
        wVal[nReg] = i32(value);
        nReg++;
    }
    private void setHiLo(BigInteger hi, BigInteger lo) { hiloSet = true; newHi = i32(hi); newLo = i32(lo); }
    private void store(BigInteger addr, BigInteger size, BigInteger value) throws ProcessingException {
        int n = small(size);
        if (n != 1 && n != 2 && n != 4) throw fail("cpu.store 的宽度只能是 1、2、4");
        sAddr[nStore] = i32(addr); sSize[nStore] = n; sVal[nStore] = i32(value); nStore++;
    }
    private void jump(BigInteger target) { jumpSet = true; jumpTarget = i32(target); }
    private void link(BigInteger index) {
        boolean delayed = Globals.getSettings().getDelayedBranchingEnabled();
        setReg(index, u(thisPc + (delayed ? 8 : 4)));
    }

    // ---- 指令结束：按 CO Card 的顺序生效（先写内存，再写 HI/LO，最后写寄存器；然后处理跳转）
    private void commit() throws ProcessingException {
        try {
            for (int i = 0; i < nStore; i++) {
                if (sSize[i] == 4) Globals.memory.setWord(sAddr[i], sVal[i]);
                else if (sSize[i] == 2) Globals.memory.setHalf(sAddr[i], sVal[i] & 0xffff);
                else Globals.memory.setByte(sAddr[i], sVal[i] & 0xff);
            }
        } catch (AddressErrorException e) {
            throw new ProcessingException(stmt, e);
        }
        if (hiloSet) {
            RegisterFile.updateRegister(33, newHi);
            RegisterFile.updateRegister(34, newLo);
        }
        for (int i = 0; i < nReg; i++) RegisterFile.updateRegister(wReg[i], wVal[i]);
        boolean delayed = Globals.getSettings().getDelayedBranchingEnabled();
        if (jumpSet) {
            if (delayed && !annul) DelayedBranch.register(jumpTarget);
            else RegisterFile.setProgramCounter(jumpTarget);
        } else if (annul && delayed) {
            RegisterFile.setProgramCounter(thisPc + 8);       // 作废延迟槽：直接跳过下一条
        }
    }
}
