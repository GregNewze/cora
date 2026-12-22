"""Roda o aegis_tft (MIPS32 LE, musl estático) no Unicorn e grava todo acesso aos registradores GPIO."""
import struct
import sys

from elftools.elf.elffile import ELFFile
from unicorn import *
from unicorn.mips_const import *

BIN = sys.argv[1]
ARGS = sys.argv[2:] or ["--test", "--no-touch"]
LOG = open("gpio.log", "w")
MAXW = int(4e6)
DBG = False

mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_LITTLE_ENDIAN)
e = ELFFile(open(BIN, "rb"))
for s in e.iter_segments():
    if s["p_type"] != "PT_LOAD":
        continue
    lo = s["p_vaddr"] & ~0xFFF
    hi = (s["p_vaddr"] + s["p_memsz"] + 0xFFF) & ~0xFFF
    mu.mem_map(lo, hi - lo)
    mu.mem_write(s["p_vaddr"], s.data())
phdr = 0x10034

BRK = [0x00400000]
mu.mem_map(BRK[0], 0x400000)
MMAP = [0x20000000]
mu.mem_map(MMAP[0], 0x1000000)
GPIO_VA = 0x60000000
mu.mem_map(GPIO_VA, 0x10000)
TLS = 0x30000000
mu.mem_map(TLS, 0x10000)

# pilha + argv/envp/auxv
STK = 0x7F000000
mu.mem_map(STK, 0x100000)
sp = STK + 0xF0000
strs = {}
p = STK + 0xF8000
for a in ["aegis_tft"] + ARGS + ["RANDOM0123456789"]:
    mu.mem_write(p, a.encode() + b"\0"); strs[a] = p; p += len(a) + 1
argv = [strs[a] for a in ["aegis_tft"] + ARGS]
aux = [(3, phdr), (4, 32), (5, e.header.e_phnum), (6, 4096), (9, e.header.e_entry),
       (25, strs["RANDOM0123456789"]), (0, 0)]
words = [len(argv)] + argv + [0, 0] + [x for kv in aux for x in kv]
mu.mem_write(sp, b"".join(struct.pack("<I", w) for w in words))
mu.reg_write(UC_MIPS_REG_SP, sp)

state = {"ctrl0": 0, "data0": 0, "writes": 0, "fdmem": None, "files": {}, "nextfd": 3}
NAMES = {0x600: "CTRL0", 0x604: "CTRL1", 0x620: "DATA0", 0x624: "DATA1", 0x630: "SET0", 0x634: "SET1",
         0x640: "CLR0", 0x644: "CLR1"}


def gpio_write(uc, access, addr, size, value, ud):
    off = addr - GPIO_VA
    n = NAMES.get(off & 0xFFF, hex(off))
    LOG.write(f"W {n} {value:08x}\n")
    state["writes"] += 1
    if off & 0xFFF == 0x630: state["data0"] |= value
    if off & 0xFFF == 0x640: state["data0"] &= ~value
    if off & 0xFFF == 0x600: state["ctrl0"] = value
    if state["writes"] > MAXW: uc.emu_stop()


def gpio_read(uc, access, addr, size, value, ud):
    off = (addr - GPIO_VA) & 0xFFF
    v = {0x600: state["ctrl0"], 0x620: state["data0"]}.get(off, 0)
    uc.mem_write(addr, struct.pack("<I", v & 0xFFFFFFFF))
    LOG.write(f"R {NAMES.get(off, hex(off))}\n")


mu.hook_add(UC_HOOK_MEM_WRITE, gpio_write, begin=GPIO_VA, end=GPIO_VA + 0xFFFF)
mu.hook_add(UC_HOOK_MEM_READ, gpio_read, begin=GPIO_VA, end=GPIO_VA + 0xFFFF)


def cstr(a):
    b = mu.mem_read(a, 256)
    return bytes(b[:b.index(0)]).decode(errors="replace")


def ret(v, err=False):
    mu.reg_write(UC_MIPS_REG_V0, v & 0xFFFFFFFF)
    mu.reg_write(UC_MIPS_REG_A3, 1 if err else 0)


def a(i):
    if i < 4:
        return mu.reg_read([UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3][i])
    sp = mu.reg_read(UC_MIPS_REG_SP)
    return struct.unpack("<I", mu.mem_read(sp + 16 + 4 * (i - 4), 4))[0]


def on_intr(uc, intno, ud):
    if DBG: print("intr", intno, hex(uc.reg_read(UC_MIPS_REG_PC)), uc.reg_read(UC_MIPS_REG_V0))
    if intno != 17:
        print("trace", [hex(x) for x in TRACE[-12:]], "regs", {r: hex(uc.reg_read(v)) for r, v in [("a0",UC_MIPS_REG_A0),("a1",UC_MIPS_REG_A1),("a2",UC_MIPS_REG_A2),("sp",UC_MIPS_REG_SP),("ra",UC_MIPS_REG_RA)]})
        print("intr", intno, hex(uc.reg_read(UC_MIPS_REG_PC))); uc.emu_stop(); return
    n = uc.reg_read(UC_MIPS_REG_V0)
    if n in (4001, 4246):
        print("exit", a(0)); uc.emu_stop(); return
    if n == 4004:  # write
        data = bytes(uc.mem_read(a(1), a(2)))
        fd = a(0)
        if fd in (1, 2): sys.stdout.write(data.decode(errors="replace"))
        else: LOG.write(f"# file write fd{fd}: {data[:80]!r}\n")
        return ret(a(2))
    if n == 4146:  # writev
        tot = 0
        for i in range(a(2)):
            base, ln = struct.unpack("<II", uc.mem_read(a(1) + 8 * i, 8))
            if a(0) in (1, 2): sys.stdout.write(bytes(uc.mem_read(base, ln)).decode(errors="replace"))
            tot += ln
        return ret(tot)
    if n in (4005, 4288):  # open/openat
        path = cstr(a(1) if n == 4288 else a(0))
        LOG.write(f"# open {path}\n")
        if path == "/dev/mem":
            state["fdmem"] = state["nextfd"]
        elif path.startswith("/tmp/aegis_tft.state"):
            pass
        else:
            pass
        fd = state["nextfd"]; state["nextfd"] += 1
        state["files"][fd] = path
        if path.startswith("/tmp/") and not path.endswith(".tmp") and "state" not in path:
            return ret(2, True)  # ENOENT
        return ret(fd)
    if n == 4003:  # read
        path = state["files"].get(a(0), "")
        if "state" in path and not state.get("readstate"):
            state["readstate"] = True
            d = b"node_id=CORA\nstatus=ONLINE\ncpu_pct=11\nmem_pct=22\nservice_ok=1\nscore=0.5\n"
            uc.mem_write(a(1), d); return ret(len(d))
        return ret(0)
    if n == 4006: return ret(0)
    if n == 4045:  # brk
        if a(0) == 0: return ret(BRK[0])
        BRK[0] = a(0); return ret(a(0))
    if n in (4090, 4210):  # mmap / mmap2
        if n == 4090:
            args = struct.unpack("<6I", uc.mem_read(a(0), 24)); addr, ln, prot, fl, fd, off = args
        else:
            addr, ln, prot, fl, fd, off = a(0), a(1), a(2), a(3), a(4), a(5) * 4096
        LOG.write(f"# mmap len={ln:x} fd={fd} off={off:x}\n")
        if fd == state["fdmem"]:
            print(f"[emu] mmap /dev/mem off=0x{off:x} len=0x{ln:x}")
            return ret(GPIO_VA)
        r = MMAP[0]; MMAP[0] += (ln + 0xFFF) & ~0xFFF; return ret(r)
    if n == 4283:  # set_thread_area
        state["tls"] = a(0); return ret(0)
    if n == 4166:
        sec, ns = struct.unpack('<II', uc.mem_read(a(0), 8)); LOG.write(f'# sleep {sec*1000+ns/1e6:.1f}ms\n')
    if n == 4407:
        sec, ns = struct.unpack('<QQ', uc.mem_read(a(2), 16)); LOG.write(f'# sleep {sec*1000+ns/1e6:.1f}ms\n')
    if n in (4166, 4265, 4403, 4407, 4264, 4265):  # sleeps / clocks
        if n in (4265, 4403):
            uc.mem_write(a(1), struct.pack("<II", 1000, 0) if n == 4265 else struct.pack("<QQ", 1000, 0))
        return ret(0)
    if n in (4002, 4120, 4011):  # fork/clone/execve (system("mt7688_pinmux ..."))
        LOG.write("# system()\n"); return ret(38, True)  # ENOSYS -> system falha, segue
    if n in (4114, 4252, 4194, 4195, 4054, 4020, 4221, 4055, 4038, 4010, 4033, 4037, 4013, 4078, 4215, 4213, 4106, 4091, 4019, 4140, 4076, 4092):
        if n == 4054: return ret(25, True)  # ioctl -> ENOTTY
        if n == 4252: return ret(1)
        if n in (4215, 4213, 4106): return ret(2, True)
        return ret(0)
    print(f"[emu] syscall desconhecido {n} em {uc.reg_read(UC_MIPS_REG_PC):x}"); ret(38, True)


mu.hook_add(UC_HOOK_INTR, on_intr)


def on_invalid(uc, ud):
    print("[emu] instrução inválida em", hex(uc.reg_read(UC_MIPS_REG_PC)))
    return False


mu.hook_add(UC_HOOK_INSN_INVALID, on_invalid)
TRACE=[]
def on_code(uc,addr,size,ud):
    TRACE.append(addr)
    if len(TRACE)>40: TRACE.pop(0)
mu.hook_add(UC_HOOK_CODE,on_code)
import capstone as _cs
_md=_cs.Cs(_cs.CS_ARCH_MIPS,_cs.CS_MODE_MIPS32+_cs.CS_MODE_LITTLE_ENDIAN); _md.skipdata=True
_t=e.get_section_by_name('.text')
RDHWR=[i.address for i in _md.disasm(_t.data(),_t['sh_addr']) if i.mnemonic=='rdhwr']
def on_rdhwr(uc,addr,size,ud):
    if addr in RDHWR:
        uc.reg_write(UC_MIPS_REG_V1, state.get('tls', TLS+0x8000))
        uc.reg_write(UC_MIPS_REG_PC, addr+4)
for r in RDHWR: mu.hook_add(UC_HOOK_CODE,on_rdhwr,begin=r,end=r)
def on_unmapped(uc,access,addr,size,value,ud):
    print('[emu] acesso nao mapeado',access,hex(addr),'trace',[hex(x) for x in TRACE[-8:]])
    return False
mu.hook_add(UC_HOOK_MEM_UNMAPPED,on_unmapped)

try:
    mu.emu_start(e.header.e_entry, 0, count=int(sys.argv[0] and 0) or 0)
except UcError as ex:
    print("[emu] parou:", ex, hex(mu.reg_read(UC_MIPS_REG_PC)))
print("[emu] escritas GPIO:", state["writes"])
LOG.close()
