"""Native KWin display power bindings shared by Settings and the brightness service."""
from pathlib import Path


def load_protocol():
    import ctypes as c

    api = c.CDLL(str(Path(__file__).with_name("libmonetdisplaypower.so")))
    connection = c.c_void_p
    api.visitor_type = c.CFUNCTYPE(None, c.c_uint32, c.c_char_p, c.c_char_p, c.c_int)
    signatures = {
        "open": ([], connection),
        "close": ([connection], None),
        "fd": ([connection], c.c_int),
        "dispatch": ([connection], c.c_int),
        "flush": ([connection], c.c_int),
        "outputs": ([connection, api.visitor_type], None),
        "set": ([connection, c.c_uint32, c.c_char_p, c.c_int], c.c_int),
    }
    for name, (args, result) in signatures.items():
        fn = getattr(api, "monet_power_" + name)
        fn.argtypes, fn.restype = args, result
    return api
