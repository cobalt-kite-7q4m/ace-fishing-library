"""Complete captured libc's auxiliary-vector input at its observed null read."""
import io
import json
import struct
from elftools.elf.elffile import ELFFile
from ac_emulate_loader_init import Emulator, OUT, UC_ARM64_REG_PC, UC_ARM64_REG_X0


def main():
    e = Emulator.resume_local_checkpoint(OUT / "emulated-app-context/constructor.checkpoint.private.pkl.gz")
    if e.uc.reg_read(UC_ARM64_REG_PC) != 0x5010F7F8 or e.uc.reg_read(UC_ARM64_REG_X0) != 0x185A54D0:
        raise ValueError("Not at the reviewed getauxval shared-global read")
    elf = ELFFile(io.BytesIO(e.virtual_file("/system/lib64/libc.so")))
    dynamic = next(s for s in elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
    getter = next(s for s in dynamic.iter_symbols() if s.name == "getauxval")
    if getter["st_value"] != 0xE57E0:
        raise ValueError("Captured getauxval offset changed")
    # ldr x8,[x0,#0x418]; ldr x9,[x8] in the exact captured getter.
    if bytes(e.uc.mem_read(0x5010F7F4, 8)) != bytes.fromhex("080c42f9090140f9"):
        raise ValueError("Auxv field access instructions changed")
    pointer = e.initialize_virtual_auxv()
    e.uc.mem_write(0x185A54D0 + 0x418, struct.pack("<Q", pointer))
    e.uc.reg_write(UC_ARM64_REG_X0 + 8, pointer)
    e.event("initialized_captured_libc_auxv", pointer=hex(pointer), shared_global_field="0x418")
    r = e.run(500000000, 20000000)
    print(json.dumps({k: r[k] for k in ["stop_reason", "pc", "return_register_x0"]}))
    print(json.dumps(r["events"][-8:]))


if __name__ == "__main__":
    main()
