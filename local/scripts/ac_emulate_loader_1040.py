"""Bounded offline ARM64 emulation of the copied protection-loader constructor.

Never loads Android code into the host OS, touches a phone, or executes a host
command requested by the sample. Android imports are modeled explicitly; an
unknown operation stops emulation. Output is synthetic-environment evidence,
not a dump of the user's running game or proof that the game can run offline.
"""
from __future__ import annotations

import argparse
import collections
import io
import hashlib
import gzip
import pickle
import json
import re
import struct
import time
import zipfile
import zlib
import posixpath
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UcError, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_INVALID, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import UC_CPU_ARM64_MAX, UC_ARM64_REG_X0, UC_ARM64_REG_X8, UC_ARM64_REG_X29, UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_PC, UC_ARM64_REG_TPIDR_EL0, UC_ARM64_REG_CPACR_EL1
from unicorn.arm64_const import UC_ARM64_REG_NZCV, UC_ARM64_REG_Q0, UC_ARM64_REG_D0, UC_ARM64_REG_FPCR, UC_ARM64_REG_FPSR

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "acefishing-source-review" / "latest-10.4.0"
SOURCE = OUT / "inputs" / "arm64-v8a" / "libcompatible.so"
BASE, HEAP, HOOKS, DATA, TLS, STACK = 0x1000000, 0x40000000, 0x60000000, 0x61000000, 0x62000000, 0x70000000
STOP = HOOKS + 0xFFF0
SIGNAL_RETURN = HOOKS + 0xFF00
JNI_NATIVE_RETURN = HOOKS + 0xFE00
THREAD_RETURN = HOOKS + 0xFD00
STAGE_DIRECTORIES = {"init": "emulated-loader-init", "jni": "emulated-loader-jni", "jnistrict": "emulated-loader-jni-classes-verified", "game": "emulated-game-library", "stub": "emulated-stub-library", "stubjni": "emulated-stub-jni", "context": "emulated-app-context", "preassistant": "emulated-preassistant-start", "metadata": "emulated-metadata-loader"}


def align(value: int, multiple: int = 0x1000) -> int:
    return (value + multiple - 1) & -multiple


class Emulator:
    def __init__(self) -> None:
        self.original = SOURCE.read_bytes()
        self.elf = ELFFile(io.BytesIO(self.original))
        self.dynamic = next(s for s in self.elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
        self.tags = {t.entry.d_tag: t.entry.d_val for t in self.dynamic.iter_tags()}
        self.segments = [s for s in self.elf.iter_segments() if s["p_type"] == "PT_LOAD"]
        self.size = align(max(s["p_vaddr"] + s["p_memsz"] for s in self.segments))
        self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        self.uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
        self.uc.mem_map(BASE, self.size)
        for s in self.segments:
            self.uc.mem_write(BASE + s["p_vaddr"], s.data())
        for address, size in ((HEAP, 0x4000000), (HOOKS, 0x10000), (DATA, 0x10000), (TLS, 0x10000), (STACK, 0x200000)):
            self.uc.mem_map(address, size)
        self.next_alloc = HEAP
        self.allocations: dict[int, int] = {}
        self.free_blocks: dict[int, list[int]] = collections.defaultdict(list)
        self.hooks: dict[str, int] = {}
        self.names: dict[int, str] = {}
        self.data_symbols: dict[str, int] = {}
        self.events: collections.deque = collections.deque(maxlen=500)
        self.event_count = 0
        self.counts: collections.Counter = collections.Counter()
        self.dirty_pages: set[int] = set()
        self.signal_actions: dict[int, int] = {}
        self.next_mapping = 0x50000000
        self.anonymous_mappings: list[tuple[int, int]] = []
        self.descriptors: dict[int, dict] = {}
        self.next_descriptor = 20
        self.streams: dict[int, int] = {}
        self.urandom_counter = 0
        self.captured_properties: dict[str, str] = {}
        support_path = OUT / "latest-device-support.json"
        if support_path.is_file():
            support = json.loads(support_path.read_text(encoding="utf-8-sig"))
            props_path = Path(support["directory"]) / "device-properties-private.txt"
            if props_path.is_file():
                self.captured_properties = dict(re.findall(r"^\[(.*?)\]: \[(.*?)\]$", props_path.read_text(encoding="utf-8", errors="replace"), re.M))
        self.environment = {"ANDROID_ROOT": "/system", "ANDROID_DATA": "/data"}
        self.environment_pointers: dict[str, int] = {}
        self.reason = "instruction or time limit"
        self.started = False
        self.entry_offset = self.tags["DT_INIT"]
        self.output_directory = OUT / "emulated-loader-init"
        self.cumulative_seconds = 0.0
        self.pending_syscall = False
        self.random_state = 1
        self.dumpable = 0
        self.relocation_counts: collections.Counter = collections.Counter()
        self.uc.reg_write(UC_ARM64_REG_CPACR_EL1, 3 << 20)
        self.uc.reg_write(UC_ARM64_REG_TPIDR_EL0, TLS)
        self.uc.mem_write(TLS + 0x28, struct.pack("<Q", 0x42F0A0B012345600))
        self.initialize_thread_context()
        self.uc.reg_write(UC_ARM64_REG_SP, STACK + 0x1FF000)
        self.uc.reg_write(UC_ARM64_REG_X30, STOP)
        self.apply_relocations()
        self.initialize_environment()
        self.initialize_platform_images()
        self.install_hooks()

    def initialize_platform_images(self) -> None:
        """Map the captured system ELF files so /proc image lookups are coherent.

        These are virtual addresses selected for this emulator. They are never
        presented as the phone's original ASLR addresses or live memory.
        """
        self.platform_images = []
        manifest = json.loads((OUT / "latest-device-support.json").read_text(encoding="utf-8-sig"))
        next_base = 0x18000000
        for record in manifest["files"]:
            if not record.get("captured") or not record.get("file", "").startswith("runtime/"):
                continue
            data = (Path(manifest["directory"]) / record["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != record["sha256"]:
                raise ValueError("Captured system image hash mismatch")
            elf = ELFFile(io.BytesIO(data))
            segments = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
            size = align(max(s["p_vaddr"] + s["p_memsz"] for s in segments))
            address = next_base
            next_base += size + 0x10000
            assert next_base < 0x30000000
            self.uc.mem_map(address, size)
            mapped_segments = []
            for segment in segments:
                self.uc.mem_write(address + segment["p_vaddr"], segment.data())
                mapped_segments.append({key: segment[key] for key in ["p_vaddr", "p_memsz", "p_offset", "p_flags"]})
            dynamic = next(s for s in elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
            relative_count = 0
            for label, table in dynamic.get_relocation_tables().items():
                for reloc in table.iter_relocations():
                    destination = address + reloc["r_offset"]
                    if "r_info_type" not in reloc.entry:
                        # DT_RELR contains only relative destinations; the addend
                        # is stored at the destination rather than in a RELA.
                        addend = struct.unpack("<Q", self.uc.mem_read(destination, 8))[0]
                    elif reloc["r_info_type"] == 1027:
                        addend = reloc["r_addend"]
                    else:
                        continue
                    self.uc.mem_write(destination, struct.pack("<Q", address + addend))
                    relative_count += 1
            self.platform_images.append({"base": address, "bytes": size, "path": record["remote"],
                                         "segments": mapped_segments, "relative_relocations": relative_count,
                                         "constructors_executed": False})
            self.event("modeled_platform_image", path=record["remote"], base=hex(address), bytes=size,
                       source_sha256=record["sha256"], scope="Captured file with relative relocations; system constructors not executed")

    def install_hooks(self) -> None:
        self.uc.hook_add(UC_HOOK_CODE, self.on_import, begin=HOOKS, end=HOOKS + 0xFFFF)
        self.uc.hook_add(UC_HOOK_MEM_INVALID, self.on_invalid)
        self.uc.hook_add(UC_HOOK_INTR, self.on_interrupt)
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self.on_image_write, begin=BASE, end=BASE + self.size - 1)
        for address, length in self.anonymous_mappings:
            self.install_captured_libc_hooks(address, length)

    def install_captured_libc_hooks(self, address: int, length: int) -> None:
        """Model the parent running before newly created workers get CPU.

        Verify the real exported function bytes before recognizing a copied
        libc's pthread_create as a platform boundary. No host thread is run.
        """
        if length < 0x100000:
            return
        data = self.virtual_file("/apex/com.android.runtime/lib64/bionic/libc.so")
        if data is None:
            return
        elf = ELFFile(io.BytesIO(data))
        dynamic = next(s for s in elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
        for symbol in dynamic.iter_symbols():
            if symbol.name not in {"pthread_create", "pthread_detach", "pthread_join"}:
                continue
            offset = symbol["st_value"]
            if offset + 32 > length:
                continue
            segment = next(s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD" and s["p_vaddr"] <= offset < s["p_vaddr"] + s["p_filesz"])
            file_offset = segment["p_offset"] + offset - segment["p_vaddr"]
            expected = data[file_offset:file_offset + 32]

            def captured_boundary(uc, pc, size, user, expected=expected, name=symbol.name):
                if bytes(uc.mem_read(address, 4)) != b"\x7fELF" or bytes(uc.mem_read(pc, 32)) != expected:
                    self.stop("Mapped thread function did not match captured libc bytes")
                    return
                self.names[pc] = name
                self.on_import(uc, pc, size, user)

            self.uc.hook_add(UC_HOOK_CODE, captured_boundary, begin=address + offset, end=address + offset)

    def save_checkpoint(self, path: Path) -> None:
        """Private resumable state; only load this script's locally created checkpoints."""
        context = self.uc.context_save()
        if self.pending_syscall:
            context.reg_write(UC_ARM64_REG_PC, context.reg_read(UC_ARM64_REG_PC) - 4)
        attrs = {key: value for key, value in vars(self).items()
                 if key not in {"uc", "elf", "dynamic", "segments", "original", "apk_fixture_bytes"}}
        # The 182 MB immutable source APK is already staged. Keep a checked
        # reference instead of recompressing another copy at every VM stop.
        attrs["descriptors"] = {}
        copied_records = {}
        for descriptor, record in self.descriptors.items():
            if id(record) not in copied_records:
                copied = record.copy()
                if record.get("path") == "/virtual/base.apk":
                    copied["data"] = {"staged_apk_reference": True}
                copied_records[id(record)] = copied
            copied = copied_records[id(record)]
            attrs["descriptors"][descriptor] = copied
        if hasattr(self, "apk_fixture_bytes"):
            attrs["apk_fixture_sha256"] = hashlib.sha256(self.apk_fixture_bytes).hexdigest()
        state = {"checkpoint_version": 4, "source_sha256": hashlib.sha256(self.original).hexdigest(), "attributes": attrs,
                 "context": context, "regions": [(lo, hi, permissions, bytes(self.uc.mem_read(lo, hi - lo + 1)))
                                                      for lo, hi, permissions in self.uc.mem_regions()]}
        with gzip.open(path, "wb", compresslevel=1) as stream:
            pickle.dump(state, stream, protocol=5)

    @classmethod
    def resume_local_checkpoint(cls, path: Path) -> "Emulator":
        # This path is fixed by the CLI to our own analysis artifact, never a downloaded sample.
        with gzip.open(path, "rb") as stream:
            state = pickle.load(stream)
        emulator = cls.__new__(cls)
        emulator.original = SOURCE.read_bytes()
        if hashlib.sha256(emulator.original).hexdigest() != state["source_sha256"]:
            raise ValueError("Checkpoint source binary mismatch")
        emulator.__dict__.update(state["attributes"])
        references = [record for record in emulator.descriptors.values()
                      if isinstance(record.get("data"), dict) and record["data"].get("staged_apk_reference")]
        if references:
            data = (ROOT / ".cache/android/AceFishing_1031.apk").read_bytes()
            if hashlib.sha256(data).hexdigest() != emulator.apk_fixture_sha256:
                raise ValueError("Staged APK changed since the VM checkpoint")
            emulator.apk_fixture_bytes = data
            for record in references:
                record["data"] = data
        emulator.elf = ELFFile(io.BytesIO(emulator.original))
        emulator.dynamic = next(s for s in emulator.elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
        emulator.segments = [s for s in emulator.elf.iter_segments() if s["p_type"] == "PT_LOAD"]
        emulator.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        emulator.uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
        for lo, hi, permissions, data in state["regions"]:
            emulator.uc.mem_map(lo, hi - lo + 1, permissions)
            emulator.uc.mem_write(lo, data)
        emulator.uc.context_restore(state["context"])
        if state.get("checkpoint_version", 1) < 3 and emulator.reason == "Unmodeled fixed-address or large mmap" and not emulator.pending_syscall:
            pc = emulator.uc.reg_read(UC_ARM64_REG_PC)
            if bytes(emulator.uc.mem_read(pc - 4, 4)) != bytes.fromhex("010000d4"):
                raise ValueError("Stopped mmap checkpoint does not point after the expected SVC")
            emulator.uc.reg_write(UC_ARM64_REG_PC, pc - 4)
        if state.get("checkpoint_version", 1) < 2 and emulator.pending_syscall:
            interrupt = next((e for e in reversed(emulator.events) if e["kind"] == "interrupt"), {})
            if interrupt.get("number") != 2:
                # Version 1 incorrectly rewound undefined instructions as though
                # they were SVCs. Restore the actual fault PC, without skipping it.
                emulator.uc.reg_write(UC_ARM64_REG_PC, emulator.uc.reg_read(UC_ARM64_REG_PC) + 4)
        emulator.pending_syscall = False
        emulator.initialize_thread_context()
        emulator.install_hooks()
        return emulator

    def initialize_thread_context(self) -> None:
        # AOSP TLS_SLOT_THREAD_ID is slot 1. The captured bionic mutex code
        # reads pthread_internal_t.tid at +0x10. Model one synthetic thread;
        # this is not a copy of the phone's live thread state.
        pointer = struct.unpack("<Q", self.uc.mem_read(TLS + 8, 8))[0]
        if pointer == 0:
            self.uc.mem_write(TLS + 8, struct.pack("<Q", TLS + 0x1000))
            self.uc.mem_write(TLS + 0x1010, struct.pack("<I", 1234))
            self.event("modeled_thread_context", thread_pointer=hex(TLS + 0x1000), tid=1234)
        if not any(lo <= TLS - 8 <= hi for lo, hi, _ in self.uc.mem_regions()):
            self.uc.mem_map(TLS - 0x1000, 0x1000)
        if struct.unpack("<Q", self.uc.mem_read(TLS - 8, 8))[0] == 0:
            # AOSP arm64 TLS_SLOT_BIONIC_TLS is -1. Storage is synthetic and
            # zero-initialized; native accesses are still checked by Unicorn.
            self.uc.mem_write(TLS - 8, struct.pack("<Q", TLS + 0x2000))
            self.event("modeled_bionic_tls", pointer=hex(TLS + 0x2000))

    def file_offset(self, address: int) -> int:
        s = next(s for s in self.segments if s["p_vaddr"] <= address < s["p_vaddr"] + s["p_filesz"])
        return s["p_offset"] + address - s["p_vaddr"]

    def event(self, kind: str, **values: object) -> None:
        self.event_count += 1
        self.events.append({"kind": kind, **values})

    def stop(self, reason: str) -> None:
        self.reason = reason
        self.uc.emu_stop()

    def imported_address(self, name: str) -> int:
        if name in {"environ", "__sF", "__stack_chk_guard"} or name.startswith(("_ZTV", "_ZTI")):
            if name not in self.data_symbols:
                self.data_symbols[name] = DATA + 0x1000 + 0x100 * len(self.data_symbols)
            return self.data_symbols[name]
        if name not in self.hooks:
            address = HOOKS + 16 * len(self.hooks)
            self.hooks[name] = address
            self.names[address] = name
            self.write_modeled_stub(address)
        return self.hooks[name]

    def write_modeled_stub(self, address: int) -> None:
        # This loader copies libc function prologues into trampolines. Preserve
        # a platform-call identity even when a stub has been copied elsewhere.
        # These reserved SVC immediates are emulator markers, never host calls.
        marker = 0x8000 + (address - HOOKS) // 16
        self.uc.mem_write(address, struct.pack("<II", 0xD4000001 | (marker << 5), 0xD65F03C0))

    def dynamic_symbol(self, name: str) -> int:
        if name in self.hooks or name in self.data_symbols:
            return self.imported_address(name)
        if not hasattr(self, "platform_symbol_kinds"):
            self.platform_symbol_kinds = {}
            support = json.loads((OUT / "latest-device-support.json").read_text(encoding="utf-8-sig"))
            for item in support["files"]:
                if not item.get("captured") or not item.get("file", "").startswith("runtime/"):
                    continue
                path = Path(support["directory"]) / item["file"]
                with path.open("rb") as stream:
                    elf = ELFFile(stream)
                    dynamic = next((segment for segment in elf.iter_segments() if segment["p_type"] == "PT_DYNAMIC"), None)
                    if dynamic is not None:
                        for symbol in dynamic.iter_symbols():
                            if symbol.name and symbol["st_shndx"] != "SHN_UNDEF":
                                self.platform_symbol_kinds[symbol.name] = symbol["st_info"]["type"]
        kind = self.platform_symbol_kinds.get(name)
        if kind in {"STT_FUNC", "STT_GNU_IFUNC", "STT_LOOS"}:
            return self.imported_address(name)
        if kind is not None:
            raise ValueError(f"Dynamic data symbol requires a model: {name} ({kind})")
        self.event("dynamic_symbol_missing_in_captured_libraries", name=name)
        return 0

    def platform_export_owner(self, name: str):
        if not hasattr(self, "platform_export_owners"):
            self.platform_export_owners = {}
            for image in getattr(self, "platform_images", []):
                if image["path"] == "/virtual/libil2cpp.so":
                    continue
                data = self.virtual_file(image["path"])
                if data is None:
                    continue
                library = ELFFile(io.BytesIO(data))
                table = next(s for s in library.iter_segments() if s["p_type"] == "PT_DYNAMIC")
                for exported in table.iter_symbols():
                    if exported.name and exported["st_shndx"] != "SHN_UNDEF":
                        self.platform_export_owners.setdefault(exported.name, (image, image["base"] + exported["st_value"]))
        return self.platform_export_owners.get(name)

    def prepare_native_zlib(self) -> None:
        image = next(i for i in self.platform_images if i["path"] == "/system/lib64/libz.so")
        data = self.virtual_file(image["path"])
        elf = ELFFile(io.BytesIO(data))
        if elf["e_machine"] != "EM_AARCH64":
            raise ValueError("Captured zlib is not ARM64")
        dynamic = next(s for s in elf.iter_segments() if s["p_type"] == "PT_DYNAMIC")
        if any(t.entry.d_tag in {"DT_INIT", "DT_INIT_ARRAY"} for t in dynamic.iter_tags()):
            raise ValueError("Captured zlib now needs initializer execution")
        for table in dynamic.get_relocation_tables().values():
            for relocation in table.iter_relocations():
                if "r_info_type" not in relocation.entry or relocation["r_info_type"] == 1027:
                    continue  # Relative relocations were applied with the image.
                if relocation["r_info_type"] not in {257, 1025, 1026}:
                    raise ValueError("Unmodeled captured-zlib relocation")
                symbol = dynamic.get_symbol(relocation["r_info_sym"])
                value = image["base"] + symbol["st_value"] if symbol["st_shndx"] != "SHN_UNDEF" else self.imported_address(symbol.name)
                self.uc.mem_write(image["base"] + relocation["r_offset"], struct.pack("<Q", value + relocation["r_addend"]))
        names = {"inflateInit_", "inflateInit2_", "inflate", "inflateEnd", "inflateReset", "inflateReset2", "crc32", "adler32", "uncompress"}
        self.native_zlib_functions = {s.name: image["base"] + s["st_value"] for s in dynamic.iter_symbols() if s.name in names and s["st_info"]["type"] == "STT_FUNC"}
        self.event("captured_zlib_prepared", base=hex(image["base"]), source_sha256=hashlib.sha256(data).hexdigest(), native_apis=sorted(self.native_zlib_functions))

    def apply_relocations(self) -> None:
        for address_tag, size_tag in (("DT_RELA", "DT_RELASZ"), ("DT_JMPREL", "DT_PLTRELSZ")):
            if address_tag not in self.tags:
                continue
            start = self.file_offset(self.tags[address_tag])
            for index in range(0, self.tags.get(size_tag, 0), 24):
                destination, info, addend = struct.unpack_from("<QQq", self.original, start + index)
                kind, symbol_index = info & 0xFFFFFFFF, info >> 32
                symbol = self.dynamic.get_symbol(symbol_index)
                self.relocation_counts[kind] += 1
                if kind == 1027:
                    value = BASE + addend
                elif kind in {257, 1025, 1026}:
                    value = (self.imported_address(symbol.name) if symbol["st_shndx"] == "SHN_UNDEF"
                             else BASE + symbol["st_value"]) + addend
                else:
                    raise ValueError(f"Unmodeled relocation {kind}")
                self.uc.mem_write(BASE + destination, struct.pack("<Q", value & ((1 << 64) - 1)))

    def allocate(self, size: int) -> int:
        if not 0 <= size <= 0x1000000:
            raise ValueError(f"Unreasonable emulated allocation {size}")
        allocated_size = max(align(size, 16), 16)
        if self.free_blocks[allocated_size]:
            address = self.free_blocks[allocated_size].pop()
            self.allocations[address] = allocated_size
            return address
        address = align(self.next_alloc, 16)
        self.next_alloc = address + allocated_size
        if self.next_alloc >= HEAP + 0x4000000:
            raise ValueError("Emulated heap exhausted")
        self.allocations[address] = allocated_size
        return address

    def release(self, address: int) -> None:
        size = self.allocations.pop(address, None)
        if size is not None:
            self.free_blocks[size].append(address)

    def initialize_environment(self) -> None:
        pointers = []
        for key, value in self.environment.items():
            item = (key + "=" + value).encode() + b"\0"
            pointer = self.allocate(len(item))
            self.uc.mem_write(pointer, item)
            self.environment_pointers[key] = pointer + len(key) + 1
            pointers.append(pointer)
        array = self.allocate(8 * (len(pointers) + 1))
        self.uc.mem_write(array, struct.pack("<" + "Q" * (len(pointers) + 1), *pointers, 0))
        self.uc.mem_write(self.imported_address("environ"), struct.pack("<Q", array))

    def cstring(self, address: int, maximum: int = 4096) -> bytes:
        if not address:
            return b""
        data = bytearray()
        for offset in range(maximum):
            char = self.uc.mem_read(address + offset, 1)[0]
            if not char:
                return bytes(data)
            data.append(char)
        raise ValueError("Unterminated modeled string")

    def return_value(self, value: int) -> None:
        self.uc.reg_write(UC_ARM64_REG_X0, value & ((1 << 64) - 1))
        self.uc.reg_write(UC_ARM64_REG_PC, self.uc.reg_read(UC_ARM64_REG_X30))

    def current_virtual_tid(self) -> int:
        tls = self.uc.reg_read(UC_ARM64_REG_TPIDR_EL0)
        thread = struct.unpack("<Q", self.uc.mem_read(tls + 8, 8))[0]
        return struct.unpack("<I", self.uc.mem_read(thread + 0x10, 4))[0]

    def schedule_joined_thread(self, thread: dict, result_pointer: int) -> None:
        if thread.get("detached"):
            raise ValueError("Cannot join a detached virtual thread")
        if not hasattr(self, "worker_frames"):
            self.worker_frames, self.worker_serial = [], 0
        stack = 0x72000000 + self.worker_serial * 0x400000
        self.worker_serial += 1
        if self.worker_serial > 16:
            raise ValueError("Virtual worker limit reached")
        tls_region, tls = stack + 0x210000, stack + 0x211000
        self.uc.mem_map(stack, 0x200000)
        self.uc.mem_map(tls_region, 0x11000)
        parent_tls = self.uc.reg_read(UC_ARM64_REG_TPIDR_EL0)
        self.uc.mem_write(tls + 8, struct.pack("<Q", int(thread["handle"], 16)))
        self.uc.mem_write(tls - 8, struct.pack("<Q", tls + 0x2000))
        self.uc.mem_write(tls + 0x28, bytes(self.uc.mem_read(parent_tls + 0x28, 8)))
        self.worker_frames.append({"parent_context": self.uc.context_save(), "thread": thread,
                                   "result_pointer": result_pointer, "errno": bytes(self.uc.mem_read(DATA, 4)),
                                   "key_values": getattr(self, "thread_key_values", {}).copy(),
                                   "exception": getattr(self, "jni_exception_pending", False)})
        self.thread_key_values, self.jni_exception_pending = {}, False
        self.uc.mem_write(DATA, bytes(4))
        for index in range(29):
            self.uc.reg_write(UC_ARM64_REG_X0 + index, 0)
        self.uc.reg_write(UC_ARM64_REG_X0, int(thread["argument"], 16))
        self.uc.reg_write(UC_ARM64_REG_X29, 0)
        self.uc.reg_write(UC_ARM64_REG_X30, THREAD_RETURN)
        self.uc.reg_write(UC_ARM64_REG_SP, stack + 0x1FF000)
        self.uc.reg_write(UC_ARM64_REG_TPIDR_EL0, tls)
        self.uc.reg_write(UC_ARM64_REG_PC, int(thread["entry"], 16))
        thread["started"] = True
        self.event("virtual_joined_worker_started", tid=thread["tid"], entry=thread["entry"], stack=hex(stack), tls=hex(tls))

    def finish_joined_thread(self, result: int) -> None:
        if not getattr(self, "worker_frames", []):
            raise ValueError("Virtual worker returned without a waiting parent")
        frame = self.worker_frames.pop()
        # Thread-specific destructors are a distinct execution phase. Refuse to
        # skip one that has a live value; ordinary zero-destructor keys need none.
        if any(self.thread_keys.get(key, 0) and value for key, value in getattr(self, "thread_key_values", {}).items()):
            raise ValueError("Worker TLS destructors require explicit scheduling")
        frame["thread"]["executed"] = True
        frame["thread"]["return"] = hex(result)
        self.thread_key_values = frame["key_values"]
        self.jni_exception_pending = frame["exception"]
        self.uc.mem_write(DATA, frame["errno"])
        self.uc.context_restore(frame["parent_context"])
        if frame["result_pointer"]:
            self.uc.mem_write(frame["result_pointer"], struct.pack("<Q", result))
        self.event("virtual_joined_worker_returned", tid=frame["thread"]["tid"], result=hex(result))
        self.return_value(0)

    def deliver_virtual_signal(self, signal: int, fault_address: int) -> None:
        """Build Linux arm64 siginfo/ucontext for an explicitly reviewed fault.

        Layout follows Linux v6.6 uapi asm/ucontext.h and asm/sigcontext.h.
        Only this emulator's registered callback is called; no host signal.
        """
        handler = self.signal_actions.get(signal, 0)
        if handler <= 1 or getattr(self, "active_signal_frame", None):
            raise ValueError("Missing handler or unsupported nested signal")
        stack_pointer, flags, length = struct.unpack("<Qi4xQ", self.alternate_signal_stack)
        if flags != 0 or length < 0x10000:
            raise ValueError("Signal delivery requires the configured alternate stack")
        frame = (stack_pointer + length - 0x2000) & ~15
        siginfo, context = frame + 0x100, frame + 0x200
        machine = context + 176
        self.uc.mem_write(frame, bytes(0x2000))
        self.uc.mem_write(siginfo, struct.pack("<iii4xQ", signal, 0, 1, fault_address))
        self.uc.mem_write(context + 16, self.alternate_signal_stack)
        self.uc.mem_write(machine, struct.pack("<Q", fault_address))
        gp = [self.uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(29)]
        gp += [self.uc.reg_read(UC_ARM64_REG_X29), self.uc.reg_read(UC_ARM64_REG_X30)]
        self.uc.mem_write(machine + 8, struct.pack("<31Q", *gp))
        self.uc.mem_write(machine + 256, struct.pack("<3Q", self.uc.reg_read(UC_ARM64_REG_SP),
                         self.uc.reg_read(UC_ARM64_REG_PC), self.uc.reg_read(UC_ARM64_REG_NZCV)))
        fpsimd = machine + 288
        self.uc.mem_write(fpsimd, struct.pack("<4I", 0x46508001, 528,
                         self.uc.reg_read(UC_ARM64_REG_FPSR), self.uc.reg_read(UC_ARM64_REG_FPCR)))
        for i in range(32):
            self.uc.mem_write(fpsimd + 16 + i * 16, self.uc.reg_read(UC_ARM64_REG_Q0 + i).to_bytes(16, "little"))
        self.active_signal_frame = {"context": context, "signal": signal, "fault": fault_address}
        self.uc.reg_write(UC_ARM64_REG_X0, signal)
        self.uc.reg_write(UC_ARM64_REG_X0 + 1, siginfo)
        self.uc.reg_write(UC_ARM64_REG_X0 + 2, context)
        self.uc.reg_write(UC_ARM64_REG_SP, frame)
        self.uc.reg_write(UC_ARM64_REG_X30, SIGNAL_RETURN)
        self.uc.reg_write(UC_ARM64_REG_PC, handler)
        self.event("virtual_signal_delivered", signal=signal, fault=hex(fault_address), handler=hex(handler),
                   context=hex(context), machine_context_offset=176)

    def return_from_virtual_signal(self) -> None:
        record = getattr(self, "active_signal_frame", None)
        if record is None:
            raise ValueError("Signal return without a modeled signal frame")
        machine = record["context"] + 176
        gp = struct.unpack("<31Q", self.uc.mem_read(machine + 8, 31 * 8))
        sp, pc, status = struct.unpack("<3Q", self.uc.mem_read(machine + 256, 24))
        for i in range(29):
            self.uc.reg_write(UC_ARM64_REG_X0 + i, gp[i])
        self.uc.reg_write(UC_ARM64_REG_X29, gp[29])
        self.uc.reg_write(UC_ARM64_REG_X30, gp[30])
        self.uc.reg_write(UC_ARM64_REG_SP, sp)
        self.uc.reg_write(UC_ARM64_REG_NZCV, status)
        self.uc.reg_write(UC_ARM64_REG_PC, pc)
        fpsimd = machine + 288
        magic, size, fpsr, fpcr = struct.unpack("<4I", self.uc.mem_read(fpsimd, 16))
        if (magic, size) != (0x46508001, 528):
            raise ValueError("Signal handler changed the unsupported extended-context layout")
        self.uc.reg_write(UC_ARM64_REG_FPSR, fpsr)
        self.uc.reg_write(UC_ARM64_REG_FPCR, fpcr)
        for i in range(32):
            self.uc.reg_write(UC_ARM64_REG_Q0 + i, int.from_bytes(self.uc.mem_read(fpsimd + 16 + i * 16, 16), "little"))
        self.active_signal_frame = None
        self.event("virtual_signal_returned", signal=record["signal"], fault=hex(record["fault"]), resume_pc=hex(pc))

    def virtual_file(self, path: str) -> bytes | None:
        """Only explicit fixtures and staged analysis inputs; never arbitrary host paths."""
        path = posixpath.normpath(path)
        if path in getattr(self, "virtual_files", {}):
            return self.virtual_files[path]
        if path.startswith("/virtual/data/") and path not in getattr(self, "virtual_directories", set()):
            return None
        proc = path.replace("/proc/self/", "/proc/1234/")
        if path == "/proc/mounts":
            proc = "/proc/1234/mounts"
        fixtures = {
            "/proc/1234/environ": b"ANDROID_ROOT=/system\0ANDROID_DATA=/data\0",
            "/proc/1234/status": b"Name:\tapp_process64\nPid:\t1234\nPPid:\t1\nTracerPid:\t0\nUid:\t10000\t10000\t10000\t10000\n",
            "/proc/1234/cmdline": b"com.com2us.acefishing.normal.freefull.google.global.android.common\0",
            "/proc/1234/mounts": b"/dev/block/dm-0 /system ext4 ro,seclabel 0 0\n",
            "/proc/1234/mem": b"",  # Reads use this emulator's mapped memory only.
            "/dev/urandom": bytes(32),  # Content is generated as a continuous stream in read_fixture.
        }
        if proc == "/proc/1234/maps":
            lines = []
            for segment in self.segments:
                start = (BASE + segment["p_vaddr"]) & ~0xFFF
                end = align(BASE + segment["p_vaddr"] + segment["p_memsz"])
                permissions = "r-xp" if segment["p_flags"] & 1 else "rw-p"
                file_offset = segment["p_offset"] & ~0xFFF
                lines.append(f"{start:016x}-{end:016x} {permissions} {file_offset:08x} 00:01 1000 /virtual/libcompatible.so")
            for image in getattr(self, "platform_images", []):
                for segment in image["segments"]:
                    start = (image["base"] + segment["p_vaddr"]) & ~0xFFF
                    end = align(image["base"] + segment["p_vaddr"] + segment["p_memsz"])
                    if start == end:
                        continue
                    permissions = "r-xp" if segment["p_flags"] & 1 else "rw-p" if segment["p_flags"] & 2 else "r--p"
                    lines.append(f"{start:016x}-{end:016x} {permissions} {segment['p_offset'] & ~0xFFF:08x} 00:01 2000 {image['path']}")
            lines.append(f"{STACK:016x}-{STACK + 0x200000:016x} rw-p 00000000 00:00 0 [stack]")
            return ("\n".join(lines) + "\n").encode()
        if proc in fixtures:
            return fixtures[proc]
        if path in getattr(self, "virtual_directories", set()):
            return b""
        if path == "/virtual/base.apk":
            if not hasattr(self, "apk_fixture_bytes"):
                self.apk_fixture_bytes = (ROOT / ".cache/android/AceFishing_1031.apk").read_bytes()
            return self.apk_fixture_bytes
        if path == "/virtual/game/il2cpp_data/Metadata/global-metadata.dat":
            return (OUT / "inputs/metadata/global-metadata.dat").read_bytes()
        support_path = OUT / "latest-device-support.json"
        if path.startswith(("/apex/", "/system/")) and support_path.is_file():
            support = json.loads(support_path.read_text(encoding="utf-8-sig"))
            aliases = {"/system/lib64/" + name: "/apex/com.android.runtime/lib64/bionic/" + name
                       for name in ("libc.so", "libm.so", "libdl.so")}
            lookup = aliases.get(path, path)
            for item in support["files"]:
                if item.get("captured") and item["remote"] == lookup:
                    return (Path(support["directory"]) / item["file"]).read_bytes()
        basename = path.rsplit("/", 1)[-1]
        allowed = OUT / "inputs" / "arm64-v8a" / basename
        if basename in {"libcompatible.so", "libstub.so", "libil2cpp.so", "libengine.so"} and allowed.is_file():
            return allowed.read_bytes()
        return None

    def open_fixture(self, path: str, flags: int = 0, mode: int = 0o644) -> int:
        path = posixpath.normpath(path)
        data = self.virtual_file(path)
        self.event("virtual_open", path=path, found=data is not None, flags=hex(flags))
        mutable = path.startswith("/virtual/data/")
        if mutable and flags & 0x40:
            if data is not None and flags & 0x80:
                self.uc.mem_write(DATA, struct.pack("<I", 17))
                return -1
            if posixpath.dirname(path) not in getattr(self, "virtual_directories", set()):
                self.uc.mem_write(DATA, struct.pack("<I", 2))
                return -1
            if not hasattr(self, "virtual_files"):
                self.virtual_files = {}
            if not hasattr(self, "virtual_file_modes"):
                self.virtual_file_modes = {}
            self.virtual_file_modes.setdefault(path, mode & 0o7777)
            data = self.virtual_files.setdefault(path, bytearray())
        if data is None or (flags & 3 and not mutable):
            self.uc.mem_write(DATA, struct.pack("<I", 2 if data is None else 13))
            return -1
        if path in getattr(self, "virtual_directories", set()) and flags & 3:
            self.uc.mem_write(DATA, struct.pack("<I", 21))
            return -1
        if mutable and flags & 0x200 and flags & 3:
            data.clear()
        fd = self.next_descriptor
        self.next_descriptor += 1
        self.descriptors[fd] = {"path": path, "data": data, "position": len(data) if flags & 0x400 else 0,
                                "writable": bool(mutable and flags & 3), "append": bool(flags & 0x400)}
        if path.replace("/proc/self/", "/proc/1234/") == "/proc/1234/mem":
            self.descriptors[fd]["kind"] = "memory"
        return fd

    def read_fixture(self, fd: int, count: int) -> bytes | None:
        if fd not in self.descriptors:
            self.uc.mem_write(DATA, struct.pack("<I", 9))
            return None
        record = self.descriptors[fd]
        if record.get("kind") == "memory":
            try:
                piece = bytes(self.uc.mem_read(record["position"], min(count, 0x1000000)))
            except UcError:
                self.uc.mem_write(DATA, struct.pack("<I", 5))  # EIO at an unmapped virtual address
                return None
            record["position"] += len(piece)
            return piece
        if record["path"] == "/dev/urandom":
            length = min(count, 0x1000000)
            blocks = []
            for _ in range((length + 31) // 32):
                blocks.append(hashlib.sha256(f"offline-fixture-{self.urandom_counter}".encode()).digest())
                self.urandom_counter += 1
            record["position"] += length
            return b"".join(blocks)[:length]
        piece = record["data"][record["position"]:record["position"] + min(count, 0x1000000)]
        record["position"] += len(piece)
        return bytes(piece)

    def write_fixture(self, fd: int, data: bytes) -> int:
        record = self.descriptors.get(fd)
        if record is None or not record.get("writable"):
            self.uc.mem_write(DATA, struct.pack("<I", 9))
            return -1
        position = len(record["data"]) if record.get("append") else record["position"]
        end = position + len(data)
        if end > 0x8000000:
            raise ValueError("Virtual cache file exceeds the analysis size limit")
        if end > len(record["data"]):
            record["data"].extend(bytes(end - len(record["data"])))
        record["data"][position:end] = data
        record["position"] = end
        self.event("virtual_cache_write", path=record["path"], bytes=len(data), end=end)
        return len(data)

    def write_stat(self, destination: int, path: str, data: bytes) -> None:
        stat = bytearray(128)
        mode = 0o40700 if path in getattr(self, "virtual_directories", set()) else 0o100400
        if path in getattr(self, "virtual_files", {}):
            mode = 0o100000 | getattr(self, "virtual_file_modes", {}).get(path, 0o644)
        struct.pack_into("<QQIIII", stat, 0, 1, 1000, mode, 1, 10000, 10000)
        struct.pack_into("<q", stat, 48, 0 if path.startswith("/proc/") else len(data))
        struct.pack_into("<i", stat, 56, 4096)
        struct.pack_into("<q", stat, 64, (len(data) + 511) // 512)
        self.uc.mem_write(destination, bytes(stat))

    def on_import(self, uc: Uc, address: int, size: int, _user: object) -> None:
        if address == THREAD_RETURN:
            self.finish_joined_thread(uc.reg_read(UC_ARM64_REG_X0))
            return
        if address == JNI_NATIVE_RETURN:
            frame = self.jni_native_frames.pop()
            result = uc.reg_read(UC_ARM64_REG_X0)
            uc.reg_write(UC_ARM64_REG_X30, frame["return"])
            uc.reg_write(UC_ARM64_REG_PC, frame["return"])
            self.event("jni_native_bridge_return", method=frame["name"], result=hex(result))
            return
        if address == SIGNAL_RETURN:
            self.return_from_virtual_signal()
            return
        name = self.names.get(address)
        if name is None:
            self.stop(f"Unknown import trampoline {address:#x}")
            return
        args = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(8)]
        a, b, c, d = args[:4]
        if name in {"readdir", "closedir"}:
            # The directory handle was created by the real copied opendir.
            # Continue with the matching captured libc implementation so its
            # private DIR layout is not guessed in a Python substitute.
            image_base = 0x5002A000
            data = self.virtual_file("/system/lib64/libc.so")
            library = ELFFile(io.BytesIO(data))
            table = next(s for s in library.iter_segments() if s["p_type"] == "PT_DYNAMIC")
            symbol = next(s for s in table.iter_symbols() if s.name == name)
            segment = next(s for s in library.iter_segments() if s["p_type"] == "PT_LOAD"
                           and s["p_vaddr"] <= symbol["st_value"] < s["p_vaddr"] + s["p_filesz"])
            offset = segment["p_offset"] + symbol["st_value"] - segment["p_vaddr"]
            target = image_base + symbol["st_value"]
            if (bytes(uc.mem_read(image_base, 64)) != data[:64]
                    or bytes(uc.mem_read(target, 32)) != data[offset:offset + 32]):
                self.stop("Copied directory function did not match captured libc")
                return
            self.counts[name] += 1
            self.event("captured_libc_directory_call", name=name, target=hex(target))
            uc.reg_write(UC_ARM64_REG_PC, target)
            return
        if name in {"inflateInit_", "inflateInit2_", "inflate", "inflateEnd", "inflateReset", "inflateReset2", "crc32", "adler32", "uncompress"}:
            if not hasattr(self, "native_zlib_functions"):
                self.prepare_native_zlib()
            target = self.native_zlib_functions.get(name)
            if target is None:
                self.stop("Requested zlib API was not found in the captured library")
                return
            self.counts[name] += 1
            self.event("captured_zlib_call", name=name, address=hex(target))
            uc.reg_write(UC_ARM64_REG_PC, target)
            return
        if name in {"JNI.Env.CallStaticIntMethodV", "JNI.Env.CallStaticBooleanMethodV", "JNI.Env.CallStaticObjectMethodV"}:
            member = self.jni_objects.get(c, {})
            if member.get("signature", "").startswith("()"):
                actual = next((row for row in self.jni_methods
                               if row["owner"]["name"] == member.get("owner", {}).get("name")
                               and row["name"] == member.get("name") and row["signature"] == member.get("signature")), None)
                if actual:
                    if not hasattr(self, "jni_native_frames"):
                        self.jni_native_frames = []
                    self.jni_native_frames.append({"return": uc.reg_read(UC_ARM64_REG_X30), "name": actual["name"]})
                    uc.reg_write(UC_ARM64_REG_X0, a)
                    uc.reg_write(UC_ARM64_REG_X0 + 1, b)
                    uc.reg_write(UC_ARM64_REG_X30, JNI_NATIVE_RETURN)
                    uc.reg_write(UC_ARM64_REG_PC, int(actual["address"], 16))
                    self.event("jni_native_bridge_call", owner=actual["owner"]["name"], method=actual["name"], address=actual["address"])
                    return
        self.counts[name] += 1
        self.event("import", name=name, args=[hex(x) for x in args[:4]], caller=hex(uc.reg_read(UC_ARM64_REG_X30) - BASE))
        try:
            if name.startswith("JNI."):
                result = self.modeled_jni(name, args)
            elif name == "calloc":
                result = self.allocate(a * b)
                uc.mem_write(result, bytes(a * b))
            elif name == "malloc":
                result = self.allocate(a)
            elif name == "realloc":
                result = self.allocate(b)
                if a:
                    uc.mem_write(result, bytes(uc.mem_read(a, min(self.allocations.get(a, 0), b))))
                    self.release(a)
            elif name == "posix_memalign":
                if b < 8 or b & (b - 1):
                    result = 22
                else:
                    pointer = align(self.allocate(c + b), b)
                    self.allocations[pointer] = c
                    uc.mem_write(a, struct.pack("<Q", pointer))
                    result = 0
            elif name == "free":
                self.release(a)
                result = 0
            elif name in {"memcpy", "memmove", "__memmove_chk"}:
                if c > 0x1000000:
                    raise ValueError("Unreasonable modeled copy size")
                uc.mem_write(a, bytes(uc.mem_read(b, c)))
                result = a
            elif name == "memset":
                if c > 0x1000000:
                    raise ValueError("Unreasonable modeled memset size")
                uc.mem_write(a, bytes([b & 255]) * c)
                result = a
            elif name in {"strlen", "__strlen_chk"}:
                result = len(self.cstring(a))
            elif name == "mkdir":
                path = posixpath.normpath(self.cstring(a).decode("utf-8", errors="replace"))
                if not path.startswith("/virtual/data/"):
                    raise ValueError("Directory creation is outside the declared virtual application data")
                if path in self.virtual_directories:
                    uc.mem_write(DATA, struct.pack("<I", 17))
                    result = -1
                elif posixpath.dirname(path) not in self.virtual_directories:
                    uc.mem_write(DATA, struct.pack("<I", 2))
                    result = -1
                else:
                    self.virtual_directories.add(path)
                    self.event("virtual_cache_directory_created", path=path)
                    result = 0
            elif name in {"remove", "rmdir"}:
                path = posixpath.normpath(self.cstring(a).decode("utf-8", errors="strict"))
                if not path.startswith("/virtual/data/"):
                    raise ValueError("Virtual remove is limited to emulator-owned application cache")
                if path in getattr(self, "virtual_files", {}):
                    if name == "rmdir":
                        uc.mem_write(DATA, struct.pack("<I", 20))
                        self.return_value(-1)
                        return
                    # ART mappings remain alive after unlinking their source.
                    for obj in getattr(self, "jni_objects", {}).values():
                        if obj.get("kind") == "dex_file" and obj.get("path") == path:
                            obj.setdefault("data", bytes(self.virtual_files[path]))
                    del self.virtual_files[path]
                    getattr(self, "virtual_file_modes", {}).pop(path, None)
                    self.event("virtual_cache_file_removed", path=path)
                    result = 0
                elif path in getattr(self, "virtual_directories", set()):
                    children = self.virtual_directories | set(getattr(self, "virtual_files", {}))
                    if any(posixpath.dirname(item) == path for item in children):
                        uc.mem_write(DATA, struct.pack("<I", 39))
                        result = -1
                    else:
                        self.virtual_directories.remove(path)
                        self.event("virtual_cache_directory_removed", path=path)
                        result = 0
                else:
                    uc.mem_write(DATA, struct.pack("<I", 2))
                    result = -1
            elif name in {"write", "__write_chk"}:
                if c > 0x1000000:
                    raise ValueError("Virtual write exceeds the bounded transfer size")
                result = self.write_fixture(a, bytes(uc.mem_read(b, c)))
            elif name == "atof":
                text = self.cstring(a).decode("ascii").lstrip(" \t\r\n\v\f")
                match = re.match(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", text)
                if text.lower().startswith(("inf", "nan", "+inf", "-inf", "0x", "+0x", "-0x")):
                    raise ValueError("Non-decimal atof input requires a complete strtod model")
                number = float(match.group()) if match else 0.0
                uc.reg_write(UC_ARM64_REG_D0, struct.unpack("<Q", struct.pack("<d", number))[0])
                result = 0  # Floating return is in D0 under AAPCS64.
            elif name == "strcmp":
                aa, bb = self.cstring(a), self.cstring(b)
                result = (aa > bb) - (aa < bb)
            elif name == "memcmp":
                aa, bb = bytes(uc.mem_read(a, c)), bytes(uc.mem_read(b, c))
                result = (aa > bb) - (aa < bb)
            elif name == "mprotect":
                result = 0  # Image mappings already allow writes in this analysis model.
            elif name == "madvise" and c == 12:  # MADV_DONTDUMP has no effect in this emulator.
                result = 0
            elif name in {"__cxa_atexit", "__cxa_finalize"}:
                result = 0
            elif name == "srand":
                self.random_state = a & 0x7FFFFFFF
                result = 0
            elif name == "rand":
                # A deterministic C rand contract, not a claim of bionic equivalence.
                self.random_state = (1103515245 * self.random_state + 12345) & 0x7FFFFFFF
                result = self.random_state
            elif name == "getauxval":
                result = 4096 if a == 6 else 0
            elif name == "getpagesize":
                result = 4096
            elif name == "__errno":
                result = DATA
            elif name == "getpid":
                result = 1234
            elif name == "gettid":
                result = self.current_virtual_tid()
            elif name == "getuid":
                result = 10000
            elif name == "syscall" and a in {172, 178}:
                result = 1234 if a == 172 else self.current_virtual_tid()
            elif name == "syscall" and a in {174, 175, 176, 177}:
                result = 10000
            elif name == "pthread_self":
                tls = uc.reg_read(UC_ARM64_REG_TPIDR_EL0)
                result = struct.unpack("<Q", uc.mem_read(tls + 8, 8))[0]
            elif name == "pthread_create":
                if not hasattr(self, "pending_threads"):
                    self.pending_threads = []
                handle = self.allocate(0x1000)
                tid = 1235 + len(self.pending_threads)
                uc.mem_write(handle + 0x10, struct.pack("<I", tid))
                uc.mem_write(a, struct.pack("<Q", handle))
                record = {"handle": hex(handle), "tid": tid, "entry": hex(c), "argument": hex(d), "executed": False}
                self.pending_threads.append(record)
                self.event("modeled_pending_thread", **record, schedule="Parent continues before worker is scheduled")
                result = 0
            elif name in {"pthread_detach", "pthread_join"}:
                thread = next((t for t in getattr(self, "pending_threads", []) if int(t["handle"], 16) == a), None)
                if thread is None:
                    raise ValueError("Thread operation on an unmodeled handle")
                if name == "pthread_join":
                    if not thread.get("executed"):
                        self.schedule_joined_thread(thread, b)
                        return
                    if b:
                        uc.mem_write(b, struct.pack("<Q", int(thread["return"], 16)))
                    self.return_value(0)
                    return
                thread["detached"] = True
                result = 0
            elif name == "pthread_exit":
                self.finish_joined_thread(a)
                return
            elif name in {"pthread_key_create", "pthread_key_delete", "pthread_setspecific", "pthread_getspecific"}:
                if not hasattr(self, "thread_keys"):
                    self.thread_keys, self.thread_key_values, self.next_thread_key = {}, {}, 0
                if name == "pthread_key_create":
                    key = self.next_thread_key
                    self.next_thread_key += 1
                    self.thread_keys[key] = b
                    uc.mem_write(a, struct.pack("<I", key))
                    result = 0
                elif name == "pthread_key_delete":
                    result = 0 if a in self.thread_keys else 22
                    self.thread_keys.pop(a, None)
                    self.thread_key_values.pop(a, None)
                elif name == "pthread_setspecific":
                    result = 0 if a in self.thread_keys else 22
                    if result == 0:
                        self.thread_key_values[a] = b
                else:
                    result = self.thread_key_values.get(a, 0)
            elif name in {"pthread_condattr_init", "pthread_condattr_destroy", "pthread_condattr_setclock", "pthread_condattr_getclock"}:
                if name == "pthread_condattr_init":
                    uc.mem_write(a, bytes(4))
                elif name == "pthread_condattr_setclock":
                    if b not in {0, 1}:
                        raise ValueError("Unsupported condition-variable clock")
                    uc.mem_write(a, struct.pack("<I", b))
                elif name == "pthread_condattr_getclock":
                    uc.mem_write(b, bytes(uc.mem_read(a, 4)))
                result = 0
            elif name in {"pthread_cond_init", "pthread_cond_destroy", "pthread_cond_signal", "pthread_cond_broadcast"}:
                if name == "pthread_cond_init":
                    uc.mem_write(a, bytes(4))
                result = 0
            elif name == "sigaction":
                if not hasattr(self, "signal_action_records"):
                    self.signal_action_records = {}
                if c:
                    uc.mem_write(c, self.signal_action_records.get(a, bytes(32)))
                if b:
                    action = bytes(uc.mem_read(b, 32))
                    # Android arm64 bionic: flags at +0, handler at +8.
                    handler = struct.unpack_from("<Q", action, 8)[0]
                    self.signal_actions[a] = handler
                    self.signal_action_records[a] = action
                    self.event("modeled_signal_registration", signal=a, handler=hex(handler),
                               flags=hex(struct.unpack_from("<I", action)[0]))
                result = 0
            elif name == "sigaltstack":
                previous = getattr(self, "alternate_signal_stack", struct.pack("<Qi4xQ", 0, 2, 0))
                if b:
                    uc.mem_write(b, previous)
                if a:
                    current = bytes(uc.mem_read(a, 24))
                    stack_pointer, flags, length = struct.unpack("<Qi4xQ", current)
                    if flags not in {0, 2, -2147483648}:
                        raise ValueError("Unmodeled alternate signal-stack flags")
                    if flags != 2 and length < 2048:
                        raise ValueError("Invalid alternate signal-stack size")
                    self.alternate_signal_stack = current
                    self.event("modeled_signal_stack", pointer=hex(stack_pointer), flags=flags, bytes=length)
                result = 0
            elif name == "sigemptyset":
                uc.mem_write(a, bytes(8))  # Verified against the captured arm64 libc implementation.
                result = 0
            elif name in {"time", "clock"}:
                result = 1700000000
                if name == "time" and a:
                    uc.mem_write(a, struct.pack("<Q", result))
            elif name == "clock_gettime":
                uc.mem_write(b, struct.pack("<QQ", 1700000000, 0))
                result = 0
            elif name == "__system_property_get":
                key = self.cstring(a).decode("ascii", errors="replace")
                defaults = {"ro.debuggable": "0", "ro.build.version.sdk": "36", "ro.product.cpu.abi": "arm64-v8a", "ro.build.version.codename": "REL"}
                value = self.captured_properties.get(key, defaults.get(key, "")).encode()
                uc.mem_write(b, value + b"\0")
                shown = "[omitted]" if re.search("serial|imei|uuid|deviceid", key, re.I) else value.decode()
                self.event("modeled_property", key=key, value=shown, from_captured_properties=key in self.captured_properties)
                result = len(value)
            elif name == "getenv":
                key = self.cstring(a).decode("ascii", errors="replace")
                self.event("synthetic_environment_lookup", key=key, exists=key in self.environment)
                if key in self.environment:
                    if key not in self.environment_pointers:
                        value = self.environment[key].encode() + b"\0"
                        ptr = self.allocate(len(value))
                        uc.mem_write(ptr, value)
                        self.environment_pointers[key] = ptr
                    result = self.environment_pointers[key]
                else:
                    result = 0
            elif name == "unsetenv":
                self.environment.pop(self.cstring(a).decode("ascii", errors="replace"), None)
                result = 0
            elif name in {"open", "__open_2"}:
                result = self.open_fixture(self.cstring(a).decode("utf-8", errors="replace"), b)
            elif name == "dup":
                if a not in self.descriptors:
                    uc.mem_write(DATA, struct.pack("<I", 9))
                    result = -1
                else:
                    result = self.next_descriptor
                    self.next_descriptor += 1
                    self.descriptors[result] = self.descriptors[a]
                    self.event("virtual_descriptor_duplicated", source=a, duplicate=result)
            elif name in {"mmap", "mmap64"}:
                descriptor, offset = args[4:6]
                if a or not 0 < b <= 0x8000000 or d not in {1, 2} or offset & 0xFFF:
                    raise ValueError("File mmap requires a bounded non-fixed ordinary file mapping")
                record = self.descriptors.get(descriptor)
                if record is None:
                    uc.mem_write(DATA, struct.pack("<I", 9))
                    result = -1
                elif record.get("kind") or record["path"] in getattr(self, "virtual_directories", set()):
                    raise ValueError("File mmap requires an ordinary staged file descriptor")
                else:
                    length = align(b)
                    result = self.next_mapping
                    self.next_mapping += length + 0x1000
                    if self.next_mapping >= HOOKS:
                        raise ValueError("Virtual file mapping exceeds the reserved address range")
                    uc.mem_map(result, length)
                    data = bytes(record["data"][offset:offset + b])
                    if data:
                        uc.mem_write(result, data)
                    self.anonymous_mappings.append((result, length))
                    self.event("virtual_file_mapping", path=record["path"], address=hex(result), bytes=b,
                               offset=offset, protection=hex(c), flags=hex(d), sha256=hashlib.sha256(data).hexdigest())
            elif name in {"read", "__read_chk"}:
                piece = self.read_fixture(a, c)
                if piece:
                    uc.mem_write(b, piece)
                result = -1 if piece is None else len(piece)
            elif name == "close":
                result = 0 if self.descriptors.pop(a, None) is not None else -1
            elif name == "fstat":
                record = self.descriptors.get(a)
                if record is None:
                    uc.mem_write(DATA, struct.pack("<I", 9))
                    result = -1
                else:
                    self.write_stat(b, record["path"], record["data"])
                    result = 0
            elif name in {"stat", "lstat"}:
                path = self.cstring(a).decode("utf-8", errors="replace")
                data = self.virtual_file(path)
                result = -1 if data is None else 0
                if data is not None:
                    self.write_stat(b, path, data)
            elif name == "access":
                result = 0 if self.virtual_file(self.cstring(a).decode("utf-8", errors="replace")) is not None else -1
            elif name == "fdopen":
                if a not in self.descriptors:
                    result = 0
                else:
                    result = self.allocate(0x100)
                    self.streams[result] = a
            elif name == "fgets":
                fd = self.streams.get(c)
                if fd not in self.descriptors or b <= 1:
                    result = 0
                else:
                    record = self.descriptors[fd]
                    remain = record["data"][record["position"]:]
                    length = min(b - 1, remain.find(b"\n") + 1 if b"\n" in remain else len(remain))
                    piece = self.read_fixture(fd, length) or b""
                    if piece:
                        uc.mem_write(a, piece + b"\0")
                    result = a if piece else 0
            elif name == "fclose":
                self.descriptors.pop(self.streams.pop(a, -1), None)
                result = 0
            elif name == "feof":
                record = self.descriptors.get(self.streams.get(a, -1))
                result = 1 if record is None or record["position"] >= len(record["data"]) else 0
            elif name == "fileno":
                result = self.streams.get(a, -1)
            elif name == "fcntl" and b in {1, 2, 3, 4}:
                result = 0
            elif name == "strstr":
                position = self.cstring(a).find(self.cstring(b))
                result = a + position if position >= 0 else 0
            elif name == "dlopen":
                requested = self.cstring(a).decode("utf-8", errors="replace") if a else None
                basename = requested.rsplit("/", 1)[-1] if requested else None
                if basename == "libcompatible.so":
                    result = BASE
                else:
                    image = next((image for image in getattr(self, "platform_images", [])
                                  if (requested is None and image["path"] == "/virtual/libil2cpp.so") or
                                  (basename and image["path"].rsplit("/", 1)[-1] == basename)), None)
                    if image is None:
                        raise ValueError(f"dlopen requires another verified library image: {requested}")
                    result = image["base"]
                self.event("modeled_dlopen_existing_image", requested=requested, handle=hex(result), flags=hex(b))
            elif name == "dladdr":
                symbol_name = self.names.get(a)
                image = next((x for x in getattr(self, "platform_images", []) if x["base"] <= a < x["base"] + x["bytes"]), None)
                symbol_address = a
                if image is None and symbol_name:
                    # Hook addresses are synthetic aliases for captured platform
                    # exports. Report that export's owning image explicitly.
                    owned = self.platform_export_owner(symbol_name)
                    if owned:
                        image, symbol_address = owned
                if image is None:
                    result = 0
                else:
                    def stored_string(value):
                        encoded = value.encode() + b"\0"
                        pointer = self.allocate(len(encoded))
                        uc.mem_write(pointer, encoded)
                        return pointer
                    filename = stored_string(image["path"])
                    named = stored_string(symbol_name) if symbol_name else 0
                    uc.mem_write(b, struct.pack("<4Q", filename, image["base"], named, symbol_address))
                    self.event("modeled_dladdr", address=hex(a), image=image["path"], symbol=symbol_name,
                               canonical_export_address=hex(symbol_address), synthetic_alias=a != symbol_address)
                    result = 1
            elif name == "dlsym":
                symbol = self.cstring(b).decode("ascii", errors="replace")
                self.event("dynamic_symbol_lookup", name=symbol)
                if a == BASE:
                    exported = json.loads((OUT / "emulated-loader-constructor-complete" / "function-symbols.json").read_text(encoding="utf-8"))
                    own = next((s for s in exported if s["name"] == symbol), None)
                    result = BASE + int(own["offset"], 16) if own else self.dynamic_symbol(symbol)
                else:
                    result = self.dynamic_symbol(symbol)
            elif name == "dlerror":
                result = 0
            elif name in {"__android_log_print", "__android_log_write"}:
                tag = self.cstring(b).decode("utf-8", errors="replace")
                fmt = self.cstring(c).decode("utf-8", errors="replace")
                rendered = bytearray()
                position, argument = 0, 3
                if name == "__android_log_write":
                    rendered.extend(fmt.encode())
                else:
                    for match in re.finditer(r"%[%s]", fmt):
                        if "%" in fmt[position:match.start()]:
                            raise ValueError("Unmodeled Android logging format")
                        rendered.extend(fmt[position:match.start()].encode())
                        if match.group() == "%%":
                            rendered.extend(b"%")
                        else:
                            if argument >= len(args):
                                raise ValueError("Android log stack arguments require an ABI model")
                            rendered.extend(self.cstring(args[argument]) if args[argument] else b"(null)")
                            argument += 1
                        position = match.end()
                    if "%" in fmt[position:]:
                        raise ValueError("Unmodeled Android logging format")
                    rendered.extend(fmt[position:].encode())
                self.event("modeled_android_log", priority=a, tag=tag, message=rendered[:512].decode("utf-8", errors="replace"))
                result = len(rendered)
            elif name == "printf":
                format_text = self.cstring(a).decode("utf-8", errors="replace")
                rendered = bytearray()
                position, argument_index = 0, 1
                numeric_values = []
                for match in re.finditer(r"%(?:%|[duxs])", format_text):
                    if "%" in format_text[position:match.start()]:
                        raise ValueError(f"Unmodeled printf format: {format_text}")
                    rendered.extend(format_text[position:match.start()].encode())
                    conversion = match.group()[-1]
                    if conversion == "%":
                        rendered.extend(b"%")
                    else:
                        if argument_index >= 8:
                            raise ValueError("printf stack arguments need an explicit ABI model")
                        value = args[argument_index]
                        argument_index += 1
                        if conversion == "s":
                            rendered.extend(self.cstring(value) if value else b"(null)")
                        else:
                            value &= 0xFFFFFFFF
                            if conversion == "d" and value >= 0x80000000:
                                value -= 1 << 32
                            numeric_values.append(value)
                            rendered.extend((format(value, "x") if conversion == "x" else str(value)).encode())
                    position = match.end()
                if "%" in format_text[position:]:
                    raise ValueError(f"Unmodeled printf format: {format_text}")
                rendered.extend(format_text[position:].encode())
                self.event("modeled_printf", format=format_text, numeric_arguments=numeric_values, result_bytes=len(rendered))
                result = len(rendered)
            elif name == "vsnprintf":
                format_text = self.cstring(c).decode("utf-8", errors="replace")
                stack, gr_top, vr_top, gr_offset, vr_offset = struct.unpack("<QQQii", uc.mem_read(d, 32))
                rendered = bytearray()
                position = 0
                for match in re.finditer(r"%[%s]", format_text):
                    if "%" in format_text[position:match.start()]:
                        raise ValueError(f"Unmodeled printf format: {format_text}")
                    rendered.extend(format_text[position:match.start()].encode())
                    if match.group() == "%%":
                        rendered.extend(b"%")
                    else:
                        if gr_offset < 0:
                            argument = struct.unpack("<Q", uc.mem_read(gr_top + gr_offset, 8))[0]
                            gr_offset += 8
                        else:
                            argument = struct.unpack("<Q", uc.mem_read(stack, 8))[0]
                            stack += 8
                        rendered.extend(self.cstring(argument) if argument else b"(null)")
                    position = match.end()
                if "%" in format_text[position:]:
                    raise ValueError(f"Unmodeled printf format: {format_text}")
                rendered.extend(format_text[position:].encode())
                if b:
                    uc.mem_write(a, bytes(rendered[:b - 1]) + b"\0")
                self.event("modeled_format", format=format_text, result_bytes=len(rendered))
                result = len(rendered)
            elif name.startswith("pthread_mutex_"):
                result = 0  # Single-thread constructor model, no host mutex operations.
            else:
                self.stop(f"Unmodeled import: {name}")
                return
            self.return_value(result)
        except (ValueError, UcError) as exc:
            self.stop(f"Import model {name}: {exc}")

    def on_invalid(self, uc: Uc, access: int, address: int, size: int, value: int, _user: object) -> bool:
        self.event("invalid_memory", access=access, address=hex(address), size=size,
                   pc=hex(uc.reg_read(UC_ARM64_REG_PC)), lr=hex(uc.reg_read(UC_ARM64_REG_X30)))
        self.reason = f"Unmapped memory at {address:#x}"
        return False

    def on_interrupt(self, uc: Uc, interrupt: int, _user: object) -> None:
        self.pending_syscall = False
        if interrupt == 2:
            pc = uc.reg_read(UC_ARM64_REG_PC)
            instruction = struct.unpack("<I", uc.mem_read(pc - 4, 4))[0]
            if instruction & 0xFFE0001F == 0xD4000001:
                marker = (instruction >> 5) & 0xFFFF
                original = HOOKS + (marker - 0x8000) * 16
                if 0x8000 <= marker < 0x9000 and original in self.names:
                    self.event("copied_import_trampoline", original=hex(original), name=self.names[original], copied_pc=hex(pc - 4))
                    self.on_import(uc, original, 4, _user)
                    return
        number = uc.reg_read(UC_ARM64_REG_X8)
        args = [uc.reg_read(UC_ARM64_REG_X0 + i) for i in range(6)]
        self.event("interrupt", number=interrupt, syscall=number,
                   args=[hex(x) for x in args], pc=hex(uc.reg_read(UC_ARM64_REG_PC)))
        if number in {48, 53, 56, 78, 79}:
            try:
                self.event("syscall_path", syscall=number, path=self.cstring(args[1]).decode("utf-8", errors="replace"))
            except (ValueError, UcError):
                pass
        if interrupt == 2 and number == 48:  # faccessat in the explicit read-only fixture filesystem
            path = self.cstring(args[1]).decode("utf-8", errors="replace")
            exists = self.virtual_file(path) is not None
            directory = path in getattr(self, "virtual_directories", set())
            error = 2 if not exists else 13 if args[2] & 3 and not directory else 0
            uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - error if error else 0)
        elif interrupt == 2 and number == 53:  # fchmodat, emulator-owned cache only
            path = posixpath.normpath(self.cstring(args[1]).decode("utf-8", errors="strict"))
            if not path.startswith("/"):
                self.pending_syscall = True
                self.stop("Relative fchmodat requires a modeled directory descriptor")
                return
            if path not in getattr(self, "virtual_files", {}):
                error = 2 if self.virtual_file(path) is None else 30
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - error)
            else:
                if not hasattr(self, "virtual_file_modes"):
                    self.virtual_file_modes = {}
                self.virtual_file_modes[path] = args[2] & 0o7777
                self.event("virtual_cache_chmod", path=path, mode=oct(args[2] & 0o7777))
                uc.reg_write(UC_ARM64_REG_X0, 0)
        elif interrupt == 2 and number == 134 and args[3] == 8:  # kernel rt_sigaction
            if not hasattr(self, "kernel_signal_actions"):
                self.kernel_signal_actions = {}
            if args[2]:
                uc.mem_write(args[2], self.kernel_signal_actions.get(args[0], bytes(32)))
            if args[1]:
                action = bytes(uc.mem_read(args[1], 32))
                handler, flags, restorer, mask = struct.unpack("<4Q", action)
                self.kernel_signal_actions[args[0]] = action
                self.signal_actions[args[0]] = handler
                self.event("modeled_kernel_signal_registration", signal=args[0], handler=hex(handler),
                           flags=hex(flags), restorer=hex(restorer), mask=hex(mask))
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif interrupt == 2 and number == 163 and args[0] == 7:  # getrlimit(RLIMIT_NOFILE)
            uc.mem_write(args[1], struct.pack("<QQ", 65536, 65536))
            uc.reg_write(UC_ARM64_REG_X0, 0)
            self.event("modeled_descriptor_limit", soft=65536, hard=65536, scope="Explicit virtual descriptor-table limit")
        elif interrupt == 2 and number == 61:  # getdents64, virtual private directories only
            record = self.descriptors.get(args[0])
            if record is None:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 9)
            elif record["path"] not in getattr(self, "virtual_directories", set()):
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 20)
            else:
                directory = record["path"]
                children = {posixpath.basename(path): path in self.virtual_directories
                            for path in self.virtual_directories | set(getattr(self, "virtual_files", {}))
                            if posixpath.dirname(path) == directory and path != directory}
                entries = [(".", True), ("..", True), *sorted(children.items())]
                index, output = record.get("directory_index", 0), bytearray()
                while index < len(entries):
                    name, is_directory = entries[index]
                    encoded = name.encode("utf-8") + b"\0"
                    length = align(19 + len(encoded), 8)
                    if len(output) + length > args[2]:
                        break
                    entry = struct.pack("<QqHB", 1000 + index, index + 1, length, 4 if is_directory else 8) + encoded
                    output.extend(entry + bytes(length - len(entry)))
                    index += 1
                if not output and index < len(entries):
                    uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 22)
                else:
                    uc.mem_write(args[1], bytes(output)) if output else None
                    record["directory_index"] = index
                    uc.reg_write(UC_ARM64_REG_X0, len(output))
                    self.event("virtual_directory_read", path=directory, entries=index, bytes=len(output))
        elif interrupt == 2 and number == 26:  # inotify_init1 in the generic ARM64 syscall ABI
            if args[0] & ~0x80800:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 22)
            else:
                fd = self.next_descriptor
                self.next_descriptor += 1
                self.descriptors[fd] = {"kind": "inotify", "path": "virtual-inotify", "data": b"", "position": 0,
                                        "nonblocking": bool(args[0] & 0x800), "watches": {}}
                self.event("modeled_inotify_descriptor", fd=fd, flags=hex(args[0]))
                uc.reg_write(UC_ARM64_REG_X0, fd)
        elif interrupt == 2 and number == 29 and args[0] == 0:  # ioctl on synthetic non-terminal stdin
            uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 25)  # ENOTTY
            self.event("modeled_stdin_ioctl", request=hex(args[1]), result="ENOTTY")
        elif interrupt == 2 and number == 220 and args[0] == 0x1200011 and args[1:4] == [0, 0, 0]:
            # Android fork's exact clone flags: save the child's independent
            # emulator state, then let the parent run first. No host fork occurs.
            if not hasattr(self, "pending_processes"):
                self.pending_processes = []
            child_pid = 2234 + len(self.pending_processes)
            child_path = self.output_directory / f"fork-{child_pid}.checkpoint.private.pkl.gz"
            self.output_directory.mkdir(exist_ok=True)
            old_tid = bytes(uc.mem_read(args[4], 4)) if args[4] else None
            if old_tid is not None:
                uc.mem_write(args[4], struct.pack("<I", child_pid))
            uc.reg_write(UC_ARM64_REG_X0, 0)
            self.save_checkpoint(child_path)
            if old_tid is not None:
                uc.mem_write(args[4], old_tid)
            record = {"pid": child_pid, "checkpoint": str(child_path), "executed": False}
            self.pending_processes.append(record)
            uc.reg_write(UC_ARM64_REG_X0, child_pid)
            self.event("modeled_pending_process", **record, schedule="Parent continues first; child's state preserved")
        elif interrupt == 2 and number == 59:  # pipe2: an in-memory pair, never host IPC
            first = self.next_descriptor
            self.next_descriptor += 2
            pipe = {"buffer": bytearray(), "read_open": True, "write_open": True}
            for endpoint, mode in [(first, "read"), (first + 1, "write")]:
                self.descriptors[endpoint] = {"kind": "pipe", "mode": mode, "pipe": pipe, "flags": args[1]}
            uc.mem_write(args[0], struct.pack("<ii", first, first + 1))
            uc.reg_write(UC_ARM64_REG_X0, 0)
            self.event("modeled_pipe", read_fd=first, write_fd=first+1)
        elif interrupt == 2 and number == 222 and args[3] & 0x20:  # anonymous mmap
            length = align(args[1])
            if not 0 < length <= 0x8000000 or args[3] & 0x10 or self.next_mapping + length >= HOOKS:
                self.pending_syscall = True
                self.stop("Unmodeled fixed-address or large mmap")
                return
            address = self.next_mapping
            self.next_mapping += length + 0x1000
            uc.mem_map(address, length)
            self.anonymous_mappings.append((address, length))
            self.install_captured_libc_hooks(address, length)
            uc.reg_write(UC_ARM64_REG_X0, address)
        elif interrupt == 2 and number == 226:  # mprotect; all modeled mappings are writable
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif interrupt == 2 and number == 215:  # munmap
            begin, end = args[0], args[0] + align(args[1])
            uc.mem_unmap(begin, end - begin)
            remaining = []
            for start, length in self.anonymous_mappings:
                stop = start + length
                if stop <= begin or start >= end:
                    remaining.append((start, length))
                else:
                    if start < begin:
                        remaining.append((start, begin - start))
                    if stop > end:
                        remaining.append((end, stop - end))
            self.anonymous_mappings = remaining
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif interrupt == 2 and number == 167 and args[0] in {3, 4}:  # prctl dumpability
            if args[0] == 4:
                self.dumpable = int(bool(args[1]))
                uc.reg_write(UC_ARM64_REG_X0, 0)
            else:
                uc.reg_write(UC_ARM64_REG_X0, self.dumpable)
        elif interrupt == 2 and number in {56, 79}:  # openat / newfstatat
            path = self.cstring(args[1]).decode("utf-8", errors="replace")
            if number == 56:
                descriptor = self.open_fixture(path, args[2], args[3])
                error = struct.unpack("<I", uc.mem_read(DATA, 4))[0]
                uc.reg_write(UC_ARM64_REG_X0, descriptor if descriptor >= 0 else (1 << 64) - error)
                return
            data = self.virtual_file(path)
            if data is None:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 2)  # ENOENT in the explicit virtual filesystem
                self.event("virtual_file_missing", path=path)
            elif number == 79:
                self.write_stat(args[2], path, data)
                uc.reg_write(UC_ARM64_REG_X0, 0)
            elif args[2] & 3:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 13)  # fixture filesystem is read-only
            else:
                uc.reg_write(UC_ARM64_REG_X0, self.open_fixture(path, args[2]))
        elif interrupt == 2 and number == 67 and args[0] in self.descriptors:  # pread64
            record = self.descriptors[args[0]]
            previous = record.get("position", 0)
            record["position"] = args[3]
            piece = self.read_fixture(args[0], args[2])
            record["position"] = previous
            if piece is None:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 5)
            else:
                if piece:
                    uc.mem_write(args[1], piece)
                uc.reg_write(UC_ARM64_REG_X0, len(piece))
        elif interrupt == 2 and number == 63:  # read
            if args[0] not in self.descriptors:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 9)  # EBADF
            else:
                record = self.descriptors[args[0]]
                if record.get("kind") == "pipe":
                    if record["mode"] != "read":
                        uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 9)
                        return
                    if not record["pipe"]["buffer"] and record["pipe"]["write_open"]:
                        self.pending_syscall = True
                        self.stop("Virtual pipe read would block; peer execution is not modeled")
                        return
                    piece = bytes(record["pipe"]["buffer"][:args[2]])
                    del record["pipe"]["buffer"][:len(piece)]
                    if piece:
                        uc.mem_write(args[1], piece)
                    uc.reg_write(UC_ARM64_REG_X0, len(piece))
                    return
                piece = self.read_fixture(args[0], args[2])
                if piece is None:
                    uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 5)
                    return
                if piece:
                    uc.mem_write(args[1], piece)
                uc.reg_write(UC_ARM64_REG_X0, len(piece))
        elif interrupt == 2 and number == 57:  # close
            record = self.descriptors.pop(args[0], None)
            if record and record.get("kind") == "pipe":
                record["pipe"][record["mode"] + "_open"] = False
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif interrupt == 2 and number == 64 and args[0] in self.descriptors:
            record = self.descriptors[args[0]]
            if record.get("writable"):
                if args[2] > 0x1000000:
                    self.pending_syscall = True
                    self.stop("Virtual cache write exceeds the bounded transfer size")
                    return
                written = self.write_fixture(args[0], bytes(uc.mem_read(args[1], args[2])))
                uc.reg_write(UC_ARM64_REG_X0, written)
                return
            if record.get("kind") != "pipe" or record.get("mode") != "write":
                self.pending_syscall = True
                self.stop("Unmodeled virtual descriptor write")
                return
            if not record["pipe"]["read_open"]:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 32)
            else:
                record["pipe"]["buffer"].extend(uc.mem_read(args[1], args[2]))
                uc.reg_write(UC_ARM64_REG_X0, args[2])
        elif interrupt == 2 and number == 80:  # fstat
            if args[0] not in self.descriptors:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 9)  # EBADF
            else:
                record = self.descriptors[args[0]]
                self.write_stat(args[1], record["path"], record["data"])
                uc.reg_write(UC_ARM64_REG_X0, 0)
        elif interrupt == 2 and number == 62 and args[0] in self.descriptors:  # lseek
            record = self.descriptors[args[0]]
            origins = {0: 0, 1: record["position"], 2: len(record["data"])}
            signed_offset = args[1] if args[1] < (1 << 63) else args[1] - (1 << 64)
            if args[2] not in origins or origins.get(args[2], 0) + signed_offset < 0:
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - 22)
                self.event("invalid_virtual_lseek", fd=args[0], offset=hex(args[1]), whence=args[2])
            else:
                record["position"] = origins[args[2]] + signed_offset
                uc.reg_write(UC_ARM64_REG_X0, record["position"])
        elif interrupt == 2 and number == 78:  # readlinkat, only explicit virtual aliases
            path = self.cstring(args[1]).decode("utf-8", errors="replace")
            aliases = {"/system/lib64/" + name: "/apex/com.android.runtime/lib64/bionic/" + name
                       for name in ("libc.so", "libm.so", "libdl.so")}
            if path in aliases:
                target = aliases[path].encode()[:args[3]]
                uc.mem_write(args[2], target)
                uc.reg_write(UC_ARM64_REG_X0, len(target))
            else:
                error = 22 if self.virtual_file(path) is not None else 2
                uc.reg_write(UC_ARM64_REG_X0, (1 << 64) - error)
        elif interrupt == 2 and number in {172, 178}:
            uc.reg_write(UC_ARM64_REG_X0, 1234 if number == 172 else self.current_virtual_tid())
        elif interrupt == 2 and number in {174, 175, 176, 177}:
            uc.reg_write(UC_ARM64_REG_X0, 10000)
        else:
            self.pending_syscall = interrupt == 2
            self.stop(f"Unmodeled interrupt/syscall: {interrupt}/{number}")

    def on_image_write(self, uc: Uc, access: int, address: int, size: int, value: int, _user: object) -> None:
        self.dirty_pages.add((address - BASE) & ~0xFFF)

    def setup_jni(self) -> None:
        if not hasattr(self, "platform_images"):
            self.initialize_platform_images()
        for address in self.hooks.values():
            self.write_modeled_stub(address)
        self.jvm, self.jni_env = DATA + 0x8000, DATA + 0x8200
        vm_table, env_table = DATA + 0x8100, DATA + 0x8400
        self.uc.mem_write(self.jvm, struct.pack("<Q", vm_table))
        self.uc.mem_write(self.jni_env, struct.pack("<Q", env_table))
        vm_slots = ["reserved0", "reserved1", "reserved2", "DestroyJavaVM", "AttachCurrentThread", "DetachCurrentThread", "GetEnv", "AttachCurrentThreadAsDaemon"]
        for index, name in enumerate(vm_slots):
            self.uc.mem_write(vm_table + index * 8, struct.pack("<Q", self.imported_address("JNI.JavaVM." + name)))
        jni = json.loads((OUT / "research" / "jni-interface.json").read_text(encoding="utf-8"))
        for index, name in enumerate(jni["slots"]):
            self.uc.mem_write(env_table + index * 8, struct.pack("<Q", self.imported_address("JNI.Env." + name)))
        self.jni_objects = {}
        self.jni_methods = []
        self.uc.reg_write(UC_ARM64_REG_X0, self.jvm)
        self.uc.reg_write(UC_ARM64_REG_X0 + 1, 0)

    def jni_object(self, **properties: object) -> int:
        handle = self.allocate(32)
        self.jni_objects[handle] = properties
        return handle

    def virtual_application_info(self, include_metadata: bool) -> int:
        manifest = json.loads((OUT / "apk-manifest-analysis.private.json").read_text(encoding="utf-8"))
        attrs = manifest["application"]
        text = {"packageName": manifest["package"], "className": attrs["name"],
                "processName": attrs.get("process", manifest["package"]),
                "sourceDir": "/virtual/base.apk", "publicSourceDir": "/virtual/base.apk",
                "nativeLibraryDir": "/virtual", "dataDir": "/virtual/data"}
        fields = {key: self.jni_object(kind="string", value=value) for key, value in text.items()}
        bundle = self.jni_object(kind="bundle", class_name="android/os/Bundle", values=manifest["application_metadata"])
        sdk = next(e["attributes"] for e in manifest["elements"] if e["tag"] == "uses-sdk")
        flags = 4 | (2 if attrs.get("debuggable") else 0) | (0x8000 if attrs.get("allowBackup") else 0)
        fields.update({"metaData": bundle if include_metadata else 0, "uid": 10000, "flags": flags,
                       "targetSdkVersion": sdk["targetSdkVersion"], "splitSourceDirs": 0, "splitPublicSourceDirs": 0})
        return self.jni_object(kind="application_info", class_name="android/content/pm/ApplicationInfo", fields=fields,
                               scope="Manifest values plus explicit virtual paths and virtual UID")

    def virtual_package_info(self, flags: int) -> int:
        if flags & (64 | 0x8000000):
            raise ValueError("Package signing fields require extraction from the staged APK signing block")
        manifest = json.loads((OUT / "apk-manifest-analysis.private.json").read_text(encoding="utf-8"))
        attrs = next(e["attributes"] for e in manifest["elements"] if e["tag"] == "manifest")
        fields = {"packageName": self.jni_object(kind="string", value=manifest["package"]),
                  "applicationInfo": self.virtual_application_info(bool(flags & 128)),
                  "versionCode": attrs["versionCode"], "signatures": 0, "signingInfo": 0}
        if isinstance(attrs.get("versionName"), str):
            fields["versionName"] = self.jni_object(kind="string", value=attrs["versionName"])
        return self.jni_object(kind="package_info", class_name="android/content/pm/PackageInfo", fields=fields)

    def va_arguments(self, pointer: int, count: int) -> list[int]:
        stack, gr_top, vr_top, gr_offset, vr_offset = struct.unpack("<QQQii", self.uc.mem_read(pointer, 32))
        values = []
        for _ in range(count):
            address = gr_top + gr_offset if gr_offset < 0 else stack
            values.append(struct.unpack("<Q", self.uc.mem_read(address, 8))[0])
            if gr_offset < 0:
                gr_offset += 8
            else:
                stack += 8
        return values

    def initialize_virtual_auxv(self) -> int:
        """Supply explicit kernel auxiliary values to the captured libc getter."""
        if hasattr(self, "virtual_auxv_pointer"):
            return self.virtual_auxv_pointer
        linker = next(i for i in self.platform_images if i["path"] == "/apex/com.android.runtime/bin/linker64")
        random = self.allocate(16)
        self.uc.mem_write(random, bytes.fromhex("00563412b0a0f04221436587a9cbed0f"))
        values = {6: 4096, 7: linker["base"], 11: 10000, 12: 10000, 13: 10000, 14: 10000,
                  16: 0, 23: 0, 25: random, 26: 0}
        encoded = b"".join(struct.pack("<QQ", key, value) for key, value in values.items()) + bytes(16)
        self.virtual_auxv_pointer = self.allocate(len(encoded))
        self.uc.mem_write(self.virtual_auxv_pointer, encoded)
        self.virtual_auxv_values = values
        self.event("modeled_kernel_auxv", values={str(k): hex(v) for k, v in values.items()},
                   scope="Virtual process, no captured live kernel auxiliary vector")
        return self.virtual_auxv_pointer

    def open_virtual_dex(self, path: str) -> int:
        """Verify a generated raw DEX before exposing its defined classes to JNI."""
        from ac_inspect_proxy_dex import Dex
        path = posixpath.normpath(path)
        if path not in getattr(self, "virtual_files", {}):
            raise ValueError("Reflective DexFile open is limited to a generated virtual cache file")
        data = bytes(self.virtual_files[path])
        if len(data) < 0x70 or data[:8] not in {b"dex\n035\0", b"dex\n037\0", b"dex\n038\0", b"dex\n039\0", b"dex\n040\0"}:
            raise ValueError("Generated cache is not a supported raw DEX")
        if struct.unpack_from("<III", data, 0x20) != (len(data), 0x70, 0x12345678):
            raise ValueError("Generated DEX header size or byte order is invalid")
        if hashlib.sha1(data[32:]).digest() != data[12:32] or zlib.adler32(data[12:]) != struct.unpack_from("<I", data, 8)[0]:
            raise ValueError("Generated DEX signature or checksum mismatch")
        dex = Dex(data)
        if dex.class_offset + 32 * dex.classes > len(data):
            raise ValueError("Generated DEX class definitions exceed the file")
        classes = {dex.typename(struct.unpack_from("<I", data, dex.class_offset + 32 * i)[0])[1:-1]
                   for i in range(dex.classes)}
        pointer = self.jni_object(kind="dex_file", class_name="dalvik/system/DexFile", path=path, classes=classes,
                                  data=data,
                                  fields={"mFileName": self.jni_object(kind="string", value=path)},
                                  sha256=hashlib.sha256(data).hexdigest())
        self.event("verified_generated_dex_open", path=path, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                   classes=sorted(classes), checksum_valid=True, signature_valid=True)
        return pointer

    def classloader_defined_classes(self, pointer: int) -> set[str]:
        loader = self.jni_objects.get(pointer, {})
        result = set(loader.get("classes", set()))
        pathlist = self.jni_objects.get(loader.get("fields", {}).get("pathList", 0), {})
        array = self.jni_objects.get(pathlist.get("fields", {}).get("dexElements", 0), {})
        for element in array.get("elements", []):
            item = self.jni_objects.get(element, {})
            dex = self.jni_objects.get(item.get("fields", {}).get("dexFile", 0), {})
            result.update(dex.get("classes", set()))
        return result

    def modeled_jni(self, name: str, args: list[int]) -> int:
        a, b, c, d = args[:4]
        method = name.rsplit(".", 1)[-1]
        if name == "JNI.JavaVM.GetEnv":
            if not hasattr(self, "jvm_attached_tids"):
                self.jvm_attached_tids = {1234}
            if self.current_virtual_tid() not in self.jvm_attached_tids:
                self.uc.mem_write(b, bytes(8))
                return -2
            self.uc.mem_write(b, struct.pack("<Q", self.jni_env))
            return 0
        if name in {"JNI.JavaVM.AttachCurrentThread", "JNI.JavaVM.AttachCurrentThreadAsDaemon"}:
            if not hasattr(self, "jvm_attached_tids"):
                self.jvm_attached_tids = {1234}
            self.jvm_attached_tids.add(self.current_virtual_tid())
            self.uc.mem_write(b, struct.pack("<Q", self.jni_env))
            return 0
        if name == "JNI.JavaVM.DetachCurrentThread":
            self.jvm_attached_tids.discard(self.current_virtual_tid())
            return 0
        if method == "GetVersion":
            return 0x10006
        if method == "GetObjectClass":
            obj = self.jni_objects.get(b, {})
            classname = obj.get("class_name") or {"string": "java/lang/String", "class": "java/lang/Class"}.get(obj.get("kind"))
            if not classname:
                raise ValueError(f"Object class needs a verified model: {obj}")
            return self.jni_object(kind="class", name=classname)
        if method == "GetSuperclass":
            classname = self.jni_objects.get(b, {}).get("name")
            parents = {"dalvik/system/PathClassLoader": "dalvik/system/BaseDexClassLoader",
                       "dalvik/system/DexClassLoader": "dalvik/system/BaseDexClassLoader",
                       "dalvik/system/BaseDexClassLoader": "java/lang/ClassLoader",
                       "java/lang/BootClassLoader": "java/lang/ClassLoader",
                       "java/lang/ClassLoader": "java/lang/Object", "java/lang/Object": None}
            if classname not in parents:
                raise ValueError(f"Superclass needs a source-backed class hierarchy: {classname}")
            parent = parents[classname]
            return self.jni_object(kind="class", name=parent) if parent else 0
        if method == "IsInstanceOf":
            obj, target = self.jni_objects.get(b, {}), self.jni_objects.get(c, {}).get("name")
            actual = obj.get("class_name") or {"string": "java/lang/String", "class": "java/lang/Class"}.get(obj.get("kind"))
            parents = {"android/app/ContextImpl": "android/content/Context", "android/content/ContextWrapper": "android/content/Context",
                       "android/app/Application": "android/content/ContextWrapper", "android/content/Context": "java/lang/Object",
                       "dalvik/system/PathClassLoader": "dalvik/system/BaseDexClassLoader",
                       "dalvik/system/BaseDexClassLoader": "java/lang/ClassLoader", "java/lang/ClassLoader": "java/lang/Object"}
            if not actual or not target:
                raise ValueError("Instance test needs known object and class types")
            if actual == target or target == "java/lang/Object":
                return 1
            if actual not in parents:
                raise ValueError(f"Class hierarchy needs verification: {actual} -> {target}")
            while actual in parents:
                actual = parents[actual]
                if actual == target:
                    return 1
            return 0
        if method == "GetArrayLength":
            obj = self.jni_objects.get(b, {})
            if obj.get("kind") == "object_array":
                return len(obj["elements"])
            if obj.get("kind") == "byte_array":
                return len(obj["data"])
            raise ValueError("JNI array length requested from an unmodeled object")
        if method == "NewObjectArray":
            element_class = self.jni_objects.get(c, {})
            if b > 0x100000 or element_class.get("kind") != "class":
                raise ValueError("Invalid or oversized virtual object array")
            return self.jni_object(kind="object_array", class_name="[L" + element_class["name"] + ";", elements=[d] * b)
        if method == "SetObjectArrayElement":
            obj = self.jni_objects.get(b, {})
            if obj.get("kind") != "object_array" or c >= len(obj["elements"]):
                raise ValueError("JNI object-array write is outside its modeled bounds")
            obj["elements"][c] = d
            return 0
        if method == "GetObjectArrayElement":
            obj = self.jni_objects.get(b, {})
            if obj.get("kind") != "object_array" or c >= len(obj["elements"]):
                raise ValueError("JNI object-array access is outside its modeled bounds")
            return obj["elements"][c]
        if method == "FindClass":
            classname = self.cstring(b).decode("utf-8", errors="replace")
            if not hasattr(self, "apk_java_classes"):
                index = json.loads((OUT / "apk-java-class-index.json").read_text(encoding="utf-8"))
                self.apk_java_classes = set(index["classes"])
            shipped = "L" + classname + ";" in self.apk_java_classes
            framework = classname.startswith(("java/", "javax/", "android/", "dalvik/", "["))
            generated = classname in self.classloader_defined_classes(getattr(self, "bootstrap_classloader", 0))
            if not shipped and not framework and not generated:
                self.jni_exception_pending = True
                self.event("jni_class_absent_from_shipped_dex", name=classname, result=0,
                           scope="Absent from shipped DEX and actual modeled application dexElements")
                return 0
            self.event("jni_find_class", name=classname, verified_in_shipped_dex=shipped,
                       verified_in_loaded_dex=generated and not shipped)
            return self.jni_object(kind="class", name=classname)
        if method == "ExceptionCheck":
            return int(getattr(self, "jni_exception_pending", False))
        if method == "ExceptionOccurred":
            return self.jni_object(kind="exception") if getattr(self, "jni_exception_pending", False) else 0
        if method == "ExceptionClear":
            self.jni_exception_pending = False
            return 0
        if method in {"DeleteLocalRef", "DeleteGlobalRef", "ReleaseStringUTFChars"}:
            return 0
        if method in {"NewGlobalRef", "NewLocalRef"}:
            return b
        if method == "IsSameObject":
            return int(b == c)
        if method == "GetJavaVM":
            self.uc.mem_write(b, struct.pack("<Q", self.jvm))
            return 0
        if method in {"GetMethodID", "GetStaticMethodID", "GetFieldID", "GetStaticFieldID"}:
            if b == 0:
                self.jni_exception_pending = True
                return 0
            info = {"kind": method, "owner": self.jni_objects.get(b),
                    "name": self.cstring(c).decode("utf-8", errors="replace"),
                    "signature": self.cstring(d).decode("utf-8", errors="replace")}
            self.event("jni_member", member_kind=info["kind"], **{key: value for key, value in info.items() if key != "kind"})
            return self.jni_object(**info)
        if method in {"SetObjectField", "SetIntField", "SetBooleanField", "SetLongField"}:
            obj, field = self.jni_objects.get(b), self.jni_objects.get(c, {})
            if obj is None or field.get("kind") != "GetFieldID":
                raise ValueError("JNI field write has an unknown object or member")
            obj.setdefault("fields", {})[field["name"]] = d
            self.event("jni_virtual_field_write", object=hex(b), field=field["name"], value=hex(d))
            return 0
        if method in {"GetObjectField", "GetIntField", "GetBooleanField", "GetLongField"}:
            obj, field = self.jni_objects.get(b, {}), self.jni_objects.get(c, {})
            if (obj.get("kind") == "classloader" and field.get("name") == "pathList"
                    and field.get("signature") == "Ldalvik/system/DexPathList;"):
                fields = obj.setdefault("fields", {})
                if "pathList" not in fields:
                    if b != getattr(self, "bootstrap_classloader", 0):
                        raise ValueError("DexPathList needs the explicit class path for this loader")
                    if not hasattr(self, "apk_java_classes"):
                        self.apk_java_classes = set(json.loads((OUT / "apk-java-class-index.json").read_text(encoding="utf-8"))["classes"])
                    file = self.jni_object(kind="file", class_name="java/io/File", path="/virtual/base.apk")
                    dexfile = self.jni_object(kind="dex_file", class_name="dalvik/system/DexFile", path="/virtual/base.apk",
                                              classes={name[1:-1] for name in self.apk_java_classes},
                                              fields={"mFileName": self.jni_object(kind="string", value="/virtual/base.apk")})
                    element = self.jni_object(kind="dex_element", class_name="dalvik/system/DexPathList$Element",
                                              fields={"path": file, "isDirectory": 0, "dexFile": dexfile})
                    array = self.jni_object(kind="object_array", class_name="[Ldalvik/system/DexPathList$Element;", elements=[element])
                    fields["pathList"] = self.jni_object(kind="dex_path_list", class_name="dalvik/system/DexPathList",
                                                        fields={"definingContext": b, "dexElements": array,
                                                                "dexElementsSuppressedExceptions": 0})
                    self.event("modeled_application_dex_path", path="/virtual/base.apk", elements=1,
                               class_count=len(self.apk_java_classes), scope="APK path element containing all nine shipped DEX files")
            if obj.get("kind") == "context" and field.get("name") == "mOuterContext":
                # AOSP ContextImpl initializes mOuterContext to this, before
                # ActivityThread later sets the newly attached Application.
                obj.setdefault("fields", {}).setdefault("mOuterContext", b)
            if field.get("name") in obj.get("fields", {}):
                return obj["fields"][field["name"]]
            raise ValueError(f"JNI field read needs a verified initial value: {obj.get('kind')}, {field}")
        if method == "CallObjectMethodV":
            obj, member = self.jni_objects.get(b, {}), self.jni_objects.get(c, {})
            if (obj.get("kind") == "reflect_constructor" and member.get("name") == "newInstance"
                    and member.get("signature") == "([Ljava/lang/Object;)Ljava/lang/Object;"):
                parameters = self.jni_objects.get(self.va_arguments(d, 1)[0], {})
                if (obj.get("owner") != "dalvik/system/DexFile" or obj.get("parameters") != ["java/lang/String"]
                        or parameters.get("kind") != "object_array" or len(parameters["elements"]) != 1):
                    raise ValueError("Reflective constructor invocation is outside the verified DexFile(String) model")
                filename = self.jni_objects.get(parameters["elements"][0], {})
                if filename.get("kind") != "string":
                    raise ValueError("DexFile(String) requires a modeled filename")
                return self.open_virtual_dex(filename["value"])
            if (obj.get("kind") == "class" and member.get("name") == "getConstructor"
                    and member.get("signature") == "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;"):
                parameters = self.jni_objects.get(self.va_arguments(d, 1)[0], {})
                if parameters.get("kind") != "object_array":
                    raise ValueError("Class.getConstructor needs the explicit parameter types")
                names = [self.jni_objects.get(item, {}).get("name") for item in parameters["elements"]]
                if obj.get("name") != "dalvik/system/DexFile" or names != ["java/lang/String"]:
                    raise ValueError(f"Reflection constructor requires source verification: {obj.get('name')}, {names}")
                self.event("modeled_reflective_constructor", owner=obj["name"], parameters=names)
                return self.jni_object(kind="reflect_constructor", class_name="java/lang/reflect/Constructor",
                                       owner=obj["name"], parameters=names)
            if (obj.get("kind") == "classloader" and member.get("name") == "loadClass"
                    and member.get("signature") == "(Ljava/lang/String;)Ljava/lang/Class;"):
                requested = self.jni_objects.get(self.va_arguments(d, 1)[0], {})
                if requested.get("kind") != "string":
                    raise ValueError("ClassLoader.loadClass requires a string name")
                classname = requested["value"].replace(".", "/")
                framework = classname.startswith(("java/", "javax/", "android/", "dalvik/", "["))
                if not hasattr(self, "apk_java_classes"):
                    self.apk_java_classes = set(json.loads((OUT / "apk-java-class-index.json").read_text(encoding="utf-8"))["classes"])
                application = b == getattr(self, "bootstrap_classloader", 0) and "L" + classname + ";" in self.apk_java_classes
                generated = classname in self.classloader_defined_classes(b) and not application
                self.event("modeled_classloader_lookup", loader=hex(b), name=classname, framework=framework,
                           shipped_application=application, generated_dex=generated)
                if framework or application or generated:
                    return self.jni_object(kind="class", name=classname, classloader=b)
                self.jni_exception_pending = True
                return 0
            if obj.get("kind") == "file" and member.get("name") in {"getPath", "getAbsolutePath", "getCanonicalPath"} and member.get("signature") == "()Ljava/lang/String;":
                return self.jni_object(kind="string", value=obj["path"])
            if member.get("name") == "getClass" and member.get("signature") == "()Ljava/lang/Class;":
                classname = obj.get("class_name") or {"string": "java/lang/String", "class": "java/lang/Class"}.get(obj.get("kind"))
                if not classname:
                    raise ValueError("Object.getClass needs a modeled object type")
                return self.jni_object(kind="class", name=classname)
            if obj.get("kind") == "class" and member.get("name") == "getName" and member.get("signature") == "()Ljava/lang/String;":
                return self.jni_object(kind="string", value=obj["name"].replace("/", "."))
            if obj.get("kind") == "bundle" and member.get("name") == "getString" and member.get("signature") == "(Ljava/lang/String;)Ljava/lang/String;":
                key_pointer = self.va_arguments(d, 1)[0]
                key = self.jni_objects.get(key_pointer, {}).get("value")
                value = obj["values"].get(key)
                self.event("jni_manifest_bundle_read", key=key, value_type=type(value).__name__)
                return self.jni_object(kind="string", value=value) if isinstance(value, str) else 0
            if obj.get("kind") == "context":
                directories = {"getFilesDir": "/virtual/data/files", "getCacheDir": "/virtual/data/cache",
                               "getCodeCacheDir": "/virtual/data/code_cache", "getDataDir": "/virtual/data"}
                if member.get("name") in directories and member.get("signature") == "()Ljava/io/File;":
                    if not hasattr(self, "virtual_directories"):
                        self.virtual_directories = {"/virtual", "/virtual/data"}
                    path = directories[member["name"]]
                    self.virtual_directories.add(path)
                    self.event("modeled_application_directory", method=member["name"], path=path, scope="Emulator-only namespace")
                    return self.jni_object(kind="file", class_name="java/io/File", path=path)
                if member.get("name") == "getPackageName" and member.get("signature") == "()Ljava/lang/String;":
                    manifest = json.loads((OUT / "apk-manifest-analysis.private.json").read_text(encoding="utf-8"))
                    return self.jni_object(kind="string", value=manifest["package"])
                if member.get("name") == "getClassLoader" and member.get("signature") == "()Ljava/lang/ClassLoader;":
                    return self.bootstrap_classloader
                if member.get("name") in {"getApplicationContext", "getBaseContext"} and member.get("signature") == "()Landroid/content/Context;":
                    return self.bootstrap_context
                if member.get("name") == "getPackageManager" and member.get("signature") == "()Landroid/content/pm/PackageManager;":
                    current = obj.setdefault("fields", {}).get("mPackageManager", 0)
                    if not current:
                        current = self.jni_object(kind="package_manager", class_name="android/app/ApplicationPackageManager")
                        obj["fields"]["mPackageManager"] = current
                    return current
                if member.get("name") == "getApplicationInfo" and member.get("signature") == "()Landroid/content/pm/ApplicationInfo;":
                    return self.virtual_application_info(True)
            if obj.get("kind") == "package_manager" and member.get("name") in {"getApplicationInfo", "getPackageInfo"} and member.get("signature") in {"(Ljava/lang/String;I)Landroid/content/pm/ApplicationInfo;", "(Ljava/lang/String;I)Landroid/content/pm/PackageInfo;"}:
                package, flags = self.va_arguments(d, 2)
                requested = self.jni_objects.get(package, {}).get("value")
                manifest = json.loads((OUT / "apk-manifest-analysis.private.json").read_text(encoding="utf-8"))
                if requested != manifest["package"]:
                    raise ValueError("PackageManager request is outside the one staged virtual application")
                return self.virtual_application_info(bool(flags & 128)) if member["name"] == "getApplicationInfo" else self.virtual_package_info(flags)
            if obj.get("kind") == "package_manager" and member.get("name") == "getSystemAvailableFeatures" and member.get("signature") == "()[Landroid/content/pm/FeatureInfo;":
                self.event("modeled_minimal_device_features", count=0,
                           scope="Synthetic headless device; the phone's PackageManager feature list was not captured")
                return self.jni_object(kind="object_array", class_name="[Landroid/content/pm/FeatureInfo;", elements=[])
        if method in {"CallIntMethodV", "CallBooleanMethodV"}:
            obj, member = self.jni_objects.get(b, {}), self.jni_objects.get(c, {})
            if obj.get("kind") == "bundle" and member.get("name") in {"getInt", "getBoolean", "containsKey"}:
                signature = member["signature"]
                parameters = self.va_arguments(d, 2 if signature in {"(Ljava/lang/String;I)I", "(Ljava/lang/String;Z)Z"} else 1)
                key = self.jni_objects.get(parameters[0], {}).get("value")
                if member["name"] == "containsKey":
                    return int(key in obj["values"])
                default = parameters[1] if len(parameters) == 2 else 0
                value = obj["values"].get(key)
                expected = bool if member["name"] == "getBoolean" else int
                self.event("jni_manifest_bundle_read", key=key, value_type=type(value).__name__)
                return int(value) if type(value) is expected else default
        if method == "CallStaticObjectMethodV":
            member = self.jni_objects.get(c, {})
            if (member.get("owner", {}).get("name") == "java/lang/ClassLoader"
                    and member.get("name") == "getSystemClassLoader"
                    and member.get("signature") == "()Ljava/lang/ClassLoader;"):
                if not hasattr(self, "system_classloader"):
                    boot = self.jni_object(kind="classloader", class_name="java/lang/BootClassLoader",
                                           fields={"parent": 0}, classes=set(), scope="Virtual framework classes only")
                    self.system_classloader = self.jni_object(kind="classloader", class_name="dalvik/system/PathClassLoader",
                                                              fields={"parent": boot}, classes=set(),
                                                              scope="Virtual system class path; no application classes")
                    self.event("modeled_system_classloader", source="AOSP ClassLoader.createSystemClassLoader",
                               scope="Distinct from the supplied application class loader")
                return self.system_classloader
            if (member.get("owner", {}).get("name") == "java/lang/System" and member.get("name") == "getProperty"
                    and member.get("signature") == "(Ljava/lang/String;)Ljava/lang/String;"):
                key = self.jni_objects.get(self.va_arguments(d, 1)[0], {}).get("value")
                # AOSP ART openjdkjvmti/ti_properties.cc's documented defaults.
                values = {"java.vm.version": "2.1.0", "java.vm.name": "Dalvik", "java.vm.vendor": "The Android Project"}
                if key not in values:
                    raise ValueError(f"Java system property requires a source-backed value: {key}")
                self.event("modeled_java_property", key=key, source="AOSP ART defaults for the virtual runtime")
                return self.jni_object(kind="string", value=values[key])
        if method == "NewObjectV":
            constructor = self.jni_objects.get(c, {})
            if (constructor.get("owner", {}).get("name") == "dalvik/system/DexPathList$Element"
                    and constructor.get("name") == "<init>"
                    and constructor.get("signature") == "(Ljava/io/File;ZLjava/io/File;Ldalvik/system/DexFile;)V"):
                directory, is_directory, archive, dexfile = self.va_arguments(d, 4)
                if directory or is_directory or archive or self.jni_objects.get(dexfile, {}).get("kind") != "dex_file":
                    raise ValueError("DexPathList.Element currently models the observed plain DEX constructor only")
                return self.jni_object(kind="dex_element", class_name="dalvik/system/DexPathList$Element",
                                       fields={"path": 0, "pathIsDirectory": 0, "dexFile": dexfile, "initialized": 0})
            if (constructor.get("owner", {}).get("name") == "java/lang/String" and constructor.get("name") == "<init>"
                    and constructor.get("signature") == "(Ljava/lang/String;)V"):
                argument = self.jni_objects.get(self.va_arguments(d, 1)[0], {})
                if argument.get("kind") != "string":
                    raise ValueError("String constructor received an unmodeled string")
                return self.jni_object(kind="string", value=argument["value"])
        if method == "RegisterNatives":
            owner = self.jni_objects.get(b)
            for index in range(d):
                np, signature, function = struct.unpack("<QQQ", self.uc.mem_read(c + 24 * index, 24))
                item = {"owner": owner, "name": self.cstring(np).decode("utf-8", errors="replace"),
                        "signature": self.cstring(signature).decode("utf-8", errors="replace"),
                        "address": hex(function), "module_offset": hex(function - BASE)}
                self.jni_methods.append(item)
                self.event("jni_registration", **item)
            return 0
        if method in {"GetStaticObjectField", "GetStaticIntField"}:
            field = self.jni_objects.get(c, {})
            owner = field.get("owner", {}).get("name")
            mappings = {
                "CPU_ABI": "ro.product.cpu.abi", "CPU_ABI2": "ro.product.cpu.abi2",
                "MODEL": "ro.product.model", "DEVICE": "ro.product.device", "BRAND": "ro.product.brand",
                "MANUFACTURER": "ro.product.manufacturer", "HARDWARE": "ro.hardware", "BOARD": "ro.product.board",
                "FINGERPRINT": "ro.build.fingerprint", "PRODUCT": "ro.product.name", "ID": "ro.build.id",
                "TYPE": "ro.build.type", "TAGS": "ro.build.tags", "HOST": "ro.build.host",
            }
            if owner == "android/os/Build" and field.get("name") in mappings:
                prop = mappings[field["name"]]
                if prop not in self.captured_properties and field["name"] != "CPU_ABI2":
                    raise ValueError(f"Missing captured device property {prop}")
                return self.jni_object(kind="string", value=self.captured_properties.get(prop, ""))
            if owner == "android/os/Build$VERSION" and field.get("name") == "SDK_INT":
                return int(self.captured_properties["ro.build.version.sdk"])
        if method == "CallStaticIntMethodV":
            from ac_inspect_proxy_dex import Dex, APK
            member = self.jni_objects.get(c, {})
            owner = member.get("owner", {}).get("name")
            if not owner:
                raise ValueError("Static integer call has no verified owner")
            target = "L" + owner + ";"
            with zipfile.ZipFile(APK) as archive:
                defined = None
                for dex_name in archive.namelist():
                    if dex_name.startswith("classes") and dex_name.endswith(".dex"):
                        rows = Dex(archive.read(dex_name)).find(target)
                        if rows is not None:
                            defined = next((row for row in rows if row["name"] == member.get("name") and row["signature"] == member.get("signature")), None)
                            break
            words = [int(word, 16) for instruction in (defined or {}).get("code", {}).get("instructions", []) for word in instruction["words"]]
            # Only a literal const/4 followed by return of that same register.
            # Anything involving fields, branches or another method stays unknown.
            if len(words) == 2 and words[0] & 255 == 0x12 and words[1] & 255 == 0x0F and (words[0] >> 8) & 15 == words[1] >> 8:
                literal = words[0] >> 12
                literal = literal if literal < 8 else literal - 16
                self.event("jni_constant_verified_from_dex", owner=owner, method=member["name"], result=literal,
                           evidence=defined["code"]["instructions"])
                return literal
            raise ValueError(f"Static integer method requires a model derived from DEX: {member}")
        if method == "CallStaticBooleanMethodV":
            member = self.jni_objects.get(c, {})
            if (member.get("owner", {}).get("name") == "com/inca/security/Proxy/iIiIiIiIii"
                    and member.get("name") == "IIiiIIiiII" and member.get("signature") == "()Z"):
                proof = json.loads((OUT / "proxy-dex-methods.json").read_text(encoding="utf-8"))
                defined = next(row for row in proof["methods"] if row["name"] == member["name"] and row["signature"] == member["signature"])
                words = [word for instruction in defined["code"]["instructions"] for word in instruction["words"]]
                if words != ["1012", "000f"]:
                    raise ValueError("Proxy return-value proof no longer matches the expected two instructions")
                self.event("jni_constant_verified_from_dex", owner=proof["target"], method=member["name"], result=1,
                           evidence="const/4 v0, 1; return v0")
                return 1
        if method == "NewStringUTF":
            return self.jni_object(kind="string", value=self.cstring(b).decode("utf-8", errors="replace"))
        if method in {"GetStringUTFChars", "GetStringUTFLength", "GetStringLength"}:
            obj = self.jni_objects.get(b, {})
            if obj.get("kind") != "string":
                raise ValueError("JNI string requested from an unmodeled object")
            value = obj["value"].encode()
            if method != "GetStringUTFChars":
                return len(value) if method == "GetStringUTFLength" else len(obj["value"].encode("utf-16-le")) // 2
            pointer = self.allocate(len(value) + 1)
            self.uc.mem_write(pointer, value + b"\0")
            if c:
                self.uc.mem_write(c, b"\1")
            return pointer
        raise ValueError(f"Unmodeled JNI call: {name}; member={self.jni_objects.get(c)}")

    def run(self, instructions: int, timeout_us: int) -> dict:
        started = time.monotonic()
        self.reason = "instruction or time limit"
        entry = self.uc.reg_read(UC_ARM64_REG_PC) if self.started else BASE + self.entry_offset
        self.started = True
        try:
            self.uc.emu_start(entry, STOP, timeout=timeout_us, count=instructions)
        except UcError as exc:
            self.event("engine_error", error=str(exc))
        pc = self.uc.reg_read(UC_ARM64_REG_PC)
        if pc == STOP:
            self.reason = "constructor returned" if self.entry_offset == self.tags["DT_INIT"] else "entry returned"
        output = self.output_directory
        output.mkdir(exist_ok=True)
        memory = bytes(self.uc.mem_read(BASE, self.size))
        (output / "libcompatible.virtual-memory.bin").write_bytes(memory)
        (output / "heap.bin").write_bytes(bytes(self.uc.mem_read(HEAP, self.next_alloc - HEAP)))
        (output / "stack-top.bin").write_bytes(bytes(self.uc.mem_read(STACK + 0x1F0000, 0x10000)))
        restored = bytearray(self.original)
        for segment in self.segments:
            begin, length = segment["p_vaddr"], segment["p_filesz"]
            restored[segment["p_offset"]:segment["p_offset"] + length] = memory[begin:begin + length]
        (output / "libcompatible.partial-emulated.so").write_bytes(restored)
        for address, length in self.anonymous_mappings:
            (output / f"anonymous-{address:x}.bin").write_bytes(bytes(self.uc.mem_read(address, length)))
        for image in getattr(self, "platform_images", []):
            if image["path"] in {"/virtual/libil2cpp.so", "/virtual/libstub.so"}:
                library_name = image["path"].rsplit("/", 1)[-1].removesuffix(".so")
                (output / (library_name + ".virtual-memory.bin")).write_bytes(bytes(self.uc.mem_read(image["base"], image["bytes"])))
        self.cumulative_seconds += time.monotonic() - started
        report = {
            "scope": "Offline emulation with synthetic Android imports; not a real-device memory dump",
            "source": str(SOURCE), "source_modified": False, "base": hex(BASE),
            "entry_offset": hex(self.entry_offset), "seconds": round(time.monotonic() - started, 3),
            "cumulative_seconds": round(self.cumulative_seconds, 3),
            "instruction_limit": instructions, "timeout_us": timeout_us,
            "stop_reason": self.reason, "pc": hex(pc), "pc_offset": hex(pc - BASE),
            "return_register_x0": hex(self.uc.reg_read(UC_ARM64_REG_X0)),
            "import_counts": dict(self.counts), "relocation_counts": dict(self.relocation_counts),
            "dirty_image_pages": [hex(x) for x in sorted(self.dirty_pages)],
            "registered_signal_handlers": {str(k): hex(v) for k, v in self.signal_actions.items()},
            "registers": {**{f"x{i}": hex(self.uc.reg_read(UC_ARM64_REG_X0 + i)) for i in range(29)},
                          "lr": hex(self.uc.reg_read(UC_ARM64_REG_X30)), "fp": hex(self.uc.reg_read(UC_ARM64_REG_X29)),
                          "sp": hex(self.uc.reg_read(UC_ARM64_REG_SP))},
            "heap_high_water_bytes": self.next_alloc - HEAP,
            "import_stubs": {name: hex(address) for name, address in self.hooks.items()},
            "live_allocations": len(self.allocations),
            "anonymous_mappings": [{"address": hex(a), "bytes": n} for a, n in self.anonymous_mappings],
            "event_count": self.event_count, "events": list(self.events),
        }
        frames = []
        frame = self.uc.reg_read(UC_ARM64_REG_X29)
        while STACK <= frame < STACK + 0x200000 and len(frames) < 20:
            previous, link = struct.unpack("<QQ", self.uc.mem_read(frame, 16))
            frames.append({"frame": hex(frame), "return_address": hex(link), "module_offset": hex(link - BASE)})
            if previous <= frame:
                break
            frame = previous
        report["frame_chain"] = frames
        report["jni_methods"] = getattr(self, "jni_methods", [])
        report["pending_threads"] = getattr(self, "pending_threads", [])
        report["pending_processes"] = getattr(self, "pending_processes", [])
        report["platform_images"] = getattr(self, "platform_images", [])
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.save_checkpoint(output / "constructor.checkpoint.private.pkl.gz")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instructions", type=int, default=8000000)
    parser.add_argument("--timeout-us", type=int, default=12000000)
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--slices", type=int, default=1)
    parser.add_argument("--resume", action="store_true", help="Resume only the private checkpoint created here by this script")
    parser.add_argument("--entry-offset", type=lambda value: int(value, 0))
    parser.add_argument("--setup-jni", action="store_true")
    parser.add_argument("--deliver-signal", type=int, help="Deliver a reviewed fault to the registered virtual handler")
    parser.add_argument("--stage", choices=list(STAGE_DIRECTORIES), default="init")
    parser.add_argument("--resume-stage", choices=list(STAGE_DIRECTORIES), default="init")
    parser.add_argument("--stub-page", action="append", type=lambda value: int(value, 0),
                        help="Map a page at this address and place a bare RET so unresolved function pointers return cleanly")
    parser.add_argument("--redirect-page", action="append",
                        help="ADDR or ADDR:DEST; maps the page and places an unconditional B (default DEST is BASE+ADDR)")
    args = parser.parse_args()
    emulator = (Emulator.resume_local_checkpoint(OUT / STAGE_DIRECTORIES[args.resume_stage] / "constructor.checkpoint.private.pkl.gz")
                if args.resume else Emulator())
    emulator.output_directory = OUT / STAGE_DIRECTORIES[args.stage]
    if args.entry_offset is not None:
        emulator.entry_offset = args.entry_offset
        emulator.started = False
        emulator.uc.reg_write(UC_ARM64_REG_X29, 0)
        emulator.uc.reg_write(UC_ARM64_REG_X30, STOP)
        emulator.uc.reg_write(UC_ARM64_REG_SP, STACK + 0x1FF000)
    if args.setup_jni:
        emulator.setup_jni()
    for stub in args.stub_page or []:
        page = stub & ~0xFFF
        try:
            emulator.uc.mem_map(page, 0x1000)
        except Exception:
            pass
        emulator.uc.mem_write(stub, bytes.fromhex("c0035fd6"))
        emulator.event("modeled_stub_page", address=hex(stub), page=hex(page), instruction="ret")
    for spec in args.redirect_page or []:
        if ":" in spec:
            left, right = spec.split(":", 1)
            target, destination = int(left, 0), int(right, 0)
        else:
            target, destination = int(spec, 0), None
        page = target & ~0xFFF
        try:
            emulator.uc.mem_map(page, 0x1000)
        except Exception:
            pass
        if destination is None:
            destination = BASE + target
        delta = (destination - target) & 0x3FFFFFF
        emulator.uc.mem_write(target, struct.pack("<I", 0x14000000 | (delta >> 2)))
        emulator.event("modeled_redirect_page", address=hex(target), destination=hex(destination), instruction="b")
    if args.deliver_signal is not None:
        emulator.deliver_virtual_signal(args.deliver_signal, emulator.uc.reg_read(UC_ARM64_REG_PC))
    for slice_number in range(args.slices):
        result = emulator.run(args.instructions, args.timeout_us)
        if result["stop_reason"] != "instruction or time limit":
            break
        if slice_number + 1 < args.slices:
            print(json.dumps({"slice": slice_number + 1, "seconds": result["cumulative_seconds"],
                              "pc_offset": result["pc_offset"], "random_reads": result["import_counts"].get("__read_chk", 0),
                              "live_allocations": result["live_allocations"]}), flush=True)
    if args.summary:
        result = {k: result[k] for k in ("entry_offset", "seconds", "cumulative_seconds", "stop_reason", "pc_offset", "return_register_x0", "heap_high_water_bytes", "live_allocations")}
        full = json.loads((emulator.output_directory / "result.json").read_text(encoding="utf-8"))
        result["dirty_image_page_count"] = len(full["dirty_image_pages"])
        result["last_events"] = full["events"][-4:]
        result["jni_method_count"] = len(full.get("jni_methods", []))
    print(json.dumps(result, ensure_ascii=False, indent=2))
