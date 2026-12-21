// Headless Ghidra post-script for one Windows CE module (SH-4).
// args: OUT TARGETS blocks... ; block = PATH@HEXADDR (first is the program file, already imported),
//       pdata=PATH, labels=PATH ("hexaddr name" per line), TARGETS = ALL or comma list of VAs
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.symbol.*;
import ghidra.app.cmd.disassemble.DisassembleCommand;
import java.io.*;
import java.nio.file.*;
import java.nio.*;
import java.util.*;

public class CeModDecomp extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        String outFile = a[0], targets = a[1];
        Memory mem = currentProgram.getMemory();
        AddressSpace sp = currentProgram.getAddressFactory().getDefaultAddressSpace();
        for (MemoryBlock mb : mem.getBlocks()) { mb.setWrite(false); mb.setExecute(true); }
        String pdata = null, labels = null;
        for (int i = 2; i < a.length; i++) {
            if (a[i].startsWith("pdata=")) { pdata = a[i].substring(6); continue; }
            if (a[i].startsWith("labels=")) { labels = a[i].substring(7); continue; }
            int at = a[i].lastIndexOf('@');
            String path = a[i].substring(0, at);
            long base = Long.decode(a[i].substring(at + 1));
            Address ad = sp.getAddress(base);
            if (mem.getBlock(ad) != null) continue;
            byte[] d = Files.readAllBytes(Paths.get(path));
            MemoryBlock b = mem.createInitializedBlock("b" + Long.toHexString(base), ad, d.length, (byte)0, monitor, false);
            mem.setBytes(ad, d);
            b.setRead(true); b.setWrite(true); b.setExecute(false);
        }
        SymbolTable st = currentProgram.getSymbolTable();
        if (labels != null) {
            for (String line : Files.readAllLines(Paths.get(labels))) {
                String[] p = line.trim().split("\\s+");
                if (p.length < 2) continue;
                Address ad = sp.getAddress(Long.decode(p[0]));
                if (mem.getBlock(ad) == null) continue;
                try { st.createLabel(ad, p[1].replaceAll("[^A-Za-z0-9_]", "_"), SourceType.USER_DEFINED); } catch (Exception e) {}
            }
        }
        int made = 0;
        if (pdata != null) {
            byte[] p = Files.readAllBytes(Paths.get(pdata));
            ByteBuffer bb = ByteBuffer.wrap(p).order(ByteOrder.LITTLE_ENDIAN);
            for (int i = 0; i + 8 <= p.length; i += 8) {
                long beg = bb.getInt(i) & 0xffffffffL;
                Address ad = sp.getAddress(beg);
                MemoryBlock blk = mem.getBlock(ad);
                if (blk == null || !blk.isExecute()) continue;
                if (getFunctionAt(ad) == null) {
                    new DisassembleCommand(ad, null, true).applyTo(currentProgram, monitor);
                    if (createFunction(ad, null) != null) made++;
                }
            }
        }
        // rename functions that carry a label
        for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
            Symbol[] ss = st.getSymbols(f.getEntryPoint());
            for (Symbol s : ss) if (s.getSource() == SourceType.USER_DEFINED && s.getSymbolType() == SymbolType.LABEL) {
                try { f.setName(s.getName(), SourceType.USER_DEFINED); } catch (Exception e) {}
            }
        }
        println("functions created: " + made);
        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        PrintWriter out = new PrintWriter(new FileWriter(outFile));
        List<Function> fl = new ArrayList<>();
        if (targets.equals("ALL")) {
            for (Function f : currentProgram.getFunctionManager().getFunctions(true)) fl.add(f);
        } else {
            for (String t : targets.split(",")) {
                Address ad = sp.getAddress(Long.decode(t));
                Function f = getFunctionContaining(ad);
                if (f == null) { new DisassembleCommand(ad, null, true).applyTo(currentProgram, monitor); f = createFunction(ad, null); }
                if (f != null) fl.add(f); else out.println("// no function at " + t);
            }
        }
        int n = 0;
        for (Function f : fl) {
            DecompileResults r = di.decompileFunction(f, 90, monitor);
            out.println("// ===== " + f.getEntryPoint() + " " + f.getName());
            out.println(r.decompileCompleted() ? r.getDecompiledFunction().getC() : ("// FAILED " + r.getErrorMessage()));
            if (++n % 500 == 0) println("decompiled " + n);
        }
        out.close();
    }
}
