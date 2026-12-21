package mars;
public class ProcessingException extends Exception {
    public ProcessingException(ProgramStatement statement, String message) { }
    public ProcessingException(ProgramStatement statement, mars.mips.hardware.AddressErrorException e) { }
}
