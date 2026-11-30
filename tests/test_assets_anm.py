"""The .anm codec and the skeleton FK, on synthetic clips; the game's clips under -m corpus.

Synthetic only in the default run: the game's clips are Bohemia's and are read where they
lie, never copied into this repository.
"""
from __future__ import annotations

import math
import os
import struct
from pathlib import Path

import pytest

from dayz_mcp.assets import anm
from dayz_mcp.assets import skeleton as sk


def _clip(version=6):
    root = anm.Bone.from_keys("Scene_Root", 3, r=[(0, (0.0, 0.0, 0.0, 1.0))])
    pelvis = anm.Bone.from_keys(
        "Pelvis", 3,
        t=[(0, (0.0, 1.0, 0.0)), (1, (0.0, 0.9, 0.1)), (2, (0.0, 0.8, 0.2))],
        r=[(0, (0.5, 0.5, -0.5, -0.5)), (2, (0.0, 0.0, 0.0, 1.0))],
    )
    spine = anm.Bone.from_keys("Spine", 3, r=[(0, (0.0, 0.0, 0.0, 1.0))], flags=anm.FLAG_NO_TRANSLATION | anm.FLAG_ADDITIVE)
    events = [anm.Event(1, "Step", "shoe", 3)] if version != 4 else None
    props = [("profile", "Test_FullBody")] if version == 6 else None
    if version != 6:
        for b in (root, pelvis, spine):
            b.s = anm.Track(3, 1.0, 0.0)
    if version == 4:
        for b in (root, pelvis, spine):
            b.flags = 0
    return anm.Clip.new([root, pelvis, spine], fps=30, version=version, events=events, props=props)


@pytest.mark.parametrize("version", [6, 5, 4])
def test_a_written_clip_reads_back_and_rewrites_byte_for_byte(version):
    blob = anm.write(_clip(version))
    assert blob[:4] == b"FORM" and blob[8:16] == b"ANIMSET%d" % version
    assert struct.unpack(">I", blob[4:8])[0] == len(blob) - 8
    back = anm.read(blob)
    assert back.version == version and back.fps == 30 and back.frame_count == 3
    assert back.names() == ["Scene_Root", "Pelvis", "Spine"]
    assert anm.write(back) == blob


def test_values_come_back_within_half_a_step():
    back = anm.read(anm.write(_clip()))
    pel = back.bone("Pelvis")
    for (f, v), want in zip(pel.t.keys(), [(0.0, 1.0, 0.0), (0.0, 0.9, 0.1), (0.0, 0.8, 0.2)]):
        assert all(abs(a - b) <= pel.t.max_error() + 1e-9 for a, b in zip(v, want)), (f, v)
    q = pel.sample(2)["r"]
    assert anm.quat_angle_deg(q, (0.0, 0.0, 0.0, 1.0)) < 0.01


def test_flags_say_which_tracks_are_absent():
    back = anm.read(anm.write(_clip()))
    assert back.bone("Pelvis").flags == 0
    spine = back.bone("Spine")
    assert spine.flags & anm.FLAG_NO_TRANSLATION and spine.flags & anm.FLAG_ADDITIVE
    assert len(spine.t) == 0 and len(spine.r) == 1


def test_events_and_properties_survive():
    back = anm.read(anm.write(_clip()))
    assert [(e.frame, e.name, e.sparam, e.iparam) for e in back.events] == [(1, "Step", "shoe", 3)]
    assert back.props == [("profile", "Test_FullBody")]


def test_sampling_interpolates_between_keys_along_the_shorter_arc():
    a = (0.0, 0.0, 0.0, 1.0)
    b = (0.0, 0.0, -math.sin(math.radians(45)), -math.cos(math.radians(45)))  # 90 deg, written with w < 0
    bone = anm.Bone.from_keys("B", 3, r=[(0, a), (2, b)])
    mid = anm.sample(bone.r, 1, True)
    assert abs(anm.quat_angle_deg(mid, a) - 45.0) < 0.05


def test_reduce_keys_keeps_what_interpolation_cannot_rebuild():
    dense = [(f, (0.0, f * 0.1, 0.0)) for f in range(10)] + [(10, (0.0, 0.0, 0.0))]
    kept = anm.reduce_keys(dense, 1e-6)
    assert [f for f, _v in kept] == [0, 9, 10]


def test_garbage_is_refused_with_a_reason():
    with pytest.raises(anm.AnmError):
        anm.read(b"FORM\x00\x00\x00\x04JUNK")
    blob = bytearray(anm.write(_clip()))
    blob[-3] ^= 0xFF  # still parses: values change, structure does not
    anm.read(bytes(blob))
    with pytest.raises(anm.AnmError):
        anm.read(bytes(blob[:-5]))


def _toy_skeleton():
    # root at the origin, a child 1 m up, a grandchild 1 m along the child's +X
    return sk.Skeleton(["Root", "A", "B"], [-1, 0, 1],
                       [(0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)],
                       [(0.0, 0.0, 0.0, 1.0)] * 3)


def test_forward_kinematics_composes_parent_then_local():
    skel = _toy_skeleton()
    quarter_z = (0.0, 0.0, math.sin(math.radians(45)), math.cos(math.radians(45)))  # +X -> +Y
    local = sk.local_pose(skel, None, 0)
    local["A"] = (local["A"][0], quarter_z)
    w = sk.world_pose(skel, local)
    assert all(abs(a - b) < 1e-9 for a, b in zip(w["B"][0], (0.0, 2.0, 0.0)))


def test_an_additive_key_is_put_on_the_bind_pose():
    skel = _toy_skeleton()
    quarter_z = (0.0, 0.0, math.sin(math.radians(45)), math.cos(math.radians(45)))
    a = anm.Bone.from_keys("A", 1, r=[(0, quarter_z)], flags=anm.FLAG_NO_TRANSLATION | anm.FLAG_ADDITIVE)
    clip = anm.Clip.new([a])
    w = sk.world_pose(skel, sk.local_pose(skel, clip, 0))
    assert all(abs(x - y) < 1e-4 for x, y in zip(w["B"][0], (0.0, 2.0, 0.0)))


def test_the_grip_puts_the_item_bone_against_the_hand():
    origin = anm.Bone.from_keys("RightHandOrigin", 1, t=[(0, (0.0, 0.0, 0.0))],
                                r=[(0, (0.0, 0.0, math.sin(math.radians(45)), math.cos(math.radians(45))))])
    dummy = anm.Bone.from_keys("RightHand_Dummy", 1, t=[(0, (0.1, 0.0, 0.0))], r=[(0, (0.0, 0.0, 0.0, 1.0))])
    t, q = sk.grip_relative(anm.Clip.new([origin, dummy]))
    # inverse(origin) turns the dummy's offset by -90 deg about Z: +X -> -Y
    assert all(abs(a - b) < 1e-4 for a, b in zip(t, (0.0, -0.1, 0.0)))


GAME = os.environ.get("DAYZ_MCP_GAME", "")


def _game() -> Path:
    if not GAME:
        pytest.skip("DAYZ_MCP_GAME is not set (tests/samples.local.toml)")
    return Path(GAME)


@pytest.mark.corpus
def test_every_player_clip_of_the_game_rewrites_byte_for_byte():
    game_dir = _game()
    from dayz_mcp.knowledge.pbo import read_entry, read_index

    path = game_dir / "Addons" / sk.PLAYER_CLIPS[0]
    if not path.is_file():
        pytest.skip(f"{path} is not installed")
    bad = []
    count = 0
    with path.open("rb") as fh:
        entries, _props, _start = read_index(fh, wanted=lambda n: n.lower().endswith(".anm"))
        for e in entries:
            data = read_entry(fh, e)
            count += 1
            if anm.write(anm.read(data)) != data:
                bad.append(e.name)
    assert count > 7000
    assert bad == []


@pytest.mark.corpus
def test_the_game_skeleton_reads_with_one_root():
    game_dir = _game()
    if not (game_dir / "Addons" / sk.SKELETON_SOURCE[0]).is_file():
        pytest.skip("the game's anims_workspaces.pbo is not installed")
    skel = sk.load_game_skeleton(game_dir)
    assert skel.names[0] == "Scene_Root" and len(skel.names) >= 140
    assert skel.parent_of("RightHand") == "RightForeArmRoll"
    w = sk.world_pose(skel, sk.local_pose(skel, None, 0))
    assert 0.9 < w["Pelvis"][0][1] < 1.1          # the bind pose stands, pelvis about 1 m up


# ------------------------------------------------------------------ the tools


def _open(tmp_path):
    from conftest import make_project
    from dayz_mcp import tools
    from dayz_mcp.tools import session

    session.reset()
    root = make_project(tmp_path)
    assert tools.project_open(str(root)).ok
    return root


def test_anim_inspect_reads_a_project_clip_and_says_it_round_trips(tmp_path):
    from dayz_mcp import tools

    root = _open(tmp_path)
    (root / "MyMod" / "toy.anm").write_bytes(anm.write(_clip()))
    answer = tools.anim_inspect("MyMod/toy.anm", bone="Pelvis")
    assert answer.ok, answer.error
    d = answer.data
    assert d["version"] == "ANIMSET6" and d["frames"] == 3 and d["round_trip"] is True
    assert [b["name"] for b in d["bones"]] == ["Scene_Root", "Pelvis", "Spine"]
    assert d["bones"][2]["flags"] == ["additive", "no_t"]
    assert len(d["keys"]["t"]) == 3 and d["events"][0]["name"] == "Step"


def test_anim_inspect_names_where_it_looked(tmp_path):
    from dayz_mcp import tools

    _open(tmp_path)
    answer = tools.anim_inspect("MyMod/nothing.anm")
    assert not answer.ok and "looked in" in answer.hint


def test_anim_inspect_refuses_what_is_not_a_clip(tmp_path):
    from dayz_mcp import tools

    root = _open(tmp_path)
    (root / "MyMod" / "x.anm").write_bytes(b"FORM\x00\x00\x00\x04JUNK")
    answer = tools.anim_inspect("MyMod/x.anm")
    assert not answer.ok and "is not a clip" in answer.error
