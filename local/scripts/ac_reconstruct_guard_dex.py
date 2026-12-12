"""Restore exactly three poisoned header fields in an analysis-only DEX copy.

Accept the reconstruction only if both ORIGINAL integrity values match, before
writing the copy. This is evidence recovery, not a patched application.
"""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import os
import zlib
from ac_inspect_proxy_dex import OUT, ROOT, Dex
from ac_resolve_code_cache import JDK, GHIDRA


def main():
    folder = OUT/'lab-runtime-capture-20261029/fast-capture-delay25'
    source = folder/'dex-8.bin'
    raw = source.read_bytes()
    data = bytearray(raw)
    assert data[:8] == b'dex\n035\0'
    assert all(struct.unpack_from('<I', data, p)[0] == 0x01010101 for p in (32, 104, 108))
    map_off = struct.unpack_from('<I', data, 52)[0]
    count = struct.unpack_from('<I', data, map_off)[0]
    assert 1 <= count <= 64 and map_off + 4 + 12*count == len(data)
    entries = [struct.unpack_from('<HHII', data, map_off+4+12*i) for i in range(count)]
    assert all(reserved == 0 and amount > 0 and 0 <= offset < len(data) for _, reserved, amount, offset in entries)
    assert entries[-1] == (0x1000, 0, 1, map_off)
    data_off = min(offset for kind, _, _, offset in entries if kind >= 0x1000)
    struct.pack_into('<I', data, 32, len(data))
    struct.pack_into('<II', data, 104, len(data)-data_off, data_off)
    sha_match = hashlib.sha1(data[32:]).digest() == data[12:32]
    adler_match = zlib.adler32(data[12:]) == struct.unpack_from('<I', data, 8)[0]
    if not sha_match or not adler_match:
        raise ValueError('Reconstruction does not reproduce the original DEX integrity values')
    dex = Dex(bytes(data))
    classes = [dex.typename(struct.unpack_from('<I', data, dex.class_offset+32*i)[0]) for i in range(dex.classes)]
    assert len(set(classes)) == dex.classes and all(c.startswith('L') and c.endswith(';') for c in classes)
    analysis = folder/'appguard-sdk.analysis.dex'
    analysis.write_bytes(data)
    report = {'raw_sha256': hashlib.sha256(raw).hexdigest(), 'captured_bytes': len(data),
              'reconstructed_fields': {'file_size':len(data), 'data_off':data_off, 'data_size':len(data)-data_off},
              'original_sha1_matches':sha_match, 'original_adler32_matches':adler_match,
              'analysis_sha256':hashlib.sha256(data).hexdigest(), 'class_count':dex.classes, 'classes':classes,
              'apk_modified':False, 'save_modified':False}
    libs = [GHIDRA/'Ghidra/Features/FileFormats/lib'/x for x in ('dexlib2-2.5.2.jar','baksmali-2.5.2.jar','util-2.5.2.jar')]
    libs += [GHIDRA/'Ghidra/Framework/Generic/lib/guava-32.1.3-jre.jar']
    cp = os.pathsep.join(map(str, libs))
    compiled = ROOT/'.cache/dex-code-tools'; compiled.mkdir(exist_ok=True)
    subprocess.run([str(JDK/'javac.exe'),'-cp',cp,'-d',str(compiled),str(ROOT/'scripts/AcDisassembleDex.java')],check=True,timeout=30)
    result = subprocess.run([str(JDK/'java.exe'),'-cp',str(compiled)+os.pathsep+cp,'AcDisassembleDex',str(analysis),str(folder/'smali')],capture_output=True,check=True,timeout=60)
    report['disassembler'] = result.stdout.decode().strip()
    analysis.with_suffix('.validation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='classes'}))


if __name__ == '__main__': main()
