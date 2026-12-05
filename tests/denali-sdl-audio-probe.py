#!/usr/bin/env python3
"""Run under FEX with the game SDL3 ELF; opens default playback with zero PCM."""

import ctypes as c
import sys
import time

if len(sys.argv) != 3:
    raise SystemExit(f'Usage: {sys.argv[0]} SDL3-SO READY-FILE')
s = c.CDLL(sys.argv[1])

def symbol(name, args, result):
    call = getattr(s, 'SDL_' + name)
    call.argtypes, call.restype = args, result
    return call

u32, integer, pointer, b = c.c_uint32, c.c_int, c.c_void_p, c.c_bool
text = c.c_char_p

class AudioSpec(c.Structure):
    _fields_ = [('format', u32), ('channels', integer), ('freq', integer)]

error = symbol('GetError', [], text)
meta = symbol('SetAppMetadata', [text, text, text], b)
meta(b'Denali FEX SDL Audio Probe', b'1', b'org.example.denali-fex-audio-probe')
if not symbol('Init', [u32], b)(16):
    raise SystemExit(f'SDL_Init: {error()!r}')
print('driver', symbol('GetCurrentAudioDriver', [], text)(), flush=True)
count = integer()
ids = symbol('GetAudioPlaybackDevices', [c.POINTER(integer)], c.POINTER(u32))(c.byref(count))
name = symbol('GetAudioDeviceName', [u32], text)
print('devices', [name(ids[i]).decode() for i in range(count.value)], flush=True)
if ids:
    symbol('free', [pointer], None)(ids)
spec = AudioSpec(0x8010, 2, 48000)  # SDL_AUDIO_S16LE, 2 ch at 48 kHz
stream = symbol('OpenAudioDeviceStream', [u32, c.POINTER(AudioSpec), pointer, pointer], pointer)(0xffffffff, c.byref(spec), None, None)
if not stream:
    raise SystemExit(f'SDL_OpenAudioDeviceStream: {error()!r}')
put = symbol('PutAudioStreamData', [pointer, pointer, integer], b)
resume = symbol('ResumeAudioStreamDevice', [pointer], b)
quiet = c.create_string_buffer(19200)  # all-zero PCM, no audible signal
if not put(stream, quiet, len(quiet)) or not resume(stream):
    raise SystemExit(f'SDL stream data/resume: {error()!r}')
print('stream submission resumed', flush=True)
open(sys.argv[2], 'x').close()
for _ in range(32):
    if not put(stream, quiet, len(quiet)):
        raise SystemExit(f'SDL stream write: {error()!r}')
    time.sleep(0.1)
symbol('DestroyAudioStream', [pointer], None)(stream)
symbol('Quit', [], None)()
