"""Find which module crashed Cyberpunk 2077 (or any 64-bit Windows program).

Reads the minidump (.dmp) written by the crash reporter and prints:
  - the exception (code and name, and for access violations the bad address),
  - the module (exe/dll) and offset where the crash happened,
  - the modules whose addresses appear on the crashing thread's stack,
    in order from the top of the stack. A mod's DLL showing up here is
    a strong hint that it was involved.

Standard library only, Python 3.8+.

    python cp77_crashdump.py Cyberpunk2077.dmp [more.dmp ...] [--json]

Cyberpunk 2077 keeps its dumps in
%LOCALAPPDATA%\\REDEngine\\ReportQueue\\<date folder>\\Cyberpunk2077.dmp
"""
import argparse
import json
import os
import struct
import sys

THREAD_LIST, MODULE_LIST, MEMORY_LIST, EXCEPTION = 3, 4, 5, 6

EXCEPTION_NAMES = {
    0xC0000005: "ACCESS_VIOLATION",
    0xC000001D: "ILLEGAL_INSTRUCTION",
    0xC0000094: "INTEGER_DIVIDE_BY_ZERO",
    0xC00000FD: "STACK_OVERFLOW",
    0xC0000374: "HEAP_CORRUPTION",
    0xC0000409: "STACK_BUFFER_OVERRUN (fail fast)",
    0x80000003: "BREAKPOINT",
    0xE06D7363: "C++ EXCEPTION",
}
ACCESS_KIND = {0: "read", 1: "write", 8: "execute (DEP)"}

# Offsets inside the x64 CONTEXT record
CTX_RSP, CTX_RIP = 0x98, 0xF8


def read_dump(data, max_stack=40):
    """Parse minidump bytes. Returns a dict; raises ValueError on a non-minidump."""
    if data[:4] != b"MDMP":
        raise ValueError("not a minidump (no MDMP signature)")

    def u32(o):
        return struct.unpack_from("<I", data, o)[0]

    def u64(o):
        return struct.unpack_from("<Q", data, o)[0]

    streams = {}
    n_streams, dir_rva = u32(8), u32(12)
    for i in range(n_streams):
        kind, size, rva = struct.unpack_from("<III", data, dir_rva + 12 * i)
        streams.setdefault(kind, rva)

    def utf16(rva):
        n = u32(rva)
        return data[rva + 4:rva + 4 + n].decode("utf-16le", "replace")

    modules = []
    if MODULE_LIST in streams:
        rva = streams[MODULE_LIST]
        for i in range(u32(rva)):
            o = rva + 4 + 108 * i  # sizeof(MINIDUMP_MODULE)
            modules.append((u64(o), u32(o + 8), utf16(u32(o + 20))))

    def locate(addr):
        for base, size, path in modules:
            if base <= addr < base + size:
                return os.path.basename(path), addr - base, path
        return None

    def fmt(hit):
        return None if hit is None else "%s+0x%x" % (hit[0], hit[1])

    out = {"timestamp": u32(20), "module_count": len(modules)}
    if EXCEPTION not in streams:
        out["note"] = "no exception stream: the dump does not say where it crashed"
        return out

    rva = streams[EXCEPTION]
    tid, code, addr, n_par = u32(rva), u32(rva + 8), u64(rva + 24), u32(rva + 32)
    params = [u64(rva + 40 + 8 * k) for k in range(min(n_par, 15))]
    ctx_rva = u32(rva + 160 + 4)
    rip, rsp = u64(ctx_rva + CTX_RIP), u64(ctx_rva + CTX_RSP)

    out.update(
        thread=tid,
        code="0x%08X" % code,
        name=EXCEPTION_NAMES.get(code, "unknown"),
        address="0x%x" % addr,
        crashed_in=fmt(locate(addr)) or fmt(locate(rip)),
    )
    if code == 0xC0000005 and len(params) >= 2:
        out["access"] = "%s at 0x%x" % (ACCESS_KIND.get(params[0], "?"), params[1])

    stack_hits, stack_modules = [], []
    if THREAD_LIST in streams:
        trva = streams[THREAD_LIST]
        for i in range(u32(trva)):
            o = trva + 4 + 48 * i  # sizeof(MINIDUMP_THREAD)
            if u32(o) != tid:
                continue
            start, size, mem = u64(o + 24), u32(o + 32), u32(o + 36)
            if mem == 0 and MEMORY_LIST in streams:
                # some writers (the REDEngine reporter) leave the thread's Rva at 0
                # and keep the stack bytes only in the memory list
                mrva = streams[MEMORY_LIST]
                for j in range(u32(mrva)):
                    m = mrva + 4 + 16 * j  # sizeof(MINIDUMP_MEMORY_DESCRIPTOR)
                    mstart, msize, mmem = u64(m), u32(m + 8), u32(m + 12)
                    if mstart <= rsp < mstart + msize:
                        start, size, mem = mstart, msize, mmem
                        break
            if mem == 0:
                break
            # start at the stack pointer: below it is stale data
            first = (rsp - start) & ~7 if start <= rsp < start + size else 0
            for k in range(first, size - 7, 8):
                hit = locate(u64(mem + k))
                if hit:
                    stack_hits.append(fmt(hit))
                    if hit[2] not in stack_modules:
                        stack_modules.append(hit[2])
                    if len(stack_hits) >= max_stack:
                        break
            break
    out["stack"] = stack_hits
    out["stack_modules"] = stack_modules
    if not stack_hits:
        out["note"] = "the crashing thread's stack is not saved in this dump"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dumps", nargs="+", help=".dmp files")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    ap.add_argument("--stack", type=int, default=40, help="max stack entries (default 40)")
    args = ap.parse_args(argv)

    code = 0
    for path in args.dumps:
        try:
            with open(path, "rb") as f:
                info = read_dump(f.read(), args.stack)
        except (OSError, ValueError, struct.error) as e:
            print("%s: %s" % (path, e), file=sys.stderr)
            code = 1
            continue
        if args.json:
            print(json.dumps(dict(info, file=path), indent=2))
            continue
        print("==", path)
        for key in ("name", "code", "crashed_in", "access", "address", "thread", "note"):
            if key in info:
                print("  %-11s %s" % (key + ":", info[key]))
        if info.get("stack_modules"):
            print("  modules on the crashing stack (top first):")
            for m in info["stack_modules"]:
                print("    " + m)
    return code


if __name__ == "__main__":
    sys.exit(main())
