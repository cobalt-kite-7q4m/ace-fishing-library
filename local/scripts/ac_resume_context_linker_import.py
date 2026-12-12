"""Resolve one observed copied-libc PLT entry to the captured linker export.

This repairs a missing virtual dynamic-linker binding, never changes the APK,
and does not skip a game/protection decision. Only our fixed local VM is read.
"""
import io
import json
import struct

from elftools.elf.elffile import ELFFile
from ac_emulate_loader_init import Emulator, OUT, UC_ARM64_REG_PC, UC_ARM64_REG_X30


def main():
    directory = OUT / "emulated-app-context"
    e = Emulator.resume_local_checkpoint(directory / "constructor.checkpoint.private.pkl.gz")
    if e.uc.reg_read(UC_ARM64_REG_PC) != 0x13A780 or e.uc.reg_read(UC_ARM64_REG_X30) != 0x500EDF54:
        raise ValueError("VM is not at the reviewed copied-libc unresolved PLT call")
    data = e.virtual_file("/system/lib64/libc.so")
    elf = ELFFile(io.BytesIO(data))
    dynamic = next(s for s in elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
    reloc = next(r for r in dynamic.get_relocation_tables()["JMPREL"].iter_relocations() if r["r_offset"] == 0x145FA8)
    if dynamic.get_symbol(reloc["r_info_sym"]).name != "__loader_shared_globals" or reloc["r_info_type"] != 1026:
        raise ValueError("Captured libc import no longer matches")
    got = 0x5002A000 + reloc["r_offset"]
    if struct.unpack("<Q", e.uc.mem_read(got, 8))[0] != 0x13A780:
        raise ValueError("Copied libc PLT binding is no longer unresolved")
    image, target = e.platform_export_owner("__loader_shared_globals")
    if image["path"] != "/apex/com.android.runtime/bin/linker64":
        raise ValueError("Unexpected shared-globals export owner")
    e.uc.mem_write(got, struct.pack("<Q", target))
    e.uc.reg_write(UC_ARM64_REG_PC, target)
    e.event("resolved_copied_libc_import", name="__loader_shared_globals", got=hex(got), target=hex(target),
            scope="Captured linker's actual function; platform initialization remains partial")
    result = e.run(500000000, 20000000)
    print(json.dumps({k: result[k] for k in ["stop_reason", "pc", "return_register_x0"]}))
    print(json.dumps(result["events"][-8:]))


if __name__ == "__main__":
    main()
