"""Use already installed dexlib2 to resolve ART-cache code without layout guesses."""
import json
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
PORTABLE=Path(r'D:\GameRip\acefishing\tools\native-analysis-portable')
GHIDRA=PORTABLE/'ghidra_12.2_PUBLIC'
JDK=PORTABLE/'jdk-25.0.5+8/bin'
DEXLIB=GHIDRA/'Ghidra/Features/FileFormats/lib/dexlib2-2.5.2.jar'
GUAVA=GHIDRA/'Ghidra/Framework/Generic/lib/guava-32.1.3-jre.jar'


def resolve(path):
    source=Path(__file__).with_name('AcInspectCodeCache.java')
    output=ROOT/'.cache/dex-code-tools';output.mkdir(exist_ok=True)
    dependencies=os.pathsep.join(map(str,[DEXLIB,GUAVA]))
    compiled=output/'AcInspectCodeCache.class'
    if not compiled.exists() or compiled.stat().st_mtime<source.stat().st_mtime:
        result=subprocess.run([str(JDK/'javac.exe'),'-cp',dependencies,'-d',str(output),str(source)],capture_output=True,timeout=30)
        if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace'))
    result=subprocess.run([str(JDK/'java.exe'),'-cp',str(output)+os.pathsep+dependencies,'AcInspectCodeCache',str(path)],capture_output=True,timeout=40)
    if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace'))
    return json.loads(result.stdout.decode('utf-8'))


if __name__=='__main__':
    import sys
    print(json.dumps(resolve(Path(sys.argv[1]))))
