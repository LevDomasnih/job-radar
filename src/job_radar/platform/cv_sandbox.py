"""Additional child-only Linux seccomp boundary; never apply to the web/worker."""
import ctypes
import os
import platform
import resource


def restrict():
    # A compromised parser cannot spawn persistent helpers, signal its parent,
    # inspect other processes or open a second IPC/network connection. Existing
    # accepted-socket read/write remains available for this one response.
    resource.setrlimit(resource.RLIMIT_NPROC, (1, 1))
    architecture = platform.machine()
    if architecture == 'x86_64':
        audit = 0xc000003e
        blocked = [41,42,43,49,50,53,56,57,58,59,62,101,129,200,234,272,288,297,308,310,311,321,322,
            76,77,82,83,84,85,86,87,88,90,91,92,93,94,133,188,189,190,197,198,199,
            258,259,260,261,263,264,265,266,268,280,316,424,425,426,427,434,435,437,438,440,448,452]
        opens = [(2,24),(257,32)]
    elif architecture == 'aarch64':
        audit = 0xc00000b7
        blocked = [97,117,129,130,131,138,198,199,200,201,202,203,220,221,240,242,268,270,271,280,281,
            5,6,7,14,15,16,33,34,35,36,37,38,45,46,52,53,54,55,88,276,
            424,425,426,427,434,435,437,438,440,448,452]
        opens = [(56,32)]
    else:
        raise RuntimeError('Unsupported CV sandbox architecture')
    class Filter(ctypes.Structure):
        _fields_ = [('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint32)]
    class Program(ctypes.Structure):
        _fields_ = [('len',ctypes.c_ushort),('filter',ctypes.POINTER(Filter))]
    # Refuse other syscall ABIs (including x86 x32), then deny selected syscalls.
    rules = [(0x20,0,0,4),(0x15,1,0,audit),(0x06,0,0,0x80000000),
             (0x20,0,0,0),(0x35,0,1,0x40000000),(0x06,0,0,0x80000000)]
    write_flags = os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND|0x400000
    # Imports may read image files; no parser can create/write a file or
    # mutate the shared socket directory and persist/intercept future work.
    for call,offset in opens:
        rules.extend([(0x15,0,4,call),(0x20,0,0,offset),(0x45,0,1,write_flags),
            (0x06,0,0,0x00050001),(0x06,0,0,0x7fff0000)])
    for call in blocked: rules.extend([(0x15,0,1,call),(0x06,0,0,0x00050001)])
    rules.append((0x06,0,0,0x7fff0000))
    filters = (Filter*len(rules))(*(Filter(*rule) for rule in rules))
    program = Program(len(rules),filters)
    libc = ctypes.CDLL(None,use_errno=True)
    if libc.prctl(38,1,0,0,0) != 0 or libc.prctl(22,2,ctypes.byref(program),0,0) != 0:
        raise OSError(ctypes.get_errno(),'CV sandbox could not be enabled')
