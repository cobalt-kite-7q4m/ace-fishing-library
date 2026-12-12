from pathlib import Path
import struct

import pytest
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM


def test_ready_adapter_guards_null_and_hidden_widgets_and_tail_calls_original_hide(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_build_local_entry as builder
    stub,hook=builder.worldmap_ready_adapter(struct.pack('<I',0xd65f03c0))
    cs=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
    instructions=list(cs.disasm(stub,builder.WORLD_MAP_STUB_RVA))
    assert len(stub)==32 and len(instructions)==8
    assert [i.mnemonic for i in instructions]==['ldr','cbz','ldrb','cbnz','mov','mov','b','ret']
    assert instructions[0].op_str=='x0, [x0, #0x20]'
    assert instructions[2].op_str=='w8, [x0, #0x209]'
    for index in (1,3):
        assert int(instructions[index].op_str.split('#')[-1],16)==instructions[-1].address
    assert instructions[4].op_str=='w1, #1'
    assert instructions[5].op_str=='x2, xzr'
    assert instructions[6].op_str==f'#{hex(builder.CONTROL_HIDE_RVA)}'
    # No BL, stack access or link-register changes: Hide returns directly to
    # the original ready callback's caller, including both early-return paths.
    assert all('sp' not in i.op_str and 'x30' not in i.op_str for i in instructions)
    entry=list(cs.disasm(hook,builder.WORLD_MAP_READY_RVA))
    assert len(entry)==1 and entry[0].mnemonic=='b'
    assert entry[0].op_str==f'#{hex(builder.WORLD_MAP_STUB_RVA)}'


def test_changed_original_ready_callback_refuses_adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    import ac_build_local_entry as builder
    with pytest.raises(ValueError,match='reviewed empty callback'):
        builder.worldmap_ready_adapter(struct.pack('<I',0xd503201f))
