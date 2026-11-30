"""The player's skeleton, read from the game's own model, and forward kinematics over clips.

Clips carry no hierarchy (anm.py). The hierarchy and the bind pose are in the HEAD chunk of
an Enfusion model: `anims_workspaces.pbo` -> `player/Models/player_m_editorpreview.xob`
(148 bones). After the name table, one 36-byte record per bone:

    f32 t[3]   bind translation, parent-local, metres
    f32 q[4]   bind rotation, parent-local, x y z w
    i16 next sibling (-1 none)   i16 first child (-1 none)   i16 unknown   u16 0

Measured 2026-11-30 (1.30): the links give one root (`Scene_Root`); `characters_bodies.pbo` ->
`player_testing.xob` agrees on all 134 shared bones but the two hand IK targets.

Spaces, measured the same day: units are metres, +Y is up; clips face +Z with the
character's right at +X, while the model's bind pose faces -Z (turned half round about Y).
Local transforms compose as world = parent * local (Hamilton product, x y z w). With these,
offline FK of a clip put Spine3 and Head within 0.0 degrees of the frames the game reports for
a character playing it, and the item bone of a held item within 1 degree and 6 mm.

**Where the game puts a held item** (measured on a client, 2026-11-30): the item's bone,
`RightHand_Dummy`, sits at  hand * inverse(grip RightHandOrigin) * grip RightHand_Dummy,
the grip being the hold pose `.anm` named in `AddItemInHandsProfileIK` -- unless the body
clip itself keys `RightHand_Dummy` (the game's `p_1hd_*` clips of items held at rest do),
which then carries the item with it. On that bone the item's `GetTransform` axes are
X = -dummy X, Y = dummy Z, Z = dummy Y, and the model as drawn is that frame turned half
round its vertical axis: its +Y along +dummy Z, its -Z (the side a sheet held up to the eyes
shows them) along +dummy Y.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path

from . import anm

#: The game's model the skeleton is read from: (archive, entry inside it).
SKELETON_SOURCE = ("anims_workspaces.pbo", "player\\Models\\player_m_editorpreview.xob")
#: The game's archive of player clips; a `dz/anims/anm/player/...` path is an entry of it.
PLAYER_CLIPS = ("anims_anm_player.pbo", "dz\\anims\\anm\\player\\")


class SkeletonError(ValueError):
    pass


class Skeleton:
    def __init__(self, names, parents, bind_t, bind_q):
        self.names = list(names)
        self.parents = list(parents)
        self.bind_t = list(bind_t)
        self.bind_q = list(bind_q)
        self.index = {n: i for i, n in enumerate(self.names)}

    def parent_of(self, name: str) -> str | None:
        p = self.parents[self.index[name]]
        return None if p < 0 else self.names[p]

    def chain(self, name: str) -> list[str]:
        """The bone and its ancestors, root first."""
        out = []
        i = self.index[name]
        while i >= 0:
            out.append(self.names[i])
            i = self.parents[i]
        return out[::-1]


def parse_xob(data: bytes) -> Skeleton:
    """The bone table of an XOB6 model's HEAD chunk."""
    if data[:4] != b"FORM" or data[8:12] != b"XOB6" or data[12:16] != b"HEAD":
        raise SkeletonError("not an XOB6 model with a leading HEAD chunk")
    h = 20
    nbones = struct.unpack_from("<H", data, h + 0x2E)[0]
    blob_len = struct.unpack_from("<I", data, h + 0x38)[0]
    blob = data[h + 0x3C:h + 0x3C + blob_len]
    names = [x.decode("ascii", "replace") for x in blob.split(b"\0")[:-1]]
    if len(names) != nbones + 2:
        raise SkeletonError(f"expected {nbones + 2} names, found {len(names)}")
    bone_names = names[1:1 + nbones]  # names[0] is the object, names[-1] the mesh
    rec = h + 0x3C + blob_len + 6
    t, q, sib, child = [], [], [], []
    for k in range(nbones):
        o = rec + 36 * k
        t.append(struct.unpack_from("<3f", data, o))
        q.append(struct.unpack_from("<4f", data, o + 12))
        s, c = struct.unpack_from("<hh", data, o + 28)
        sib.append(s)
        child.append(c)
    parents = [-1] * nbones
    for i in range(nbones):
        c = child[i]
        guard = 0
        while c != -1:
            parents[c] = i
            c = sib[c]
            guard += 1
            if guard > nbones:
                raise SkeletonError("sibling links loop")
    roots = [i for i in range(nbones) if parents[i] == -1]
    if roots != [0]:
        raise SkeletonError(f"expected one root, got {roots}")
    return Skeleton(bone_names, parents, t, q)


def game_entry(game: str | Path, archive: str, entry: str) -> bytes:
    """One file of an archive in the game's Addons folder, read in place."""
    from ..knowledge.pbo import read_entry, read_index

    path = Path(game) / "Addons" / archive
    want = entry.replace("/", "\\").lower()
    with path.open("rb") as fh:
        entries, _props, _start = read_index(fh, wanted=lambda n: n.replace("/", "\\").lower() == want)
        if not entries:
            raise FileNotFoundError(f"{entry} is not in {path}")
        return read_entry(fh, entries[0])


def load_game_skeleton(game: str | Path) -> Skeleton:
    return parse_xob(game_entry(game, *SKELETON_SOURCE))


def game_clip_entry(path: str) -> str | None:
    """`dz/anims/anm/player/x/y.anm` -> `x\\y.anm` inside anims_anm_player.pbo, else None."""
    p = path.replace("/", "\\").lower().lstrip("\\")
    prefix = PLAYER_CLIPS[1]
    if p.startswith(prefix):
        return p[len(prefix):]
    return None


# ------------------------------------------------------------------ quaternions, x y z w

def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def qconj(a):
    return (-a[0], -a[1], -a[2], a[3])


def qnorm(a):
    n = math.sqrt(sum(x * x for x in a)) or 1.0
    return tuple(x / n for x in a)


def qrot(q, v):
    """v turned by the unit quaternion q."""
    x, y, z, w = q
    vx, vy, vz = v
    tx = 2 * (y * vz - z * vy)
    ty = 2 * (z * vx - x * vz)
    tz = 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty),
            vy + w * ty + (z * tx - x * tz),
            vz + w * tz + (x * ty - y * tx))


#: Half a turn about Y: the bind pose (facing -Z) into clip space (facing +Z).
HALF_TURN_Y = (0.0, 1.0, 0.0, 0.0)


def tmul(a, b):
    """Compose two (t, q) transforms: a then b."""
    (ta, qa), (tb, qb) = a, b
    rt = qrot(qa, tb)
    return ((ta[0] + rt[0], ta[1] + rt[1], ta[2] + rt[2]), qnorm(qmul(qa, qb)))


def tinv(a):
    t, q = a
    qi = qconj(q)
    rt = qrot(qi, t)
    return ((-rt[0], -rt[1], -rt[2]), qi)


# ------------------------------------------------------------------ poses

def local_pose(skel: Skeleton, clip: anm.Clip | None, frame: float) -> dict:
    """{bone: (t, q)} for every skeleton bone at `frame`: the clip's keys where it has them
    (an additive bone's keys put on the bind pose), the bind pose elsewhere."""
    names = set(clip.names()) if clip is not None else set()
    out = {}
    for i, n in enumerate(skel.names):
        t, q = skel.bind_t[i], skel.bind_q[i]
        if n in names:
            b = clip.bone(n)
            s = b.sample(frame)
            if b.flags & anm.FLAG_ADDITIVE:
                if s["t"]:
                    t = tuple(x + y for x, y in zip(t, s["t"]))
                if s["r"]:
                    q = qmul(q, s["r"])
            else:
                if s["t"]:
                    t = s["t"]
                if s["r"]:
                    q = s["r"]
        out[n] = (tuple(t), tuple(q))
    return out


def world_pose(skel: Skeleton, local: dict) -> dict:
    """{bone: (t, q)} parent-local for every bone -> the same in the clip's space."""
    out = {}
    for i, n in enumerate(skel.names):  # parents come before their children in the table
        t, q = local[n]
        p = skel.parents[i]
        if p < 0:
            out[n] = (tuple(t), qnorm(q))
        else:
            out[n] = tmul(out[skel.names[p]], (t, q))
    return out


def grip_relative(grip: anm.Clip) -> tuple:
    """Where a hold pose puts the item's bone against the hand: inverse(RightHandOrigin) *
    RightHand_Dummy, both read off the grip clip's first frame."""
    o = grip.bone("RightHandOrigin").sample(0)
    d = grip.bone("RightHand_Dummy").sample(0)
    return tmul(tinv((tuple(o["t"]), o["r"])), (tuple(d["t"]), d["r"]))
