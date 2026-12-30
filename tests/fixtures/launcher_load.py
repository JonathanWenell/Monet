"""Bounded local workload. No network, microphone, accounts or Steam library."""
import ctypes as c
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


def function(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args
    return fn


def shaders():
    lib = c.CDLL('libshaderc_shared.so.1')
    compiler = function(lib, 'shaderc_compiler_initialize', c.c_void_p)()
    if not compiler:
        raise RuntimeError('No shader compiler')
    compile_glsl = function(lib, 'shaderc_compile_into_spv', c.c_void_p, c.c_void_p, c.c_char_p,
                            c.c_size_t, c.c_int, c.c_char_p, c.c_char_p, c.c_void_p)
    status = function(lib, 'shaderc_result_get_compilation_status', c.c_int, c.c_void_p)
    release = function(lib, 'shaderc_result_release', None, c.c_void_p)
    count = 0
    try:
        while True:
            source = (f'#version 450\nlayout(location=0) out vec4 color;\nvoid main() {{ '
                      f'vec2 uv=gl_FragCoord.xy/vec2(1280,900); float a={count}.0;\n'
                      + ''.join(f'a=sin(a+uv.x*{i}.0)+cos(uv.y*a);\n' for i in range(1, 49))
                      + 'color=vec4(uv,a,1.0); }').encode()
            result = compile_glsl(compiler, source, len(source), 1, b'probe.frag', b'main', None)
            if not result:
                raise RuntimeError('Shader compilation failed')
            try:
                if status(result) != 0:
                    raise RuntimeError('Invalid shader')
            finally:
                release(result)
            count += 1
            yield count
    finally:
        function(lib, 'shaderc_compiler_release', None, c.c_void_p)(compiler)


def voice():
    """Two 20 ms mono Opus streams over local sockets with generated samples."""
    lib = c.CDLL('libopus.so.0')
    encoder = function(lib, 'opus_encoder_create', c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_void_p)
    decoder = function(lib, 'opus_decoder_create', c.c_void_p, c.c_int, c.c_int, c.c_void_p)
    encode = function(lib, 'opus_encode', c.c_int, c.c_void_p, c.c_void_p, c.c_int, c.c_void_p, c.c_int)
    decode = function(lib, 'opus_decode', c.c_int, c.c_void_p, c.c_char_p, c.c_int, c.c_void_p, c.c_int, c.c_int)
    streams = [(encoder(48000, 1, 2048, None), decoder(48000, 1, None)) for _ in range(2)]
    if not all(enc and dec for enc, dec in streams):
        raise RuntimeError('Cannot initialize Opus')
    pcm = (c.c_short * 960)()
    packet = c.create_string_buffer(1500)
    sockets = socket.socketpair(type=socket.SOCK_DGRAM)
    count = 0
    try:
        start = time.monotonic()
        while True:
            for i, (enc, dec) in enumerate(streams):
                c.memmove(pcm, os.urandom(1920), 1920)
                size = encode(enc, pcm, 960, packet, len(packet))
                if size <= 0:
                    raise RuntimeError('Opus encode failure')
                sockets[i].send(packet.raw[:size])
                data = sockets[1-i].recv(len(packet))
                if decode(dec, data, len(data), pcm, 960, 0) != 960:
                    raise RuntimeError('Opus decode failure')
            count += 1
            yield count
            time.sleep(max(0, start + count * .02 - time.monotonic()))
    finally:
        for sock in sockets:
            sock.close()
        for enc, dec in streams:
            function(lib, 'opus_encoder_destroy', None, c.c_void_p)(enc)
            function(lib, 'opus_decoder_destroy', None, c.c_void_p)(dec)


def transfer():
    """Receive a paced 24 MiB/s stream into an 8 MiB circular memory file."""
    block = bytes(65536)
    writer, reader = socket.socketpair()
    with writer, reader, os.fdopen(os.memfd_create('monet-load'), 'wb', buffering=0) as out:
        count = 0
        start = time.monotonic()
        while True:
            if count % 128 == 0:
                out.seek(0)
            sent = writer.send(block)
            data = reader.recv(sent, socket.MSG_WAITALL)
            if len(data) != len(block) or out.write(data) != len(data):
                raise RuntimeError('Incomplete workload transfer')
            count += 1
            yield count * len(block)
            time.sleep(max(0, start + count / 384 - time.monotonic()))


def worker(name, path):
    start = mark = time.monotonic()
    work = {'voice': voice, 'transfer': transfer, 'shader': shaders}[name]()
    with path.open('x') as out:
        for count in work:
            now = time.monotonic()
            if now - mark >= 1:
                print(json.dumps(dict(time=now, count=count, cpu=time.process_time())), file=out, flush=True)
                mark = now
            if now - start > 480 or os.getppid() == 1:
                break


def start_load(stack, output, stop):
    """Run only for the lifetime of the test, with a hard limit on each worker."""
    processes = {}
    for kind in ['voice', 'transfer', 'shader', 'shader', 'shader', 'shader']:
        log = output / f'{kind}-{len(processes)}.jsonl'
        process = subprocess.Popen([sys.executable, '-B', __file__, kind, str(log)], start_new_session=True)
        stack.callback(stop, process)
        processes[log] = process

    def healthy():
        if any(p.poll() is not None for p in processes.values()):
            raise RuntimeError('A load worker exited')
        return all(path.exists() and path.stat().st_size for path in processes)

    end = time.monotonic() + 15
    while not healthy():
        if time.monotonic() > end:
            raise TimeoutError('No load progress')
        time.sleep(.1)
    return healthy


if __name__ == '__main__':
    worker(sys.argv[1], Path(sys.argv[2]))
