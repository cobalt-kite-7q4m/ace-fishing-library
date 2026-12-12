"""Build the separate Android input-service helper with a pinned Google D8.

No APK edits, game code injection, emulator actions or global installations.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools/android-input'
JDK = Path('D:/GameRip/acefishing/tools/native-analysis-portable/jdk-25.0.5+8/bin')
URL = 'https://dl.google.com/dl/android/maven2/com/android/tools/r8/8.3.37/r8-8.3.37.jar'


def main():
    TOOLS.mkdir(parents=True, exist_ok=True)
    compiler = TOOLS / 'r8-8.3.37.jar'
    if not compiler.exists():
        temp = compiler.with_suffix('.download')
        total = 0
        with urllib.request.urlopen(URL, timeout=30) as source, temp.open('wb') as dest:
            while block := source.read(1024 * 1024):
                total += len(block)
                if total > 80 * 1024 * 1024: raise ValueError('Unexpected compiler size')
                dest.write(block)
        with zipfile.ZipFile(temp) as archive:
            if 'com/android/tools/r8/D8.class' not in archive.namelist():
                raise ValueError('Compiler package does not contain D8')
        temp.replace(compiler)
    out = ROOT / '.cache/android-input'
    out.mkdir(parents=True, exist_ok=True)
    source = ROOT / 'scripts/AfLocalSystemInput.java'
    subprocess.run([str(JDK / 'javac.exe'), '--release', '8', '-d', str(out), str(source)], check=True, timeout=30)
    dex = out / 'dex'; dex.mkdir(exist_ok=True)
    subprocess.run([str(JDK / 'java.exe'), '-cp', str(compiler), 'com.android.tools.r8.D8',
                    '--release', '--min-api', '28', '--output', str(dex),
                    str(out / 'AfLocalSystemInput.class'),
                    str(out / 'AfLocalSystemInput$1.class'), str(out / 'AfLocalSystemInput$2.class')], check=True, timeout=45)
    target = out / 'af-local-system-input.jar'
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(dex / 'classes.dex', 'classes.dex')
    report = {'compiler_url': URL, 'compiler_sha256': hashlib.sha256(compiler.read_bytes()).hexdigest(),
              'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
              'output': str(target), 'output_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
              'game_apk_modified': False, 'global_tools_modified': False}
    (out / 'build.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps(report))


if __name__ == '__main__': main()
