"""Launch the official headless Java entry directly, preserving Unicode paths."""
from __future__ import annotations

import json
import re
import subprocess
import shutil
import zipfile
import hashlib
import argparse
import bisect
import sqlite3
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM, CS_OP_IMM
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.3.1"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-stage", choices=["constructor", "jni", "game", "stub"], default="constructor")
    parser.add_argument("--targets", help="Comma-separated verified function RVAs")
    options = parser.parse_args()
    tools = json.loads((ROOT / "tools" / "native-analysis" / "toolchain.json").read_text(encoding="utf-8"))["tools"]
    ghidra = Path(next(x["directory"] for x in tools if x["tool"] == "Ghidra"))
    java = Path(next(x["directory"] for x in tools if x["tool"] == "Temurin JDK")) / "bin" / "java.exe"
    # Ghidra's Windows launcher/cache rejected this Unicode installation path.
    # Reuse the verified archives in an ASCII-only analysis directory.
    portable = Path(r"D:\GameRip\acefishing\tools\native-analysis-portable")
    portable.mkdir(parents=True, exist_ok=True)
    for tool in tools:
        folder = portable / Path(tool["directory"]).name
        marker = folder / ".acefishing-tool-ready.json"
        if not marker.is_file():
            archive_path = ROOT / ".cache" / "native-analysis" / tool["filename"]
            with archive_path.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != tool["archive_sha256_verified"]:
                raise ValueError("Portable archive checksum mismatch")
            with zipfile.ZipFile(archive_path) as archive:
                for entry in archive.infolist():
                    if not (portable / entry.filename).resolve().is_relative_to(portable.resolve()):
                        raise ValueError("Archive entry leaves portable tool directory")
                archive.extractall(portable)
            marker.write_text(json.dumps(tool, indent=2), encoding="utf-8")
        if tool["tool"] == "Ghidra":
            ghidra = folder
        else:
            java = folder / "bin" / "java.exe"
    vm = []
    for line in (ghidra / "support" / "launch.properties").read_text(encoding="utf-8").splitlines():
        if line.startswith(("VMARGS=", "VMARGS_WINDOWS=")):
            vm.append(line.split("=", 1)[1])
    work = Path(r"D:\GameRip\acefishing\build") / ("offline-native-analysis-" + options.image_stage)
    project = work / "project"
    project.mkdir(parents=True, exist_ok=True)
    folders = {"jni": "emulated-loader-jni", "constructor": "emulated-loader-constructor-complete",
               "game": "emulated-game-library", "stub": "emulated-stub-library"}
    source = OUT / folders[options.image_stage]
    native_name = {"game": "libil2cpp", "stub": "libstub"}.get(options.image_stage, "libcompatible")
    image_path = work / (native_name + ".virtual-memory.bin")
    report = json.loads((source / "result.json").read_text(encoding="utf-8"))
    if options.image_stage == "stub":
        runtime = json.loads((source / "runtime-image-symbols.json").read_text(encoding="utf-8"))
        runtime_path = Path(runtime["source_image"])
        if not runtime_path.is_absolute():
            runtime_path = ROOT / runtime_path
        shutil.copy2(runtime_path, image_path)
        report["base"] = runtime["base"]
        symbols = [s for s in runtime["symbols"] if s["type"] == "STT_FUNC"]
        (work / "function-symbols.json").write_text(json.dumps(symbols), encoding="utf-8")
    elif options.image_stage == "game":
        shutil.copy2(source / image_path.name, image_path)
        module = next(i for i in report["platform_images"] if i["path"] == "/virtual/" + native_name + ".so")
        report["base"] = hex(module["base"])
        from elftools.elf.elffile import ELFFile
        with (source / (native_name + ".partial-emulated.so")).open("rb") as stream:
            elf = ELFFile(stream)
            dynamic = next(s for s in elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
            symbols = [{"name": s.name, "offset": hex(s["st_value"]), "bytes": s["st_size"]}
                       for s in dynamic.iter_symbols() if s["st_info"]["type"] == "STT_FUNC" and s["st_value"]]
        index = OUT / "current-version-metadata-index/metadata.sqlite"
        if index.exists() and options.targets:
            with sqlite3.connect(index) as db:
                starts = [r[0] for r in db.execute("SELECT DISTINCT native_rva FROM methods WHERE native_rva IS NOT NULL ORDER BY native_rva")]
                needed = set()
                for value in options.targets.split(","):
                    offset = int(value, 0)
                    i = bisect.bisect_left(starts, offset)
                    if i < len(starts) and starts[i] == offset:
                        needed.update(range(i, min(i + 2, len(starts) - 1)))
                raw_image = image_path.read_bytes()
                disassembler = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
                disassembler.detail = True
                for i in list(needed):
                    offset, end = starts[i:i + 2]
                    for instruction in disassembler.disasm(raw_image[offset:end], offset):
                        if instruction.mnemonic not in {"b", "bl"} or not instruction.operands or instruction.operands[0].type != CS_OP_IMM:
                            continue
                        target = instruction.operands[0].imm
                        j = bisect.bisect_left(starts, target)
                        if j < len(starts) - 1 and starts[j] == target:
                            needed.add(j)
                for i in sorted(needed):
                    offset, end = starts[i:i + 2]
                    names = db.execute("SELECT t.name,m.name FROM methods m JOIN types t ON t.id=m.type_id WHERE m.native_rva=? LIMIT 1", [offset]).fetchone()
                    symbols.append({"name": names[0] + "__" + names[1], "offset": hex(offset), "bytes": end - offset})
        (work / "function-symbols.json").write_text(json.dumps(symbols), encoding="utf-8")
    else:
        shutil.copy2(source / image_path.name, image_path)
        shutil.copy2(OUT / "emulated-loader-constructor-complete" / "function-symbols.json", work / "function-symbols.json")
    (work / "result.json").write_text(json.dumps(report), encoding="utf-8")
    targets = options.targets or ("0x12522a4,0x122b0b8,0x11e6154,0x1250dd0" if options.image_stage == "game"
                                  else "0xa299c,0xa29e0,0x1400ec,0x14f920,0x144994,0x150204,0x13dce8")
    shutil.copy2(ROOT / "scripts" / "ac_export_native.java", work / "ac_export_native.java")
    (work / "java-home").mkdir(exist_ok=True)
    command = [str(java), *vm, "-Djava.awt.headless=true", "-Duser.home=" + str(work / "java-home"),
               "-Dapplication.settingsdir=" + str(work / "settings"), "-Xmx2G", "-XX:ParallelGCThreads=2", "-XX:CICompilerCount=2",
               "-cp", str(ghidra / "Ghidra" / "Framework" / "Utility" / "lib" / "Utility.jar"),
               "ghidra.Ghidra", "ghidra.app.util.headless.AnalyzeHeadless", str(project), "ace-loader",
               "-import", str(image_path), "-loader", "BinaryLoader",
               "-loader-baseAddr", report["base"], "-processor", "AARCH64:LE:64:v8A", "-cspec", "default",
               "-noanalysis", "-overwrite", "-scriptPath", str(work), "-postScript", "ac_export_native.java",
               str(work / "recovered"), str(work / "result.json"), targets, str(work / "function-symbols.json"),
               "-log", str(work / "ghidra-analysis.log")]
    log = OUT / ("ghidra-" + options.image_stage + "-launch.log")
    with log.open("w", encoding="utf-8") as stream:
        result = subprocess.run(command, cwd=ghidra, stdin=subprocess.DEVNULL, stdout=stream,
                                stderr=subprocess.STDOUT, timeout=900,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    destination = OUT / ("native-c-recovered" + ("" if options.image_stage == "constructor" else "-" + options.image_stage))
    launch_text = log.read_text(encoding="utf-8", errors="replace")
    if result.returncode or "REPORT SCRIPT ERROR" in launch_text:
        raise RuntimeError("Ghidra script failed; inspect " + str(log))
    for target in targets.split(","):
        address = int(report["base"], 16) + int(target, 0)
        if not re.search(r"EXPORTED 0*" + format(address, "x") + r"\b", launch_text, re.I):
            raise RuntimeError("Ghidra did not export requested target " + target + "; inspect " + str(log))
    destination.mkdir(exist_ok=True)
    for path in (work / "recovered").glob("*.c"):
        shutil.copy2(path, destination / path.name)
    selected = [destination / ("function_" + format(int(t, 0), "x") + ".c") for t in targets.split(",")]
    print(json.dumps({"exit_code": result.returncode, "log": str(log),
                      "outputs": [str(x) for x in selected],
                      "decompilation_status": {t: bool(re.search(r"EXPORTED 0*" + format(int(report["base"], 16) + int(t, 0), "x")
                                                    + r"\b[^\n]*complete=true", launch_text, re.I)) for t in targets.split(",")}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
