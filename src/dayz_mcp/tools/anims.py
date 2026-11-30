"""Animation clips (`.anm`): what a clip holds, and one of its frames drawn.

A clip is a file of the project (absolute, or relative to the repository or to
`build.project_root`) or one of the game's player clips, named the way an `.asi` names it:
`dz/anims/anm/player/gestures/sit/p_cro_sit_loop.anm` is read straight out of the game's
`anims_anm_player.pbo`, nothing unpacked.

The codec (`assets/anm.py`) reads every clip the 1.30 game ships and writes each back byte
for byte; clips it writes from new float keys load and play in the game. The layout and the
evidence are in the dayz-modding skill, references/anm-format.md.
"""
from __future__ import annotations

from pathlib import Path

from ..assets import anim_draw, anm
from ..assets import skeleton as sk
from ..errors import Result, fail, ok
from . import session
from .assets import _locate
from .project import require_project

_SKELETONS: dict[str, sk.Skeleton] = {}
_FLAG_NAMES = ((anm.FLAG_ADDITIVE, "additive"), (anm.FLAG_NO_TRANSLATION, "no_t"), (anm.FLAG_NO_ROTATION, "no_r"))
KEYS_SHOWN = 400


def _load(prof, source: str):
    """(clip, where, raw bytes, refusal)."""
    entry = sk.game_clip_entry(source)
    if entry is not None:
        game = session.game()
        if not game:
            return None, "", b"", fail("the game install is not known", hint="set machine.game in dayz-mcp.local.toml")
        try:
            data = sk.game_entry(game, sk.PLAYER_CLIPS[0], entry)
        except (OSError, FileNotFoundError) as e:
            return None, "", b"", fail(str(e), hint="a game clip is named from dz/anims/anm/player/ down, as an .asi names it")
        where = f"{sk.PLAYER_CLIPS[0]}:{entry}"
    else:
        path, tried = _locate(prof, source)
        if path is None:
            return None, "", b"", fail(
                f"no such file: {source}",
                hint="looked in " + "; ".join(tried) + " -- or name a game clip as dz/anims/anm/player/...",
            )
        data = path.read_bytes()
        where = str(path)
    try:
        clip = anm.read(data)
    except anm.AnmError as e:
        return None, where, data, fail(f"{where} is not a clip this reads: {e}",
                                 hint="ANIMSET4, 5 and 6 are read; a .txa is the text source Workbench compiles")
    return clip, where, data, None


def _flags(value: int) -> list[str]:
    names = [n for bit, n in _FLAG_NAMES if value & bit]
    rest = value & ~sum(bit for bit, _n in _FLAG_NAMES)
    if rest:
        names.append(hex(rest))
    return names


def anim_inspect(source: str, bone: str = "") -> Result:
    """What one clip holds: its version, frame rate, frames, events, export properties and,
    bone by bone, its flags and key counts. With `bone`, that bone's decoded keys too
    (translation in metres, rotation as x y z w, at most 400 of each).

    `round_trip` says whether writing the clip back gives the same bytes -- true for every
    clip the game ships, so false means a file this codec reads differently from its maker.

    Flags: `additive` keys are a difference put on the pose underneath (the game's action
    clips layer upper-body bones this way); `no_t` / `no_r` mark a bone with no translation
    or rotation keys, which keeps the skeleton's own.
    """
    guard = require_project()
    if guard:
        return guard
    clip, where, raw, refusal = _load(session.profile(), source)
    if refusal:
        return refusal
    frames = clip.frame_count
    data = {
        "source": where,
        "version": f"ANIMSET{clip.version}",
        "fps": clip.fps,
        "frames": frames,
        "seconds": round((frames - 1) / clip.fps, 3) if clip.fps else None,
        "chunks": [t.decode("ascii", "replace").rstrip("\0") for t in (clip.chunk_order or [])],
        "round_trip": anm.write(clip) == raw,
        "bones": [
            {"name": b.name, "flags": _flags(b.flags), "t": len(b.t), "r": len(b.r), "s": len(b.s)}
            for b in clip.bones
        ],
        "events": [{"frame": e.frame, "name": e.name, "string": e.sparam, "int": e.iparam} for e in (clip.events or [])],
        "properties": [{"key": k, "value": v} for k, v in (clip.props or [])],
    }
    if bone:
        try:
            b = clip.bone(bone)
        except KeyError:
            return fail(f"{where} has no bone {bone}", hint="its bones: " + ", ".join(clip.names()[:60]))
        data["keys"] = {
            kind: [[f, [round(x, 6) for x in v]] for f, v in getattr(b, kind).keys()[:KEYS_SHOWN]]
            for kind in ("t", "r", "s")
        }
    return ok(data)


def _skeleton() -> sk.Skeleton | None:
    game = session.game()
    if not game:
        return None
    if game not in _SKELETONS:
        _SKELETONS[game] = sk.load_game_skeleton(game)
    return _SKELETONS[game]


def anim_render(source: str, frame: float = 0.0, output: str = "", ghost: str = "", ghost_frame: float = 0.0) -> Result:
    """Draw one frame of a clip as a stick figure, front, side and top, on the game's own
    skeleton: a PNG with Pillow installed, an SVG without. `ghost` draws a second clip (at
    `ghost_frame`) in grey behind it -- the vanilla pose a new clip was made from, say.

    What it draws is offline forward kinematics, not the engine: no blending, no IK, no
    layers. It agreed with the frames the game reports for the body's bones to 0.0 degrees
    (measured 2026-11-30), which is what makes it worth looking at before a stand boot.

    The answer carries a few heights over the clip's floor (y = 0): pelvis, head, lowest toe.
    """
    guard = require_project()
    if guard:
        return guard
    prof = session.profile()
    clip, where, _raw, refusal = _load(prof, source)
    if refusal:
        return refusal
    skel = _skeleton()
    if skel is None:
        return fail("the game install is not known", hint="the skeleton is read from the game's anims_workspaces.pbo")
    figs = []
    if ghost:
        gclip, _gwhere, _graw, grefusal = _load(prof, ghost)
        if grefusal:
            return grefusal
        gw = sk.world_pose(skel, sk.local_pose(skel, gclip, ghost_frame))
        segs, head = anim_draw.segments(skel, gw)
        figs.append((segs, head, "ghost"))
    w = sk.world_pose(skel, sk.local_pose(skel, clip, frame))
    segs, head = anim_draw.segments(skel, w)
    figs.append((segs, head, "main"))
    if output:
        out = Path(str(output).replace("\\", "/"))
        if not out.is_absolute():
            out = Path(prof.root) / out
    else:
        name = Path(where.split(":")[-1].replace("\\", "/")).stem
        out = Path(prof.root) / ".dayz-mcp" / "shots" / f"anim-{name}-f{int(frame)}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    written = anim_draw.draw(figs, f"{where}  frame {frame:g} / {clip.frame_count}", str(out))
    toes = [w[n][0][1] for n in ("LeftToeBase", "RightToeBase") if n in w]
    return ok({
        "path": written,
        "source": where,
        "frame": frame,
        "frames": clip.frame_count,
        "pelvis_y": round(w["Pelvis"][0][1], 3),
        "head_y": round(w["Head"][0][1], 3),
        "lowest_toe_y": round(min(toes), 3) if toes else None,
        "note": "" if written.endswith(".png") else "Pillow is not installed: written as SVG",
    })

