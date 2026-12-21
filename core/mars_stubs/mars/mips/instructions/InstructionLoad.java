package mars.mips.instructions;
public interface InstructionLoad extends SimulationCode {
    String getTemplate();
    String getDescription();
    String getFormatStr();
    String getEncoding();
}
