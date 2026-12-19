import com.cburch.logisim.circuit.Circuit;
import com.cburch.logisim.circuit.CircuitState;
import com.cburch.logisim.comp.Component;
import com.cburch.logisim.data.Value;
import com.cburch.logisim.file.Loader;
import com.cburch.logisim.file.LogisimFile;
import com.cburch.logisim.instance.StdAttr;
import com.cburch.logisim.proj.Project;
import com.cburch.logisim.std.wiring.Clock;
import com.cburch.logisim.std.wiring.Pin;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * P0 Logisim 评测驱动：按脚本给顶层输入引脚赋值、推进时钟、打印输出引脚。
 * 用法：P0Runner 电路.circ 顶层电路名(可用逗号给多个候选，"-" 表示文件的主电路) 脚本文件
 * 脚本命令：
 *   info                 打印所有顶层引脚（方向、位宽）
 *   set 名字 十六进制值     设置输入引脚并传播
 *   edge 名字            输入引脚 0→1（时钟上升沿）
 *   low 名字             输入引脚置 0
 *   tick                 内置 Clock 推进到下一个上升沿
 *   print 名字...         打印这些引脚的值（十六进制，未知位为 x）
 */
public class P0Runner {
    static CircuitState state;
    static Map<String, Component> pins = new LinkedHashMap<>();
    static Component clock;

    static String label(Component c) {
        return c.getAttributeSet().containsAttribute(StdAttr.LABEL) ? c.getAttributeSet().getValue(StdAttr.LABEL) : "";
    }

    static void settle() throws IOException {
        state.getPropagator().propagate();
        if (state.getPropagator().isOscillating()) throw new IOException("OSCILLATING 组合逻辑振荡（存在没有寄存器隔开的反馈回路）");
    }

    static void set(String name, int v) throws IOException {
        Component c = pins.get(name);
        if (c == null) throw new IOException("NOPIN " + name);
        Pin.FACTORY.setValue(state.getInstanceState(c), Value.createKnown(c.getEnd(0).getWidth(), v));
        state.markComponentAsDirty(c);
        settle();
    }

    static String show(Value v) {
        if (v.isFullyDefined()) return Integer.toHexString(v.toIntValue());
        return "x";
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        LogisimFile file;
        try {
            file = new Loader(null).openLogisimFile(new File(args[0]));
        } catch (Throwable t) {
            out.println("ERROR 无法打开电路文件：" + t);
            return;
        }
        Circuit top = null;
        List<String> names = new ArrayList<>();
        for (Circuit c : file.getCircuits()) names.add(c.getName());
        if (!args[1].equals("-")) {
            for (String want : args[1].split(",")) {
                for (Circuit c : file.getCircuits()) if (c.getName().equals(want)) { top = c; break; }
                if (top != null) break;
                for (Circuit c : file.getCircuits()) if (c.getName().equalsIgnoreCase(want)) { top = c; break; }
                if (top != null) break;
            }
        }
        if (top == null) top = file.getMainCircuit();
        out.println("TOP " + top.getName() + " ALL " + String.join(",", names));
        Project project = new Project(file);
        for (Component c : top.getNonWires()) {
            if (c.getFactory() instanceof Pin) pins.put(label(c), c);
            if (c.getFactory() instanceof Clock) clock = c;
        }
        state = new CircuitState(project, top);
        // 所有输入先置 0
        for (Component c : pins.values())
            if (c.getEnd(0).isOutput()) {
                Pin.FACTORY.setValue(state.getInstanceState(c), Value.createKnown(c.getEnd(0).getWidth(), 0));
                state.markComponentAsDirty(c);
            }
        try {
            settle();
            BufferedReader in = new BufferedReader(new InputStreamReader(new FileInputStream(args[2]), StandardCharsets.UTF_8));
            String line;
            while ((line = in.readLine()) != null) {
                String[] t = line.trim().split("\\s+");
                if (t.length == 0 || t[0].isEmpty()) continue;
                switch (t[0]) {
                    case "info":
                        for (Map.Entry<String, Component> e : pins.entrySet())
                            out.println("PIN " + (e.getValue().getEnd(0).isOutput() ? "in " : "out ") + e.getKey() + " " + e.getValue().getEnd(0).getWidth().getWidth());
                        out.println("CLOCK " + (clock != null));
                        break;
                    case "set": set(t[1], (int) Long.parseLong(t[2], 16)); break;
                    case "low": set(t[1], 0); break;
                    case "edge": set(t[1], 0); set(t[1], 1); break;
                    case "tick": {
                        if (clock == null) throw new IOException("NOCLOCK 电路里没有内置 Clock");
                        Value prev = state.getValue(clock.getLocation());
                        int n = 0;
                        while (true) {
                            if (++n > 10000) throw new IOException("时钟一直没有上升沿");
                            state.getPropagator().tick();
                            settle();
                            Value now = state.getValue(clock.getLocation());
                            if (prev.equals(Value.FALSE) && now.equals(Value.TRUE)) break;
                            prev = now;
                        }
                        break;
                    }
                    case "print": {
                        StringBuilder b = new StringBuilder("OUT");
                        for (int i = 1; i < t.length; i++) {
                            Component c = pins.get(t[i]);
                            if (c == null) throw new IOException("NOPIN " + t[i]);
                            b.append(' ').append(show(state.getValue(c.getLocation())));
                        }
                        out.println(b);
                        break;
                    }
                    default: throw new IOException("未知命令 " + t[0]);
                }
            }
            out.println("END");
        } catch (IOException e) {
            out.println("ERROR " + e.getMessage());
        }
        System.exit(0);
    }
}
