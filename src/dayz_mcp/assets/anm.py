"""DayZ (Enfusion) skeletal animation clips, `.anm` ANIMSET4/5/6: read and write.

Standard library only. The layout, field by field, with what was measured for every claim,
is in the dayz-modding skill: references/anm-format.md.

    clip = anm.read(data)                # bytes of a .anm
    data = anm.write(clip)               # byte-identical for an unmodified clip

Reading keeps every header field and the quantized key codes, so `write` re-emits a file
exactly: measured on every player clip of the 1.30 game (7,415 of 7,415: ANIMSET4 10,
ANIMSET5 2,398, ANIMSET6 5,007) and on the infected and animal clips (1,384 of 1,384).
Floats are decoded on demand:

    bone = clip.bone('RightHand')
    bone.r.keys()          # [(frame, (x, y, z, w)), ...]   local rotation keys
    bone.t.keys()          # [(frame, (x, y, z)), ...]      local translation keys
    bone.sample(12)        # {'t': ..., 'r': ..., 's': ...} at frame 12 (interpolated)
    clip.dense()           # every bone, every frame

New data is quantized by `Track.from_keys` / `Bone.from_keys` / `Clip.new`, and
`reencode(clip)` rebuilds every track from its decoded floats alone (every value back within
half a quantization step). Clips written this way, ANIMSET6, load and play in the game
(DayZDiag 1.30.164423, 2026-11-30: a held item's own sitting, standing and squatting clips).
"""
from __future__ import annotations

import math
import struct
from array import array

__all__ = ['read', 'write', 'lerp', 'slerp', 'sample', 'Clip', 'Bone', 'Track', 'Event', 'reencode', 'reduce_keys', 'continuous_quats',
           'FLAG_ADDITIVE', 'FLAG_NO_TRANSLATION', 'FLAG_NO_ROTATION', 'FLAG_FULL_TRANSLATION',
           'FLAG_FULL_ROTATION', 'FLAG_FULL_SCALE', 'QMAX', 'AnmError']

QMAX = 65535            # quantization steps: value = vmin + code * vrange / QMAX
FLAG_ADDITIVE = 1       # bone carries a difference to the pose underneath
FLAG_NO_TRANSLATION = 2 # bone has no translation track (never set together with T keys in vanilla)
FLAG_NO_ROTATION = 4    # bone has no rotation track (never set together with R keys in vanilla)
# Reforger-style "key on every frame, frame numbers omitted" bits (from a public Reforger
# reader).  No DayZ clip sets them: DayZ stores frame numbers even for full tracks.
FLAG_FULL_TRANSLATION = 0x10
FLAG_FULL_ROTATION = 0x20
FLAG_FULL_SCALE = 0x40
_FULL = {'t': FLAG_FULL_TRANSLATION, 'r': FLAG_FULL_ROTATION, 's': FLAG_FULL_SCALE}

_LE16 = array('H').itemsize == 2 and struct.pack('=H', 1) == b'\x01\x00'


def _u16(buf, off, count):
    a = array('H')
    a.frombytes(buf[off:off + 2 * count])
    if not _LE16:
        a.byteswap()
    return a


def _u16_bytes(a):
    if _LE16:
        return a.tobytes()
    b = array('H', a)
    b.byteswap()
    return b.tobytes()


def f32(x):
    """Round a Python float to the nearest float32 value."""
    return struct.unpack('<f', struct.pack('<f', x))[0]


def _f32_step(x, direction):
    """The float32 neighbour of float32 value x towards +inf (direction=+1) or -inf (-1)."""
    if x == 0:
        return direction * 1.401298464324817e-45
    bits = struct.unpack('<I', struct.pack('<f', x))[0]
    bits += 1 if (x > 0) == (direction > 0) else -1
    return struct.unpack('<f', struct.pack('<I', bits))[0]


class AnmError(ValueError):
    pass


# --------------------------------------------------------------------------- tracks

class Track:
    """One channel of one bone: translation (3), scale (3) or rotation (4 = x, y, z, w).

    frames: array('H') key frame numbers, ascending, the first is 0.
    codes:  array('H') len(frames) * comps quantized components, key-major.
    vmin, vrange: float32 dequantization parameters from the HEAD record.
    """
    __slots__ = ('comps', 'vmin', 'vrange', 'frames', 'codes')

    def __init__(self, comps, vmin=0.0, vrange=0.0, frames=None, codes=None):
        self.comps = comps
        self.vmin = vmin
        self.vrange = vrange
        self.frames = frames if frames is not None else array('H')
        self.codes = codes if codes is not None else array('H')

    def __len__(self):
        return len(self.frames)

    def __repr__(self):
        return 'Track(comps=%d, keys=%d, vmin=%g, vrange=%g)' % (self.comps, len(self.frames), self.vmin, self.vrange)

    # ---- decode
    def value(self, i):
        c = self.comps
        s = self.vrange / QMAX
        m = self.vmin
        return tuple(m + k * s for k in self.codes[i * c:(i + 1) * c])

    def values(self):
        return [self.value(i) for i in range(len(self.frames))]

    def keys(self):
        return list(zip(self.frames, self.values()))

    # ---- encode
    @classmethod
    def from_keys(cls, comps, keys, vmin=None, vrange=None):
        """Quantize [(frame, tuple_of_comps), ...] (frames ascending, first 0).

        vmin/vrange default to the min and spread of every component of every key,
        stored as float32 (the vanilla convention).  Codes are
        rounded to the nearest step against the float32 parameters.
        """
        t = cls(comps)
        if not keys:
            if vmin is not None:
                t.vmin = f32(vmin)
            if vrange is not None:
                t.vrange = f32(vrange)
            return t
        frames = [int(f) for f, _ in keys]
        if frames[0] != 0 or any(b <= a for a, b in zip(frames, frames[1:])) or frames[-1] > 0xFFFF:
            raise AnmError('key frames must start at 0 and strictly increase: %r' % frames[:10])
        flat = []
        for _, v in keys:
            if len(v) != comps:
                raise AnmError('expected %d components, got %r' % (comps, v))
            for x in v:
                x = float(x)
                if not math.isfinite(x):
                    raise AnmError('non-finite value %r' % x)
                flat.append(x)
        lo, hi = min(flat), max(flat)
        if vmin is None:
            vmin = f32(lo)
            while vmin > lo:  # float32 rounding moved the floor above the smallest value
                vmin = _f32_step(vmin, -1)
        else:
            vmin = f32(vmin)
        if vrange is None:
            vrange = f32(hi - vmin)
            while vmin + vrange < hi:  # keep the largest value inside the range
                vrange = _f32_step(vrange, +1)
        else:
            vrange = f32(vrange)
        codes = array('H')
        if vrange > 0:
            k = QMAX / vrange
            for x in flat:
                q = int(round((x - vmin) * k))
                codes.append(0 if q < 0 else QMAX if q > QMAX else q)
        else:
            codes.extend([0] * len(flat))
        t.vmin, t.vrange, t.frames, t.codes = vmin, vrange, array('H', frames), codes
        return t

    def max_error(self):
        """Half a quantization step: the worst rounding error of from_keys."""
        return self.vrange / QMAX / 2


def lerp(a, b, u):
    """Linear interpolation of two tuples."""
    return _lerp(a, b, u)


def _lerp(a, b, u):
    return tuple(x + (y - x) * u for x, y in zip(a, b))


def slerp(a, b, u):
    """Spherical interpolation along the shorter arc; the result is normalised."""
    return _slerp(a, b, u)


def _slerp(a, b, u):
    d = sum(x * y for x, y in zip(a, b))
    if d < 0:
        b = tuple(-y for y in b)
        d = -d
    if d > 0.9995:
        r = _lerp(a, b, u)
    else:
        th = math.acos(min(1.0, d))
        s = math.sin(th)
        wa, wb = math.sin((1 - u) * th) / s, math.sin(u * th) / s
        r = tuple(wa * x + wb * y for x, y in zip(a, b))
    n = math.sqrt(sum(x * x for x in r)) or 1.0
    return tuple(x / n for x in r)


def sample(track, frame, rot):
    """A track's value at `frame` (may lie between keys); None for a track without keys."""
    return _sample(track, frame, rot)


def _sample(track, frame, rot):
    n = len(track.frames)
    if n == 0:
        return None
    fr = track.frames
    if frame <= fr[0] or n == 1:
        return track.value(0)
    if frame >= fr[-1]:
        return track.value(n - 1)
    lo, hi = 0, n - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if fr[mid] <= frame:
            lo = mid
        else:
            hi = mid
    a, b = track.value(lo), track.value(hi)
    if fr[lo] == frame:
        return a
    u = (frame - fr[lo]) / (fr[hi] - fr[lo])
    return _slerp(a, b, u) if rot else _lerp(a, b, u)


# --------------------------------------------------------------------------- bones

class Bone:
    """One HEAD record plus its three tracks.

    flags:   per-bone mode byte (v6 u8, v5 u16, absent in v4): bit 0 additive,
             bit 1 no translation track, bit 2 no rotation track.
    nframes: the frame count stored in this bone's record (every vanilla clip
             stores the same value in every record).
    t, s, r: Track objects (s is always empty for ANIMSET5; for ANIMSET4 the
             'x' pair/count of the record is mapped onto s).
    """
    __slots__ = ('name', 'flags', 'nframes', 't', 's', 'r', 'name_raw')

    def __init__(self, name, flags=0, nframes=0, t=None, s=None, r=None):
        self.name = name
        self.flags = flags
        self.nframes = nframes
        self.t = t if t is not None else Track(3)
        self.s = s if s is not None else Track(3, 1.0, 0.0)
        self.r = r if r is not None else Track(4)
        self.name_raw = None  # exact 32-byte field for v4/v5 if it is not plain NUL padding

    def __repr__(self):
        return 'Bone(%r, flags=%d, nframes=%d, t=%d, r=%d, s=%d)' % (
            self.name, self.flags, self.nframes, len(self.t), len(self.r), len(self.s))

    @classmethod
    def from_keys(cls, name, nframes, t=None, r=None, s=None, flags=None):
        """Build a bone from float keys: t/s = [(frame, (x, y, z))], r = [(frame, (x, y, z, w))].

        flags default: FLAG_NO_TRANSLATION when there is no translation track and
        FLAG_NO_ROTATION when there is no rotation track (in every vanilla ANIMSET6 bone
        these two bits say exactly that), else 0.  Add FLAG_ADDITIVE for difference clips.
        """
        if flags is None:
            flags = (0 if t else FLAG_NO_TRANSLATION) | (0 if r else FLAG_NO_ROTATION)
        return cls(name, flags, nframes,
                   Track.from_keys(3, t) if t else Track(3, 0.0, 0.0),
                   Track.from_keys(3, s) if s else Track(3, 1.0, 0.0),
                   Track.from_keys(4, r) if r else Track(4, 0.0, 0.0))

    def sample(self, frame):
        """Interpolated local transform at `frame` (linear for t/s, slerp for r; interpolation is a guess)."""
        return {'t': _sample(self.t, frame, False), 'r': _sample(self.r, frame, True),
                's': _sample(self.s, frame, False)}


class Event:
    """One EVNT entry: frame, name, string parameter, integer parameter."""
    __slots__ = ('frame', 'name', 'sparam', 'iparam')

    def __init__(self, frame, name, sparam='', iparam=-1):
        self.frame, self.name, self.sparam, self.iparam = frame, name, sparam, iparam

    def __repr__(self):
        return 'Event(%d, %r, %r, %d)' % (self.frame, self.name, self.sparam, self.iparam)


class Clip:
    """A whole .anm file."""

    def __init__(self, version=6, fps=30, bones=None, events=None, props=None, chunk_order=None, extra=None):
        self.version = version
        self.fps = fps
        self.bones = bones or []
        self.events = events      # list[Event] or None (no EVNT chunk)
        self.props = props        # list[(key, value)] or None (no CPRP chunk)
        self.chunk_order = chunk_order  # list of 4-byte tags as found; None = default order
        self.extra = extra or {}  # unknown chunks: tag -> raw payload

    def __repr__(self):
        return 'Clip(ANIMSET%d, fps=%d, frames=%d, bones=%d, events=%s)' % (
            self.version, self.fps, self.frame_count, len(self.bones),
            None if self.events is None else len(self.events))

    @property
    def frame_count(self):
        return max((b.nframes for b in self.bones), default=0)

    def bone(self, name):
        for b in self.bones:
            if b.name == name:
                return b
        raise KeyError(name)

    def names(self):
        return [b.name for b in self.bones]

    def dense(self, frames=None):
        """{bone: {'t': [xyz|None per frame], 'r': [...], 's': [...]}} for every frame."""
        n = self.frame_count if frames is None else frames
        out = {}
        for b in self.bones:
            out[b.name] = {k: [None] * n if len(getattr(b, k)) == 0 else
                           [_sample(getattr(b, k), f, k == 'r') for f in range(n)]
                           for k in ('t', 'r', 's')}
        return out

    @classmethod
    def new(cls, bones, fps=30, version=6, events=None, props=None):
        """A fresh clip from Bone objects (see Bone.from_keys)."""
        return cls(version, fps, list(bones), events, props)


# --------------------------------------------------------------------------- reading

def _chunks(buf, start, end):
    out = []
    p = start
    while p < end:
        if p + 8 > end:
            raise AnmError('truncated chunk header at %d' % p)
        tag = bytes(buf[p:p + 4])
        size = struct.unpack_from('>I', buf, p + 4)[0]
        if p + 8 + size > end:
            raise AnmError('chunk %r at %d runs past the end' % (tag, p))
        out.append((tag, p + 8, size))
        p += 8 + size
    return out


def _rstr(buf, o, end):
    n = struct.unpack_from('<I', buf, o)[0]
    if n < 1 or o + 4 + n > end or buf[o + 4 + n - 1] != 0:
        raise AnmError('bad string at %d' % o)
    return bytes(buf[o + 4:o + 3 + n]).decode('utf-8', 'surrogateescape'), o + 4 + n


def _wstr(s):
    b = s.encode('utf-8', 'surrogateescape') + b'\0'
    return struct.pack('<I', len(b)) + b


def _read_head(ver, buf, o, end):
    bones = []
    if ver == 6:
        while o < end:
            tmin, trng, rmin, rrng, smin, srng = struct.unpack_from('<6f', buf, o)
            nfr, nt, nr, ns = struct.unpack_from('<4H', buf, o + 24)
            flags = buf[o + 32]
            ln = buf[o + 33]
            name = bytes(buf[o + 34:o + 34 + ln]).decode('utf-8', 'surrogateescape')
            o += 34 + ln
            b = Bone(name, flags, nfr, Track(3, tmin, trng), Track(3, smin, srng), Track(4, rmin, rrng))
            bones.append((b, nt, ns, nr))
    elif ver in (4, 5):
        rec = 56 if ver == 5 else 64
        while o < end:
            raw = bytes(buf[o:o + 32])
            name = raw.split(b'\0', 1)[0].decode('utf-8', 'surrogateescape')
            if ver == 5:
                tmin, trng, rmin, rrng = struct.unpack_from('<4f', buf, o + 32)
                nfr, nt, nr, flags = struct.unpack_from('<4H', buf, o + 48)
                smin, srng, ns = 1.0, 0.0, 0
            else:
                tmin, trng, smin, srng, rmin, rrng = struct.unpack_from('<6f', buf, o + 32)
                nfr, nt, ns, nr = struct.unpack_from('<4H', buf, o + 56)
                flags = 0
            b = Bone(name, flags, nfr, Track(3, tmin, trng), Track(3, smin, srng), Track(4, rmin, rrng))
            if raw != name.encode('utf-8', 'surrogateescape').ljust(32, b'\0'):
                b.name_raw = raw
            bones.append((b, nt, ns, nr))
            o += rec
    else:
        raise AnmError('unsupported version %d' % ver)
    if o != end:
        raise AnmError('HEAD does not end on a record boundary')
    return bones


def read(data):
    """Parse a whole .anm file (bytes) into a Clip."""
    buf = memoryview(data) if not isinstance(data, memoryview) else data
    if len(buf) < 20 or bytes(buf[:4]) != b'FORM':
        raise AnmError('not an IFF FORM file')
    if struct.unpack_from('>I', buf, 4)[0] != len(buf) - 8:
        raise AnmError('FORM size does not match file length')
    kind = bytes(buf[8:16])
    if kind[:7] != b'ANIMSET' or kind[7:8] not in (b'4', b'5', b'6'):
        raise AnmError('unknown FORM type %r' % kind)
    ver = int(kind[7:8])
    if struct.unpack_from('>I', buf, 16)[0] != len(buf) - 20:
        raise AnmError('ANIMSET size does not match file length')
    clip = Clip(ver, 0, [], None, None, [], {})
    pending = None
    for tag, off, size in _chunks(buf, 20, len(buf)):
        clip.chunk_order.append(tag)
        end = off + size
        if tag == b'FPS\0':
            if size != 4:
                raise AnmError('FPS chunk of %d bytes' % size)
            clip.fps = struct.unpack_from('<i', buf, off)[0]
        elif tag == b'HEAD':
            pending = _read_head(ver, buf, off, end)
        elif tag == b'DATA':
            if pending is None:
                raise AnmError('DATA before HEAD')
            o = off
            for b, nt, ns, nr in pending:
                for kind, tr, n in (('t', b.t, nt), ('s', b.s, ns), ('r', b.r, nr)):
                    if n:
                        if b.flags & _FULL[kind]:  # never in DayZ data, see FLAG_FULL_*
                            if n != b.nframes:
                                raise AnmError('bone %r: full-track flag with %d keys over %d frames'
                                               % (b.name, n, b.nframes))
                            tr.frames = array('H', range(n))
                        else:
                            tr.frames = _u16(buf, o, n)
                            o += 2 * n
                        if o + 2 * n * tr.comps > end:
                            raise AnmError('DATA too short for bone %r' % b.name)
                        tr.codes = _u16(buf, o, n * tr.comps)
                        o += 2 * n * tr.comps
                clip.bones.append(b)
            if o != end:
                raise AnmError('DATA is %d bytes, HEAD describes %d' % (size, o - off))
            pending = None
        elif tag == b'EVNT':
            cnt = struct.unpack_from('<H', buf, off)[0]
            o = off + 2
            ev = []
            for _ in range(cnt):
                fr = struct.unpack_from('<I', buf, o)[0]
                name, o = _rstr(buf, o + 4, end)
                sp, o = _rstr(buf, o, end)
                ip = struct.unpack_from('<i', buf, o)[0]
                o += 4
                ev.append(Event(fr, name, sp, ip))
            if o != end:
                raise AnmError('EVNT has %d trailing bytes' % (end - o))
            clip.events = ev
        elif tag == b'CPRP':
            cnt = struct.unpack_from('<H', buf, off)[0]
            o = off + 2
            pr = []
            for _ in range(cnt):
                k, o = _rstr(buf, o, end)
                v, o = _rstr(buf, o, end)
                pr.append((k, v))
            if o != end:
                raise AnmError('CPRP has %d trailing bytes' % (end - o))
            clip.props = pr
        else:
            if tag in clip.extra:
                raise AnmError('duplicate unknown chunk %r' % tag)
            clip.extra[tag] = bytes(buf[off:end])
    if pending is not None:
        raise AnmError('HEAD without DATA')
    return clip


# --------------------------------------------------------------------------- writing

def _head_bytes(clip):
    out = []
    ver = clip.version
    for b in clip.bones:
        nt, ns, nr = len(b.t), len(b.s), len(b.r)
        nfr = b.nframes
        if ver == 6:
            nm = b.name.encode('utf-8', 'surrogateescape')
            if len(nm) > 255:
                raise AnmError('bone name too long: %r' % b.name)
            out.append(struct.pack('<6f4HBB', b.t.vmin, b.t.vrange, b.r.vmin, b.r.vrange, b.s.vmin, b.s.vrange,
                                   nfr, nt, nr, ns, b.flags, len(nm)) + nm)
        else:
            if b.name_raw is not None:
                raw = b.name_raw
            else:
                nm = b.name.encode('utf-8', 'surrogateescape')
                if len(nm) > 31:
                    raise AnmError('bone name longer than 31 bytes: %r' % b.name)
                raw = nm.ljust(32, b'\0')
            if ver == 5:
                if ns:
                    raise AnmError('ANIMSET5 has no scale track (bone %r)' % b.name)
                out.append(raw + struct.pack('<4f4H', b.t.vmin, b.t.vrange, b.r.vmin, b.r.vrange, nfr, nt, nr, b.flags))
            else:
                if b.flags:
                    raise AnmError('ANIMSET4 has no flags field (bone %r)' % b.name)
                out.append(raw + struct.pack('<6f4H', b.t.vmin, b.t.vrange, b.s.vmin, b.s.vrange, b.r.vmin, b.r.vrange,
                                             nfr, nt, ns, nr))
    return b''.join(out)


def _data_bytes(clip):
    out = []
    for b in clip.bones:
        for kind, tr in (('t', b.t), ('s', b.s), ('r', b.r)):
            n = len(tr.frames)
            if len(tr.codes) != n * tr.comps:
                raise AnmError('bone %r: %d frames but %d codes' % (b.name, n, len(tr.codes)))
            if n:
                if b.flags & _FULL[kind]:
                    if list(tr.frames) != list(range(b.nframes)):
                        raise AnmError('bone %r: full-track flag needs a key on every frame' % b.name)
                else:
                    out.append(_u16_bytes(tr.frames))
                out.append(_u16_bytes(tr.codes))
    return b''.join(out)


def _evnt_bytes(events):
    parts = [struct.pack('<H', len(events))]
    for e in events:
        parts.append(struct.pack('<I', e.frame) + _wstr(e.name) + _wstr(e.sparam) + struct.pack('<i', e.iparam))
    return b''.join(parts)


def _cprp_bytes(props):
    parts = [struct.pack('<H', len(props))]
    for k, v in props:
        parts.append(_wstr(k) + _wstr(v))
    return b''.join(parts)


def write(clip):
    """Serialize a Clip to bytes."""
    if clip.version not in (4, 5, 6):
        raise AnmError('unsupported version %r' % clip.version)
    payload = {
        b'FPS\0': struct.pack('<i', clip.fps),
        b'HEAD': _head_bytes(clip),
        b'DATA': _data_bytes(clip),
    }
    if clip.events is not None:
        payload[b'EVNT'] = _evnt_bytes(clip.events)
    if clip.props is not None:
        payload[b'CPRP'] = _cprp_bytes(clip.props)
    for tag, raw in clip.extra.items():
        payload[tag] = raw
    order = [t for t in (clip.chunk_order or []) if t in payload]
    for t in (b'FPS\0', b'HEAD', b'DATA', b'EVNT', b'CPRP'):
        if t in payload and t not in order:
            order.append(t)
    for t in payload:
        if t not in order:
            order.append(t)
    body = b''.join(t + struct.pack('>I', len(payload[t])) + payload[t] for t in order)
    kind = b'ANIMSET%d' % clip.version
    return b'FORM' + struct.pack('>I', len(body) + 12) + kind + struct.pack('>I', len(body)) + body


# --------------------------------------------------------------------------- helpers

def reencode(clip):
    """A copy of `clip` whose every track is re-quantized from its decoded floats alone
    (new vmin/vrange and codes); key frames, flags, names and chunks are kept."""
    out = Clip(clip.version, clip.fps, [], None if clip.events is None else list(clip.events),
               None if clip.props is None else list(clip.props), list(clip.chunk_order or []), dict(clip.extra))
    for b in clip.bones:
        nb = Bone(b.name, b.flags, b.nframes)
        nb.name_raw = b.name_raw
        for attr, comps in (('t', 3), ('s', 3), ('r', 4)):
            tr = getattr(b, attr)
            if len(tr) and math.isfinite(tr.vmin) and math.isfinite(tr.vrange):
                setattr(nb, attr, Track.from_keys(comps, tr.keys()))
            else:  # nothing to quantize (no keys, or a vanilla track with NaN/inf parameters):
                # keep the record as it is
                setattr(nb, attr, Track(comps, tr.vmin, tr.vrange, array('H', tr.frames), array('H', tr.codes)))
        out.bones.append(nb)
    return out


def continuous_quats(keys):
    """Flip signs so that consecutive quaternion keys lie in the same hemisphere."""
    out = []
    prev = None
    for f, q in keys:
        q = tuple(q)
        if prev is not None and sum(x * y for x, y in zip(prev, q)) < 0:
            q = tuple(-x for x in q)
        out.append((f, q))
        prev = q
    return out


def reduce_keys(keys, tol, rot=False):
    """Drop keys that interpolation between the kept neighbours reproduces within `tol`
    (component-wise for t/s, degrees for r).  The first and last keys are kept.
    keys must be dense or sparse [(frame, values)], frames ascending."""
    if len(keys) <= 2:
        if len(keys) == 2 and _close(keys[0][1], keys[1][1], tol, rot):
            return keys[:1]
        return list(keys)
    if all(_close(keys[0][1], v, tol, rot) for _, v in keys):
        return keys[:1]
    kept = [keys[0]]
    i = 0
    n = len(keys)
    while i < n - 1:
        j = i + 2
        best = i + 1
        while j < n:
            fa, va = keys[i]
            fb, vb = keys[j]
            ok = True
            for k in range(i + 1, j):
                fk, vk = keys[k]
                u = (fk - fa) / (fb - fa)
                guess = _slerp(va, vb, u) if rot else _lerp(va, vb, u)
                if not _close(guess, vk, tol, rot):
                    ok = False
                    break
            if not ok:
                break
            best = j
            j += 1
        kept.append(keys[best])
        i = best
    return kept


def _close(a, b, tol, rot):
    if rot:
        return quat_angle_deg(a, b) <= tol
    return max(abs(x - y) for x, y in zip(a, b)) <= tol


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def quat_angle_deg(a, b):
    """Angle of the rotation between two unit quaternions (sign-insensitive)."""
    d = abs(sum(x * y for x, y in zip(a, b)))
    na = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b)) or 1.0
    return math.degrees(2 * math.acos(min(1.0, d / na)))


if __name__ == '__main__':
    # python -I anm.py FILE.anm [--bone NAME]   summary, or the decoded keys of one bone
    import sys
    args = sys.argv[1:]
    want = None
    if '--bone' in args:
        i = args.index('--bone')
        want = args[i + 1]
        del args[i:i + 2]
    for p in args:
        with open(p, 'rb') as f:
            raw = f.read()
        c = read(raw)
        print(p, c, 'roundtrip', write(c) == raw)
        if c.props:
            print('  CPRP', c.props)
        for e in c.events or []:
            print('  EVNT', e)
        for b in c.bones:
            if want is None:
                print('  %-24s flags=%d T=%-4d R=%-4d S=%-4d' % (b.name, b.flags, len(b.t), len(b.r), len(b.s)))
            elif b.name == want:
                print(' ', b)
                for kind in 'tsr':
                    for fr, v in getattr(b, kind).keys():
                        print('   %s %4d  %s' % (kind, fr, ' '.join('%+.6f' % x for x in v)))
