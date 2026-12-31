"""Self-test: builds a tiny synthetic minidump and checks what the reader finds.

    python test_cp77_crashdump.py
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cp77_crashdump import read_dump  # noqa: E402

GAME = (0x140000000, 0x1000000, "C:\\Game\\bin\\x64\\Cyberpunk2077.exe")
PLUGIN = (0x7FF800000000, 0x10000, "C:\\Game\\red4ext\\plugins\\SomeMod\\SomeMod.dll")
STACK_START = 0x50000
RSP = STACK_START + 0x10


def build(stack_in_memory_list=False):
    buf = bytearray(b"\0" * 32)
    out = {}

    def put(blob):
        out_rva = len(buf)
        buf.extend(blob)
        return out_rva

    def mstr(s):
        raw = s.encode("utf-16le")
        return put(struct.pack("<I", len(raw)) + raw + b"\0\0")

    names = [mstr(GAME[2]), mstr(PLUGIN[2])]
    mods = struct.pack("<I", 2)
    for (base, size, _), name in zip((GAME, PLUGIN), names):
        rec = bytearray(108)
        struct.pack_into("<QI", rec, 0, base, size)
        struct.pack_into("<I", rec, 20, name)
        mods += rec
    out[4] = (len(mods), put(mods))

    ctx = bytearray(0x4D0)
    struct.pack_into("<Q", ctx, 0x98, RSP)
    struct.pack_into("<Q", ctx, 0xF8, PLUGIN[0] + 0x1234)
    ctx_rva = put(ctx)

    # stack: junk below RSP, then a game address, then a plugin address
    stack = struct.pack("<QQQQ", PLUGIN[0] + 0x1, 0x99, GAME[0] + 0x500, PLUGIN[0] + 0x2000)
    stack_rva = put(stack)
    thr = bytearray(4 + 48)
    struct.pack_into("<I", thr, 0, 1)
    struct.pack_into("<I", thr, 4, 7)  # thread id
    struct.pack_into("<QII", thr, 4 + 24, STACK_START, len(stack),
                     0 if stack_in_memory_list else stack_rva)
    out[3] = (len(thr), put(thr))
    if stack_in_memory_list:
        mem = struct.pack("<IQII", 1, STACK_START, len(stack), stack_rva)
        out[5] = (len(mem), put(mem))

    exc = bytearray(168)
    struct.pack_into("<I", exc, 0, 7)
    struct.pack_into("<I", exc, 8, 0xC0000005)
    struct.pack_into("<Q", exc, 24, PLUGIN[0] + 0x1234)
    struct.pack_into("<I", exc, 32, 2)
    struct.pack_into("<QQ", exc, 40, 0, 0x10)  # read of address 0x10
    struct.pack_into("<II", exc, 160, len(ctx), ctx_rva)
    out[6] = (len(exc), put(exc))

    dir_rva = put(b"".join(struct.pack("<III", k, s, r) for k, (s, r) in out.items()))
    struct.pack_into("<4sIII", buf, 0, b"MDMP", 0xA793, len(out), dir_rva)
    struct.pack_into("<I", buf, 20, 1767225600)
    return bytes(buf)


for variant in (False, True):
    info = read_dump(build(stack_in_memory_list=variant))
    assert info["name"] == "ACCESS_VIOLATION", info
    assert info["crashed_in"] == "SomeMod.dll+0x1234", info
    assert info["access"] == "read at 0x10", info
    assert info["stack"] == ["Cyberpunk2077.exe+0x500", "SomeMod.dll+0x2000"], info["stack"]
    assert info["stack_modules"] == [GAME[2], PLUGIN[2]], info["stack_modules"]
try:
    read_dump(b"NOPE" + b"\0" * 40)
    raise AssertionError("non-minidump accepted")
except ValueError:
    pass
print("ok")
