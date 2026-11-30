# `.anm` clips (Enfusion ANIMSET4/5/6): the format, and writing your own

Measured 2026-11-30 against the 1.30 game (`Addons/anims_anm_player.pbo`: 7,415 player clips)
and checked in game on DayZDiag 1.30.164423. The `dayz` MCP reads and writes these files
(`src/dayz_mcp/assets/anm.py`, standard library only) and has two tools for them:
`anim_inspect` (what a clip holds, a bone's keys) and `anim_render` (a frame as a stick
figure on the game's own skeleton). Labels below: **measured** (holds on every vanilla clip),
**inferred**, **guess**, **public source** (read in the unlicensed Rust reader
`arma-tools/arma-file-formats-rs`, `enfusion/anm/anm.rs`: facts only, no code taken).

| version | player clips | read then written back byte for byte |
|---|---:|---:|
| ANIMSET4 | 10 | 10 |
| ANIMSET5 | 2,398 | 2,398 |
| ANIMSET6 | 5,007 | 5,007 |

Infected and animal clips: 1,384 of 1,384. **Clips written by the codec from new float keys
(ANIMSET6) load and play in the game**: a held item's own standing, sitting and squatting
clips, 2026-11-30.

## 1. Container

```
"FORM"  u32 BE  = file length - 8
"ANIMSETn"                       n = 4, 5 or 6
u32 BE  = file length - 20
chunks to the end:  tag[4]  u32 BE size  payload[size]     no padding; odd offsets occur
```

The same bytes read as an IFF `FORM` of type `ANIM` holding one chunk `SET6` (public source).
Chunks, in this order (**measured**): `FPS\0 HEAD DATA`, then `EVNT` (events) and/or `CPRP`
(export properties) when present. Reforger's `EVN1/2/3` do not occur in DayZ.

- `FPS\0`: int32 LE. 30 in nearly every clip; 60 in four standing idles; 0 in one one-frame
  grip pose.
- `EVNT`: `u16 count`, then per event `u32 frame; str name; str string_param; i32 int_param`
  (`str` = u32 length including the NUL, bytes, NUL). Names such as `Step`, `Sound`,
  `SoundAttachment`, `LFootDown`, `ActionExec`, `BlendIn`, `Item_LinkRHand`.
- `CPRP`: `u16 count`, then key/value `str` pairs: `sourceFile` (the FBX on the maker's
  machine) and `profile` (the export preset, e.g. `Actions_05_UpperBodyADD_RArmABS_LArmABS`).

## 2. `HEAD`: one record per bone, no bone count

Records fill the chunk (**measured**: every HEAD ends on a record boundary).

**ANIMSET6**, 34 bytes plus the name, the parameters BEFORE the name:

| offset | type | field |
|---:|---|---|
| 0 | f32 ×6 | translation min, range; rotation min, range; scale min, range |
| 24 | u16 | the clip's frame count (the same in every record) |
| 26 | u16 ×3 | key counts: translation `nT`, rotation `nR`, scale `nS` |
| 32 | u8 | flags (section 4) |
| 33 | u8 | name length, then the name, ASCII, no NUL |

**ANIMSET5**, 56 bytes: `char[32]` name (NUL padded), f32 ×4 (translation min, range,
rotation min, range), u16 frame count, `nT`, `nR`, u16 flags. No scale track.
**ANIMSET4**, 64 bytes: `char[32]` name, f32 ×6 (translation, an unknown pair always (0, 1),
rotation), u16 frame count, `nT`, unknown count (always 0), `nR`. No flags.

## 3. `DATA`: keys, quantized

Per bone in HEAD order, three blocks: **translation, then scale, then rotation** (not the
HEAD order):

```
nT u16 frame numbers, then nT × 3 u16 (x y z)
nS u16 frame numbers, then nS × 3 u16
nR u16 frame numbers, then nR × 4 u16 (x y z w)
```

- **measured**: `len(DATA) = Σ (8·nT + 8·nS + 10·nR)` in every clip. DayZ stores the frame
  numbers even when a track has a key on every frame (the public source's Reforger files omit
  them and set flags 0x10/0x20/0x40; no DayZ bone has a flag ≥ 0x08).
- Frame numbers start at 0 and strictly increase; one key is a constant.
- `value = min + code × range / 65535`, one (min, range) per track for all components of all
  keys. The game's exporter truncates (code 65534 is the maximum in many tracks); a writer may
  round. Every rotation key of a body bone decodes to a unit quaternion.
- Dropped keys are rebuilt by linear interpolation (translation, scale) and slerp along the
  shorter arc (rotation): the data needs the shorter arc, 5,729 consecutive key pairs flip
  sign while under 5° apart. A track without keys keeps the skeleton's own value.

## 4. Flags

| bit | meaning | status |
|---:|---|---|
| 0x01 | additive: the keys are a difference put on the pose underneath | measured: identity deltas on flag-1 bones; export profiles named `ADD` |
| 0x02 | no translation keys | measured (ANIMSET6: exactly when `nT` = 0) |
| 0x04 | no rotation keys | measured (ANIMSET6: exactly when `nR` = 0) |

An action's upper-body clip is often split: the game's compass-reading loop keys
`Spine…Head` additive (identity deltas) and the right arm absolute (flag 2), so the arm's
pose there is a ready local rotation and the spine follows whatever is underneath.

## 5. Spaces and the skeleton

- Units metres, +Y up. **Clips face +Z with the character's right at +X**; rotations are
  `x y z w`; locals compose `world = parent * local` (Hamilton). Animated rotations are
  absolute locals in the same frame as the bind locals (non-additive bones).
- Clips carry no hierarchy. It is in the HEAD of the game's model
  `anims_workspaces.pbo` → `player/Models/player_m_editorpreview.xob` (148 bones): after the
  name blob, per bone 36 bytes: f32 t[3], f32 q[4] (parent-local bind), i16 next sibling,
  i16 first child, i16 unknown, u16 0. One root, `Scene_Root`; `RightHand` hangs off
  `RightForeArmRoll`, `Pelvis` and `EntityPosition` off `Scene_Root`. The bind pose faces −Z
  (half a turn about Y from the clips); it is an A-pose, pelvis at 1.00 m.
- **measured in game**: FK over a clip with this skeleton put `Spine3` and `Head` within
  0.0 degrees of the frames a client reports for a character playing it.

## 6. Where a held item goes (measured on a client, 2026-11-30)

- The item hangs on `RightHand_Dummy`, which the game puts at
  `hand * inverse(grip RightHandOrigin) * grip RightHand_Dummy`, the grip being the hold pose
  `.anm` named in `AddItemInHandsProfileIK` (it keys the hand, the fingers, `RightHandOrigin`
  and `RightHand_Dummy`). Offline this matched the game within 1 degree and 6 mm.
- A body clip that keys `RightHand_Dummy` itself takes the item with it instead. The game's
  `p_1hd_*` clips of items held at rest do (e.g. the one-handed campfire idle); a clip built
  on one of them for an item held anywhere else must drop that bone, or the item hangs in the
  air where the old hand was.
- On that bone the item's `GetTransform` axes are X = −dummy X, Y = dummy Z, Z = dummy Y.
  The model as drawn is that frame turned half round its vertical axis: its +Y (up in the
  model) along +dummy Z, its −Z along +dummy Y. A sheet held up to be read (the game's paper
  grip) shows its −Z side to its holder.
- On a dedicated server the bones `RightHand` and `RightForeArm` were not found by
  `GetBoneIndexByName` (nor on the client, from script), while `Spine3`, `Head` and
  `RightHand_Dummy` were: measure the dummy, not the hand.

## 7. Making a held item's own clips

What worked (an item's own animation set, references/items-and-processing.md "An item's own
animation set reaches the sitting gestures too"):

1. Body: a game clip for the pose (a sitting gesture's In/Loop/Out, the standing idle);
   rebuild every track from its decoded floats.
2. Arm: start from an arm that holds something before the chest on an upright torso (the
   compass loop's absolute right arm), then two-bone IK (shoulder → elbow → wrist, the elbow
   pointed down and out) to put the item where it is wanted, and turn the hand so the grip's
   item frame (section 6) faces where it should. Copying an arm's local rotations from a clip
   whose chest leans differently moves the hand with that lean.
3. Transitions: blend the arm from the game's (its hand on the ground while sitting down) to
   the held one over the second half of the In clip, and back over the first half of Out.
4. Drop `RightHand_Dummy` from the body (section 6). Reduce keys within a tolerance
   (0.05°, 0.5 mm): a 400-frame clip becomes 15-40 KB.
5. Look at frames with `anim_render` before a stand boot; the stand's word is final.

The game's crouch stands one foot forward and the other back on its toes, so a squat is
better built from the standing idle: pelvis down and leaned forward, both feet set flat under
the knees by leg IK. No vanilla clip has a symmetric deep squat.
