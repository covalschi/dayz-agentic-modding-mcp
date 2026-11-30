# Items, containers, recipes & processing

How to define items (science devices, samples, data carriers), control what fits inside
them, and transform items into other items or rewards. Verified against 1.29 (124708); cited
vanilla lines re-checked against 1.30.164200 (`scripts.pbo` 127662) on 2026-11-01.

## Defining a new item (config.cpp → CfgVehicles)

```cpp
class CfgPatches
{
    class MyMod_Items { requiredAddons[] = {"DZ_Data", "DZ_Gear_Tools"}; };
};

class CfgVehicles
{
    class Inventory_Base;                       // external class declare

    class MyMod_Microscope : Inventory_Base
    {
        scope = 2;                              // 2 = spawnable/public
        displayName = "$STR_mymod_microscope";  // $STR_ prefix in config.cpp! or literal text
        descriptionShort = "$STR_mymod_microscope_desc";
        model = "\dz\gear\radio\WalkieTalkie.p3d";   // reuse a vanilla model (this is PersonalRadio's) or your own .p3d
        weight = 4000;                          // grams
        itemSize[] = {3, 3};                    // inventory cells W×H
        itemsCargoSize[] = {4, 3};              // it has cargo (container) — omit if none
        canBeDigged = 0;
        rotatable = 1;
        physLayer = "item_large";
    };
};
```

Notes:
- Stringtable key prefixes differ by context (verified: production configs use
  `displayName = "$STR_PDAName";` — DLCSlots):

  | Context | Prefix |
  |---|---|
  | config.cpp (`displayName`, `descriptionShort`, ...) | `$STR_name` |
  | scripts (`m_Text`, `SetText`, ...) and .layout files | `#STR_name` |
  | inputs.xml `loc=` attribute | bare key, no prefix |

- With no custom model, reuse vanilla `model=` paths (grep the extracted game data or the
  wiki for `.p3d` paths). Retexture-only variants use `hiddenSelectionsTextures[]`.
- The script class (4_World) must match the classname:
  `class MyMod_Microscope : ItemBase { ... }` — actually inherit the script base matching
  the config base (`Inventory_Base` configs pair with `ItemBase` scripts).
- Container/furniture donors: extend the vanilla SCRIPT class matching the config parent,
  not bare `ItemBase` — vanilla behaviors live script-side. Example: barrels' open/close,
  netsync and persistence live in `class Barrel_ColorBase : DeployableContainer_Base`
  (4_World/Entities/ItemBase/Barrel_ColorBase.c:1). Locate the script class by grepping
  4_World for the config parent name; add the owning data addon to `requiredAddons[]`
  (e.g. `"DZ_Gear_Containers"` for barrels).
- Attachments-based devices: define `class DefaultSlot;`-style attachment slots via
  `attachments[] = {"MySlotName"};` + `CfgSlots` entry; then gate with
  `CanReceiveAttachment`. Cargo-based devices just need `itemsCargoSize[]`.
- Vanilla bug T148506 (community-reported, Bohemia ticket, won't-fix): if the vanilla item
  declares `inventorySlot = "X";` as a STRING, a modded `inventorySlot[] += {"MyMod_Slot"};`
  is silently dropped at config parse — no RPT error, the item just never fits the slot.
  Workaround: redeclare the full array including the original value:
  `inventorySlot[] = {"X", "MyMod_Slot"};`.

### Static container config checklist (community-reported, unverified)

Silent-failure omissions reported for custom `Container_Base`/static device configs —
canonical full pattern: vanilla WoodenCrate in `DZ\gear\camping\config.cpp`:

- A `class Cargo` block may be required even for non-cargo containers on some engine
  builds (`itemsCargoSize[] = {0,0}; openable = 0;`) — or inherit `Inventory_Base` instead.
- Without a `class GlobalArmor` block (damage classes keyed by CfgAmmo classnames; field is
  `damage =`, not `hit =`) projectile impacts may not register — "bullets pass through"
  despite a valid FireGeometry.
- `healthLevels[]` must be NESTED inside `class DamageSystem > class GlobalHealth >
  class Health`; declared at config root it parses but does nothing, and legacy
  `healthLevelValues[]` silently breaks.

## Inventory gating (what fits into the device)

Verified hooks on ItemBase (ItemBase.c:4140+ in 1.30):

```c
class MyMod_Microscope : ItemBase
{
    override bool CanReceiveItemIntoCargo(EntityAI item)
    {
        if (!super.CanReceiveItemIntoCargo(item)) return false;
        return MyModSettings.Get().IsAcceptedInput("microscope", item.GetType()); // admin config decides
    }

    override bool CanReceiveAttachment(EntityAI attachment, int slotId)
    {
        if (!super.CanReceiveAttachment(attachment, slotId)) return false;
        return MyModSettings.Get().IsAcceptedInput("microscope", attachment.GetType());
    }
}
```

`GetType()` returns the config classname string — the key admins use in JSON config.
Also available: `CanPutInCargo(parent)` / `CanPutAsAttachment(parent)` (on the *item being
inserted* side) and `CanReleaseCargo`, `CanLoadItemIntoCargo`.

## Quantity, health, wetness

```c
item.GetQuantity(); item.GetQuantityMax(); item.SetQuantity(x);
item.AddQuantity(-25);                        // consume part of a stack/liquid
item.GetHealth01("", "Health");               // 0..1
item.GetHealthLevel("");                      // 0 pristine .. 4 ruined
item.IsRuined();
item.SetHealth("", "", newHealth);
item.GetWet(); item.AddWet(delta);
```

Damage states matter for processing yield — see vanilla `CraftTannedLeather.CanDo/Do`
(`4_World/Classes/Recipes/Recipes/CraftTannedLeather.c`) which scales output by pelt health
and consumes a percentage of lime quantity. Copy that yield-math pattern for balancing.

## Transforming items

```c
// In-place replace, preserving location (hands/inventory), server-side:
MiscGameplayFunctions.TurnItemIntoItem(oldItem, "MyMod_PreparedSlide", player);
// (4_World/Static/MiscGameplayFunctions.c:456 in 1.30; Ex variant takes a lambda for fine control)

// Delete + spawn separately (PlayerBase.c lines are 1.30):
GetGame().ObjectDelete(oldItem);
player.SpawnEntityOnGroundPos("MyMod_ResearchPoint", player.GetPosition()); // PlayerBase.c:6741
player.SpawnEntityOnGroundOnCursorDir("MyMod_ResearchPoint", 1.0);          // :6801
EntityAI reward = player.CreateInInventory("MyMod_ResearchPoint");           // :6846 — returns NULL if full!
// WARNING (verified 1.29 (124708), unchanged in 1.30): CreateInInventory does NOT fall back to
// ground — the vanilla doc comment at playerbase.c:6837 is stale; the implementation returns NULL
// when FindFirstFreeLocationForNewEntity fails. Canonical fallback (miscgameplayfunctions.c:1711):
// if (!reward) reward = player.SpawnEntityOnGroundOnCursorDir("MyMod_ResearchPoint", 0.5);
// On a PLAYER the fallback is different (verified 2026-09-08, humaninventory.c:65):
// HumanInventory.CreateInInventory tries GameInventory.CreateInInventory (inventory.c:876,
// which searches CARGO | ATTACHMENT -- so a wearable may be created WORN), and when that
// returns null it calls CreateInHands. "Spawn into the inventory" can therefore land in the
// hands or on the body; read the item's InventoryLocation afterwards instead of assuming.
// Seen 2026-11-30 (diag 1.30.164289): a script-made survivor with no clothes got a note "in
// its inventory" in its hands, and the box the mod handed it next with
// ServerTakeEntityToHands stayed on the ground. To keep the hands free, ask for a pocket
// only and create there:
//   InventoryLocation pocket = new InventoryLocation();
//   if (player.GetInventory().FindFirstFreeLocationForNewEntity("MyMod_Note",
//           FindInventoryLocationType.CARGO | FindInventoryLocationType.ATTACHMENT, pocket))
//       note = GameInventory.LocationCreateEntity(pocket, "MyMod_Note", ECE_IN_INVENTORY, RF_DEFAULT);

// Spawn piles with spread (used by vanilla crafting results):
MiscGameplayFunctions.CreateItemBasePilesDispersed("TannedLeather", posHead, posTarget,
    UAItemsSpreadRadius.NARROW, quantity, float.MAX, player);

// Spawn inside a container entity:
device.GetInventory().CreateInInventory("MyMod_SampleResidue");

// World-spawn (server): GetGame().CreateObjectEx("ClassName", pos, ECE_PLACE_ON_SURFACE);
```

All spawning/deleting is server-only. Wrap with `if (!GetGame().IsServer()) return;`.

### ECE creation flags (verified values, 3_Game/CE/CentralEconomy.c:7-41 in 1.30)

For `CreateObjectEx` / `SpawnEntity` variants; OR-combine as needed:

| Flag | Value | Effect |
|---|---|---|
| `ECE_TRACE` | 4 | trace under entity when placing |
| `ECE_CREATEPHYSICS` | 1024 | create collision envelope / physics |
| `ECE_EQUIP_ATTACHMENTS` / `ECE_EQUIP_CARGO` / `ECE_EQUIP` | 8192 / 16384 / 24576 | spawn with configured attachments / cargo / both |
| `ECE_NOSURFACEALIGN` | 262144 | do not align to terrain |
| `ECE_KEEPHEIGHT` | 524288 | keep given height, no surface trace |
| `ECE_NOLIFETIME` | 4194304 | "do not set lifetime when creating the object" (:30) — no CE despawn timer; consider for research outputs awaiting pickup |
| `ECE_NOPERSISTENCY_WORLD` / `ECE_NOPERSISTENCY_CHAR` | 8388608 / 16777216 | excluded from world / character saves |
| `ECE_DYNAMIC_PERSISTENCY` | 33554432 | spawns without persistency; enabled once a player takes it (:33) |
| `ECE_LOCAL` | 1073741824 | create object locally only (client visual — wrong side = desync) |
| composites | | `ECE_PLACE_ON_SURFACE` = 1060, `ECE_IN_INVENTORY` = 787456, `ECE_OBJECT_SWAP` = 787488 (:37-39) |

**A mod's own class placed in the world is removed by the central economy unless it is given a
lifetime** (measured 2026-09-17, cost a player's box overnight). `ECE_PLACE_ON_SURFACE` (1060)
does NOT include `ECE_NOLIFETIME` (4194304), so a deployed object keeps its config `lifetime` and
the CE cleanup takes it at the next sweep. A class absent from `types.xml` has no CE entry to
raise that value, so the object must raise it itself: `SetLifetime(seconds)` at creation AND
again after every load, because a loaded object starts its timer from the save. Renew it in
`EEOnAfterLoad` (server side), not in `EEInit`: the engine restores the saved lifetime AFTER
`EEInit` and overwrites a renewal made there (measured 2026-09-25). `EEDelete`
is the only hook that sees a world object leave; without a line there, a vanished object leaves no
trace to debug.

**`ECE_PLACE_ON_SURFACE` settles a spawn only from near the surface** (measured 2026-10-30, retail
1.30, 39 static stations of an `Inventory_Base` class on the Chernarus NW airfield, concrete at
339.0). Asked at `y = 0`, 339 m under the ground, every one stayed at exactly `y = 0`, invisible;
asked at `y = 339.03`, each settled on the surface, 0 to 7 cm up or down (339.000-339.095). So
`y = 0` does not mean "on the ground" for every class: give the real height, or take it from
`GetGame().SurfaceRoadY(x, z)` (proto native, 3_game/global/game.c:1177 in 1.30, counts roads
and runway concrete; its third parameter `RoadSurfaceDetection rsd` defaults to `LEGACY`, so
`(x, z)` still works) before the call. Yaw in `SetOrientation` is degrees clockwise from north:
`"1 0 1".VectorToAngles()` is `<45,0,0>` (1_core/proto/enconvert.c:346).

**For a building-class object `ECE_PLACE_ON_SURFACE` gives two different places** (measured
2026-11-11, diag 1.30.164289: a vanilla kiosk, `Land_City_Stand_Grocery`, created by a stand mod
with `CreateObjectEx(type, pos, ECE_PLACE_ON_SURFACE | ECE_NOLIFETIME | ECE_NOPERSISTENCY_WORLD)`
at `<4690, 339, 10190>` on runway concrete at 339.0, then `SetOrientation`). Created while the
mission started, the kiosk stood correctly on the ground with its origin at
`<4690.19, 340.77, 10192.47>`: lifted 1.77 m, because a building's origin is inside its model
and not at its foot, and moved 2.5 m aside of the asked point (the same numbers in four boots).
Deleted with `ObjectDelete` and created again by the same line in the running mission, it stood
at exactly the asked point, origin at ground level, half buried (eighteen times over four
boots). So this flag cannot place a building predictably. `ClippingInfo(minMax)` does not give
the lift either: its box reached 3.57 m below the origin, because a building's model carries a
foundation under the ground line, and a kiosk raised by that much stood with the foundation in
the air. What gave one place at the start and after every re-creation (four boots, eight
re-creations): the object spawner's own way (3_game/objectspawner.c:33), the exact position of
the origin with `ECE_SETUP | ECE_UPDATEPATHGRAPH | ECE_CREATEPHYSICS | ECE_NOLIFETIME` and
`RF_IGNORE` as the fourth argument, then `SetOrientation`. The position read back was the one
asked, to float rounding (`340.77` came back as `340.769989`). Take a building's position from
a placed object or an editor export, where it is the origin, not from where a player stands.

Ownership checks for `ActionCondition` ("is the input item inside THIS device?"):
`item.GetHierarchyRootPlayer()` — owning player or null (3_Game/Entities/EntityAI.c:882 in 1.30),
`item.GetHierarchyParent()` — direct container entity (:885). Both proto native.

## Crafting recipes (drag-item-onto-item crafting)

Vanilla "combine two items in inventory/hands" crafting. Good for simple conversions
that do NOT need a placed device; chains through devices should use Actions instead.

```c
// 4_World — the recipe:
class MyPreparationRecipe : RecipeBase
{
    override void Init()
    {
        m_Name = "#mymod_prepare_sample";       // shown in crafting UI
        m_IsInstaRecipe = false;
        m_AnimationLength = 1;                  // relative units
        m_AnywhereInInventory = true;

        InsertIngredient(0, "MyMod_MutantTailAny");   // ingredient slot 0 (accepts subclasses!)
        m_IngredientDestroy[0] = true;
        m_MinDamageIngredient[0] = -1; m_MaxDamageIngredient[0] = 3;

        InsertIngredient(1, "MyMod_PetriDish");
        m_IngredientDestroy[1] = false;

        AddResult("MyMod_PreparedSample");
        m_ResultSetFullQuantity[0] = true;
    }

    override bool CanDo(ItemBase ingredients[], PlayerBase player) { return true; }

    override void Do(ItemBase ingredients[], PlayerBase player, array<ItemBase> results, float specialty_weight)
    {
        // optional custom logic on completion (server); results already spawned
    }
}

// Registration — modded plugin (pattern from Bohemia's Test_Crafting sample):
modded class PluginRecipesManagerBase
{
    override void RegisterRecipies()
    {
        super.RegisterRecipies();
        RegisterRecipe(new MyPreparationRecipe);
        // UnregisterRecipe("CraftStoneKnife");  // removing vanilla recipes also possible
    }
}
```

`InsertIngredient` accepts base classes — `"Edible_Base"` matches all food. Useful for
admin-configurable frameworks: generate/check recipes dynamically instead of hardcoding.
Recipe fields: `m_MinQuantityIngredient[i]`, `m_MaxDamageIngredient[i]`,
`m_IngredientAddHealth[i]`, `m_IngredientAddQuantity[i]`, `m_IngredientUseSoftSkills[i]`,
`m_Specialty` (soft-skills rough/precise), `AddResult` + `m_ResultSetQuantity[i]`.
Access the manager at runtime: `PluginRecipesManager.Cast(GetPlugin(PluginRecipesManager))`.

Result placement — `m_ResultToInventory[i]` (RecipeBase.c:59). Vanilla recipes' own comment
(e.g. CraftArrowBone.c:53): `-2` = spawn result on the ground; `-1` = place anywhere in the
player's inventory; `>= 0` = switch position with ingredient number(value). 1.29 (124708)
reality, unchanged in 1.30 (`RecipeBase.SpawnItems`, :232-:261): `-1` → `player.GetInventory().CreateInInventory()`;
the `>= 0` swap branch is commented out (currently a no-op); every other value (incl. `-2`)
and any failed inventory placement falls through to
`SpawnEntityOnGroundRaycastDispersed(item, m_ResultSpawnDistance[i])`, `Error()` if that
fails too. Always set it explicitly per result. Actual craft duration =
`m_AnimationLength * 4.0` seconds (read 2026-11-01: recipebase.c:97 returns
`m_AnimationLength * CRAFTING_TIME_UNIT_SIZE`, and constants.c:675 sets that to 4.0).

### A recipe that makes nothing, and what bites in `CanDo` (measured 2026-11-25, diag 1.30)

A stand mod's "tool and card" recipe: the tool in the hands, a card dragged onto it, the card
changed in `Do`, nothing made.

- **No `AddResult` is fine**: `SpawnItems` loops over no results and `Do` runs (vanilla
  `PurifyWater` makes nothing either). Set every per-ingredient field in `Init`: the
  constructor leaves them 0 and 0 is not "off" (`m_MaxDamageIngredient` 0 refuses all but a
  pristine item, `m_IngredientSetHealth` 0 ruins it); -1 is "no check" or "do nothing".
- **Do not hand `ingredients` on to `super.CanDo`.** An override that began
  `if (!super.CanDo(ingredients, player)) return false;` and then read `ingredients[0]` threw
  `Index out of range (0 >= 0) 'ingredients'` there, and the virtual machine's exception
  left the override's answer to chance: the same tool and card crafted once and were refused
  the next time. Read the two items into locals first and do the base's one check yourself
  (no ingredient with attachments, recipebase.c:551-561); the game's own overrides of
  `CanDo` do not call super either.
- **`GetLengthInSecs()` may be overridden**, for a length from settings: the gesture asks the
  recipe on both sides (`CAContinuousCraft.Setup`), so a client needs the value too. From
  the press of the button to the server's `Do`: 10.3 s for a length of 8, 7.3 s for 5 --
  the length and about 2.3 s more, the character crouching first.
- **From the inventory**: an item dragged from a pocket or a backpack onto the item in the
  hands shut the inventory and offered `<m_Name> [HOLD]`. Let go early and the gesture
  breaks and the offer goes with it: drag again. An item in an attachment slot of a
  container lying in cargo cannot be dragged at all: the inventory draws such a container as
  one picture with no slots.
- **A `CanDo` that reads a synchronised setting refuses on the client too**: with the
  setting off, the dropped item made no action and the inventory stayed open.
- **The server's half without the gesture**, for a stand: `PerformRecipeServer(id, a, b,
  player)` with `RecipeIDFromClassname`; it calls `Error()` when its own check fails, so ask
  the recipe's `CheckIngredientMatch` (`CheckRecipe` does not ask what the two items are)
  and `CheckRecipe` first.

## Powered devices (optional realism: lab needs electricity)

`ComponentEnergyManager` (3_Game/tools/Component/ComponentEnergyManager.c). Config:

```cpp
class MyMod_Centrifuge : Inventory_Base
{
    class EnergyManager
    {
        hasIcon = 1;
        energyUsagePerSecond = 0.5;
        plugType = 2;                 // 2 = PLUG_COMMON_APPLIANCE: plugs into a socket (generator, cable reel)
        // battery-powered instead: plugType = 1 (PLUG_BATTERY_SLOT) + attachmentAction = 1
        // (PLUG_THIS_INTO_ATTACHMENT: plug into the battery attached to it)
    };
};
```

Constants (3_game/tools/component/_constants.c:25-38): plugType 0 `PLUG_UNDEFINED`,
1 `PLUG_BATTERY_SLOT`, 2 `PLUG_COMMON_APPLIANCE`, 3 `PLUG_CROCODILE_PINS`, 4
`PLUG_CROCODILE_PINS_CHARGER`, 5 `PLUG_PAS_DEVICE`, 6 `PLUG_BARBED_WIRE`, 7
`PLUG_GAS_CAN_SLOT`, 8 `PLUG_VEHICLE_BATTERY_PINS`; attachmentAction 1
`PLUG_THIS_INTO_ATTACHMENT`, 2 `PLUG_ATTACHMENTS_INTO_THIS`.

Script: `item.GetCompEM()` → `.SwitchOn()` / `.SwitchOff()` / `.IsWorking()` /
`.CanWork()` (:768 in 1.30) / `.HasEnergy()`. Gate processing on `device.GetCompEM().IsWorking()`
in `ActionCondition` for "device must be powered" gameplay. Vanilla examples: grep
`GetCompEM()` usages in 4_World entities.

## Custom sounds for devices (running / finish feedback)

config.cpp — shader + set pair (sample path WITHOUT the .ogg extension):

```cpp
class CfgSoundShaders
{
    class MyMod_Hum_SoundShader
    {
        samples[] = { {"MyMod\sounds\hum_01", 1} };          // path, weight
        volume = 0.8;
        range = 50;
    };
};
class CfgSoundSets
{
    class MyMod_Hum_SoundSet
    {
        soundShaders[] = {"MyMod_Hum_SoundShader"};
        sound3DProcessingType = "character3DProcessingType";
        volumeCurve = "characterAttenuationCurve";
        spatial = 1;                                        // 3D positional
        loop = 1;
    };
};
```

- 3D (`spatial = 1`) samples must be MONO .ogg — stereo breaks spatialization
  (community-reported, unverified). Add `"DZ_Sounds_Effects"` to `requiredAddons[]`
  (community-reported).
- On any Object (verified, 3_Game/Entities/Object.c, 1.30 lines):
  `PlaySoundSet(out EffectSound snd, "MyMod_Hum_SoundSet", fadeIn, fadeOut, loop = false)` (:1247),
  `PlaySoundSetLoop(...)` (:1273), `StopSoundSet(snd)` (:1314). `PlaySoundSet`/`Loop` carry a
  built-in `!g_Game.IsDedicatedServer()` guard (:1249) and call `SetAutodestroy(true)` for you
  (:1264) — prefer them. `PlaySoundSetAtMemoryPoint(...)` (:1294) does NEITHER (1.29 and 1.30):
  it returns `SEffectManager.PlaySoundEnviroment(...)` as is, so guard it yourself and call
  `snd.SetAutodestroy(true)` like the SEffectManager calls below.
- From anywhere: `SEffectManager.PlaySound("MyMod_Hum_SoundSet", pos)` (3_Game/EffectManager.c:178),
  `PlaySoundOnObject(set, obj, ...)` (:256) — with these you MUST call
  `snd.SetAutodestroy(true)` yourself, or the effect stays registered in SEffectManager
  until mission end (leak; see comment at :41). Guard with `!GetGame().IsDedicatedServer()`.
- Looped sounds never auto-end: `StopSoundSet` on power-off and in `EEDelete`/destructor.
- Drive state audio client-side from `OnVariablesSynchronized()` off netsync device state.
- **A mod's own sounds play** (measured 2026-11-25, 1.30 diag client): mono 44.1 kHz Ogg
  Vorbis written by ffmpeg's `libvorbis` (quality 4), a shader that inherits
  `baseCharacter_SoundShader` and a set that inherits `baseCharacter_SoundSet`, the sample
  named without its extension under the mod's prefix, `DZ_Sounds_Effects` in
  `requiredAddons` (whether it is needed was not tested). Played as `CreateSound` ->
  `SetParent(obj)` -> `SetLocalPosition(vector.Zero)` -> `SoundPlay()` ->
  `SetAutodestroy(true)` (the steps of `PlaySoundOnObject`, done by hand to read what
  `SoundPlay` answers), it returned true for all ten sets of a stand mod. A set that loads
  cleanly leaves nothing in the client's RPT: the RPT names a set (`AUDIO : Loading
  SoundSet '<x>'`) only beside an `AUDIO (E)` line. ffmpeg's libvorbis with `-fflags
  +bitexact -flags:a +bitexact -map_metadata -1` writes byte-identical files from the same
  WAV, so generated sounds can be checked by digest.
- A `CallLater` on `CALL_CATEGORY_SYSTEM` that steps through a run of sounds by their
  lengths started each within 1-6 ms of the length (measured 2026-11-25).
- **Moving an item on the server between a player's pockets and a container** (measured
  2026-11-25, diag 1.30): `GameInventory.LocationSyncMoveEntity(src, dst)` followed by
  `SendServerMove` took a stand mod's card from a player's inventory into a free slot of a
  deck lying in a container's slot, into that container's cargo, and back into the
  player's pockets; the cards stayed where they had been moved through a restart.

## Making items spawn in the world (Central Economy)

New items exist only if the **mission** economy knows them:

1. In the mission folder, `cfgeconomycore.xml` declares extra CE folders:
   ```xml
   <ce folder="mymod_ce">
       <file name="mymod_types.xml" type="types" />
   </ce>
   ```
2. `mymod_ce/mymod_types.xml` — one `<type>` per spawnable item:
   ```xml
   <types>
       <type name="MyMod_Microscope">
           <nominal>4</nominal>          <!-- target count in world -->
           <min>2</min>
           <lifetime>28800</lifetime>    <!-- seconds until cleanup -->
           <restock>1800</restock>
           <cost>100</cost>
           <flags count_in_map="1" deloot="0"/>
           <category name="tools"/>
           <usage name="Industrial"/>    <!-- spawn location tags -->
       </type>
   </types>
   ```
3. Attachments/cargo presets per spawn: `cfgspawnabletypes.xml`. Trader/quest-given items
   don't need types.xml, but anything looted or persistent-limited does.
4. Admin-spawned/static placements: server addons like VPPAdminTools or init.c
   `GetGame().CreateObjectEx` calls in the mission.

Caveat (wiki): CE file *definitions append*; a modded types entry with the same name
overrides the vanilla entry entirely, and defining attachments/cargo overrides all
originals for that type.

## Chains & framework thinking (design advice)

A processing chain is pure data once each step is expressed as
`{deviceClass, inputClass, outputs[], time, chance, consumesInput, requiresPower}`:
the output classname of step N is the accepted input of step N+1. Implement ONE generic
`ActionProcessInDevice` + ONE generic device base class reading a JSON ruleset, instead of
one action per device. Admin config then wires any items — vanilla, STALKER packs, mutant
parts — into chains without new code. Validate configs at server start and `Error()` loudly
on unknown classnames (`GetGame().ConfigIsExisting("CfgVehicles " + cls)` to verify).

Config path grammar: all `ConfigIsExisting` / `ConfigGetText` / `ConfigGetFloat` /
`ConfigGetTextArray`... paths are SPACE-separated —
`GetGame().ConfigGetText("CfgVehicles " + cls + " displayName", name)` (`string name;` —
never call a variable `out`, it is a keyword: enforce-script.md). A dotted path
silently returns nothing (lookup just misses, no error raised).

## Inventory hooks: which ones are safe to block (verified 2026-08-02)

### NEVER block the RECEIVE hooks — Bohemia's own comment says why

`itembase.c:4171` and `:4180` (1.30; 4193/4202 in 1.29) carry the same disabled code with the note
`//removed 15.06. coz of loading from storage -> after load items in cargo was lost`.
Blocking `CanReceiveItemIntoCargo` / `CanReceiveAttachment` conditionally is therefore a
data-loss risk: the engine calls them **while loading an entity from storage**, and a `false`
there can drop the cargo. If your condition depends on entity state (e.g. "device is busy"),
the state is exactly what storage is restoring at that moment.

Second, subtler failure: a device that blocks its own cargo cannot receive items **from its
own script either**. `GameInventory.CreateInInventory` (inventory.c:876) resolves a slot via
`FindFirstFreeLocationForNewEntity`, and the engine consults the script condition
(`scriptConditionExecute(this, item, "CanReceiveItemIntoCargo")`, entityai.c:1576 in 1.30). A station
that produced output while still flagged "busy" therefore failed to place it into its own
empty cargo and fell through to a ground drop — every single time, with no error.

### Server-side moves land AFTER the frame that asked (measured 2026-09-07/08 on 1.29)

**Use the 1.30 Target forms.** 1.30 marks the old names `[Obsolete]`, and every call or
override of one prints a compile warning (persistence-networking.md, 1.30 sections):

| 1.29 call (obsolete in 1.30) | 1.30 replacement |
|---|---|
| `EntityAI.ServerTakeEntityAsAttachmentEx(item, slot)` — `[Obsolete]` entityai.c:4885; the `Man` override (1.29 man.c:508) is gone | `ServerTakeEntityToTargetAttachmentEx(target, item, slot)` (entityai.c:2031, man.c:677) |
| `EntityAI.ServerTakeEntityToCargo(item)` — `[Obsolete]` entityai.c:4848; the `Man` override (1.29 man.c:430) is gone | `ServerTakeEntityToTargetCargo(target, item)` (entityai.c:1999, man.c:634) |
| `Man.ServerTakeEntityToInventory(flags, item)` (man.c:402; obsolete note commented out at :401) | `ServerTakeEntityToTargetInventory(target, flags, item)` (entityai.c:1983) |
| `GameInventory.TakeEntityAsAttachmentEx(mode, item, slot)` — `[Obsolete]` inventory.c:1374 | `TakeEntityAsTargetAttachmentEx(mode, owner, item, slot)` (inventory.c:1100) |
| `GameInventory.TakeEntityToCargo` / `TakeEntityToCargoEx` — `[Obsolete]` inventory.c:1345/:1357 | `TakeEntityToTargetCargo(mode, owner, item)` (inventory.c:1077) / `TakeEntityToTargetCargoEx(mode, cargo, item, row, col)` with a `CargoBase` (:1084) |

`ServerDropEntity` (man.c:147) is not obsolete. Measured on 1.29: these calls answered a bool
at once, and the move was applied later: reading the item's location in the same frame still
showed the OLD place (the slot still held the battery after `true`; the next command found it
moved). A move whose source or destination is the HANDS goes through the hand state machine
and lands on a later command-handler frame, later still when the machine is busy. On 1.29
`HumanInventory` overrode `TakeEntityAsAttachmentEx`/`TakeEntityToCargoEx` to post a
`HandEventMoveTo`; 1.30 removed those overrides, and the hands path is now
`HumanInventory.TakeToDst` → `RedirectToHandEvent` (humaninventory.c:243-251, :200-241:
`HandEventMoveTo` from hands, `HandEventTake` into hands); `TakeEntityToInventory` still
redirects the same way (:254). On 1.30.164289 (measured 2026-11-11, a
living player's own items) a move into cargo landed 126-131 ms after the call and a move into
the hands 437-439 ms after it; "A living player's inventory, changed by the server" below has
the rest, and the call that IS synchronous. Judge a move by
re-reading the location on a later tick with a bounded wait, never by the call's bool: with a
full inventory the call answers `false` and the item simply stays where it was.

### `CanReleaseAttachment` IS safe to block

The storage warning covers receive paths only; release is not called during load. This is the
right hook for "you may not pull the tool out while the machine is running". Block narrowly —
only the specific attachment the current operation needs, and only while running — otherwise
the item stays locked after a config change.

### `EnumerateInventory` returns ATTACHMENTS too

`GetInventory().EnumerateInventory(InventoryTraversalType.PREORDER, items)` on a device yields
cargo contents **and** items in attachment slots. A recipe whose input/consumable classname
matches a tool will happily eat the machine's own tool. Filter explicitly:

```c
protected static bool IsDeviceAttachment(EntityAI device, EntityAI candidate)
{
    int n = device.GetInventory().AttachmentCount();
    for (int i = 0; i < n; i++)
        if (device.GetInventory().GetAttachmentFromIndex(i) == candidate)
            return true;
    return false;
}
```

## Moving items by script: what the engine answers vs what it does (measured 2026-09-25)

All of this was measured on an UNANNOUNCED container (`ECE_LOCAL |
ECE_NOPERSISTENCY_WORLD`, netid 00) used as the authority of a storage mod, on
the retail server build. Several of them cost a working day each, and every one
of them answers `true` while doing something else.

### `TakeToDst` into a TAKEN cargo cell: true, and nothing happens

`GameInventory.TakeToDst(InventoryMode.LOCAL, src, dst)` onto a cell another
item stands on returns **true** and leaves the item where it was -- or slides it
into the first free cell, which is at the top of the grid. The same call to an
EMPTY cell reports itself correctly, so it is the taken cell the engine refuses,
not the reading that is unreliable. Two items of equal footprint get an implicit
exchange and look fine, which is why this hides until somebody drags a 1x2 onto
a 2x1.

**Do:** empty the target rectangle first (park whoever is there), then move.
Never hand `TakeToDst` a cell you have not confirmed is free.

### `FindFirstFreeLocationForNewEntity` proposes a cell that is not one -- and using it KILLS THE SERVER

On an unannounced container it answers **true** and fills in cell **0,0**
whatever is standing there. `LocationCanAddEntity` on the very same location
then answers **false** -- the engine contradicting itself -- and handing that
location to `TakeToDst` ends the server process: **no crash dump, no Windows
event, the script log stops mid-line.** Reproduced five times with different
items and different sources (ground, cargo of a shirt, another container).

**Do:** walk the grid yourself and ask `LocationCanAddEntity` per candidate
cell, both orientations, and stop at the first yes. Never move into a
destination the engine has not approved.

### `CreateEntityInCargoEx` returns the entity whether or not it honoured the cell

Asked for 6,4 turned, in a box where 6,4 was empty, it made the item at 6,3 --
and the next item then landed on top of it. Read the location back after every
creation and correct it.

On 1.30.164289 (2026-11-11), in a worn container of a living player with a client
connected, the same call honoured the cell and the turn in all three tries, one of them a
chosen cell that was not the first free one, and returned null for a taken cell; the
misplacement above was on an unannounced container on the retail build.

### The two slot tables, and why a container refuses every attachment

The engine keeps two lists with nearly identical names, and its own headers
say which is which:

| Asked of an entity | Means |
|---|---|
| `GetSlotIdCount()` / `GetSlotId(i)` / `HasInventorySlot(id)` | slots **this item can hang in** |
| `GetAttachmentSlotsCount()` / `GetAttachmentSlotId(i)` / `HasAttachmentSlot(id)` | slots **this container offers** |

Asking a container `HasInventorySlot` answers **no** for every slot it
declares, and `GetSlotIdCount()` answers 1 (where the container itself could
hang). A box whose config declared four weapon slots refused every weapon until
the questions were swapped.

### Slot ids are NEGATIVE hashes -- `slot < 0` is not "no slot"

`MyMod_Weapon_4` resolves to a negative hash (`-692829675` for the slot name that
was measured; another name gives another value). Testing `slot < 0` for "the caller did
not name a slot" is true for every real slot. Use `InventorySlots.INVALID` and
pass it explicitly; never use `-1` as a sentinel.

### `TakeToDst` ignores the slot in an attachment destination

Given an attachment location naming slot 4, it hangs the item on the FIRST free
slot the item fits. On 1.29 `TakeEntityAsAttachmentEx(mode, item, slot)` on the
PARENT's inventory was the call that is told which slot; on 1.30 that name is `[Obsolete]`
(inventory.c:1374) and is a pure delegation to `TakeEntityAsTargetAttachmentEx(mode, owner,
item, slot)` (inventory.c:1100) — call that one. Verify afterwards
against the CONTAINER's table (`FindAttachment(id) == item`), not against the
item's own `GetCurrentInventoryLocation`.

### A LOCAL move does not ask the script gates -- ask them yourself (measured 2026-09-27)
- A server-side move with a named cell (`TakeToDst(InventoryMode.LOCAL, src, dst)` after
  the mod's own footprint checks) put a `Rag` into a bag whose `CanReceiveItemIntoCargo`
  returns true for `BandageDressing` alone. Nothing on that path runs the script gates:
  `CanReceiveItemIntoCargo` / `CanPutInCargo` (and `CanReceiveAttachment` /
  `CanPutAsAttachment`) are asked by the vanilla SCREEN, through the native
  `GameInventory.CanAddEntityInCargo[Ex]` (measured: false for the rag, true for the
  bandage, on a client-local mirror container), and the client's
  `PredictiveTakeEntityToTargetInventory` returns false when that gate says no -- the
  server never even sees such a request from the vanilla UI.
- So a mod that moves items by its own protocol must ask the four gates itself before
  any LOCAL move, item first then holder, exactly as vanilla composes them; a refusal is
  cheap and the alternative is a container holding what its own script forbids.
  Leave RESTORE / load paths ungated, as vanilla leaves
  `CanLoadItemIntoCargo` open: what a load gate refuses is lost, not parked.
- Vanilla receivers that gate by ITEM in script, for reference: `Pot`/`Cauldron`/
  `FryingPan` (`IsCargoException4x3` + any item with a slot the vessel fits),
  `PlateCarrierPouches` (no filled cargo unless `IsContainer()`), `Container_Base` and
  `Clothing` (nesting rules); by STATE only: barrels, gift box, scientific briefcase,
  tents, deployable containers, fireplace. 55 vanilla `CanPutInCargo` overrides on the
  item side (barrel with contents, tents, explosives, garden plots ...).

### The panel draws a magazine's number from `GetAmmoCount()` and nothing else

`QuantityConversions.GetItemQuantityText` and `GetItemQuantity` both branch on
`IsMagazine()` and return `GetAmmoCount()`. An ammo pile carries **quantity 1**
and its rounds in the ammo count (measured live: `qty 1  ammo 20/20`). So:

* a stack emptied by combining is **not** caught by `GetQuantity() <= 0` -- it
  leaves a pile of zero rounds behind;
* a client-side copy that never receives the ammo count draws whatever a FRESH
  pile of that class holds;
* `LocalSetAmmoCount(n)` is the client-side setter; `ServerSetAmmoCount` does
  nothing on a client.

`Magazine.CanBeSplit()` is `canBeSplit` from the class config **and**
`GetAmmoCount() > 1`, which is why weapon magazines never divide and ammo piles
do. `Magazine` overrides `SplitItemToInventoryLocation` to move half the
cartridges ONE AT A TIME with their own damage and type; the stack-max split
works on quantity and therefore does nothing to a pile.

### A client-local copy takes no item variables: every setter asks `IsServerCheck` (measured 2026-11-19, 1.30.164289)

A fresh client-local entity (`ECE_LOCAL`, or made into a client-local container)
starts from its config. The game's own way to copy state onto another item --
`EntityAI.GetVariablesFloat()` on the server (the variable mask, then temperature,
frozen and freeze progress, quantity, wet, liquid type, colour, cleanness; mods extend
it through `SerializeNumericalVars` / `DeSerializeNumericalVars`), sent as floats,
`TransferVariablesFloat(floats)` on the client -- **does nothing there**:
`SetTemperatureDirect`, `SetWet`, `SetLiquidType`, `SetCleanness` and `SetQuantity` all
open with `IsServerCheck(allow_client)` (entityai.c:2753), which on a multiplayer client
logs `Attempting to change variable client side...` and returns. `ItemBase.OnStoreLoad`
restores the same variables through the same setters, so an `OnStoreSave` blob replayed
on a client loses them too. (`SetFrozen` has no such guard.)

What works, measured on a stand mod's client-local container (tooltip and cell colour
showed the temperature band, `GASOLINE` / `VODKA`, `DRENCHED`, `DISINFECTED` and a
250 ml quantity exactly as the server held them; no Error in the client log):

* `override bool IsServerCheck(bool allow_client)` in `modded class ItemBase` that
  answers true for the one entity being dressed and its hierarchy children while a
  static is set, `super` otherwise. Not on `EntityAI`: it cannot be modded
  (enforce-script.md).
* `DeSerializeNumericalVars` eats its array (`RemoveOrdered` in the `EntityAI` part):
  hand it a copy. `GetVariablesFloat()` returns the shared
  `CachedObjectsArrays.ARRAY_FLOAT`: copy it before the next item's call.
* To keep the quantity away from `SetQuantity` (its destroy-on-min, its
  `OnQuantityChanged`) without touching the SOURCE item: `SetStoreLoad(true)` on the target
  around `TransferVariablesFloat`. `ItemBase.DeSerializeNumericalVars` then parks the
  quantity in the store-load slot (`SetStoreLoadedQuantity`) instead of setting it; empty
  the slot right after (`SetStoreLoadedQuantity(float.LOWEST)`), or the next `SetQuantity`
  takes itself for a load and skips `OnQuantityChanged`, then set the quantity your own
  way. A quarter-full canteen read `REMAINING: 25%` this way, after two record round
  trips. Vanilla's own `exclude_quantity` (`TransferEntityVariables`) instead strips the
  bit from the SOURCE's `m_VariablesMask` and puts it back -- a write to the source item
  that a server copying out of a container it saves should not make.

**The food stage is outside that channel.** It is netsynced
(`m_FoodStage.m_FoodStageType`) and the visuals follow it on the server
(`OnFoodStageChange` -> `UpdateVisualsEx`; the engine replicates the textures), so a
client-local copy gets neither and draws RAW. `Edible_Base.ChangeFoodStage(stage)` on
the client changes the texture there (no server guard; `FoodStage.OnFoodStageChange`
skips only the first change, from NONE): raw, baked and burned fillets drawn side by side.

**No temperature in the tooltip is not 0 °C.** `InspectMenuNew.UpdateItemInfoTemperature`
prints nothing in the NEUTRAL band (`STATE_NEUTRAL_TEMP` 15 to `STATE_HOT_LVL_ONE` 35),
and that band's cell tint (`Colors.TEMPERATURE_NEUTAL`, 0x999999) barely shows over the
slot (pixels 93,87,82 against an empty cell's 88,84,81). Only exactly 0 leaves a cell
untinted: `ColorManager.GetItemColor` tests `if (temperature)`.

### Right-click split never touches the split methods

`Icon.MouseClick` calls `ItemBase.OnRightClick`, which on a client does not
split: it works out a destination and sends the request to the server as a
`ScriptInputUserData` naming the item **by entity**. An item with no network id
cannot ride that message, so the click does nothing and says nothing.

### A script move into a container created in the same frame

Still true (see the ghost note in persistence-networking.md), and it has a
second face: an item CREATED and MOVED in the same frame can end the server the
same way a bad destination does.

### `ECE_LOCAL` does not stop an object being SAVED

The two are separate flags and they answer separate questions: `ECE_LOCAL`
means "never tell the network about this", `ECE_NOPERSISTENCY_WORLD` means
"never write this into the world file". A temporary object created with only
`ECE_LOCAL` is invisible to clients *while it lives* and still goes into the
save — so a world save that lands in the frame it exists (autosave, an orderly
shutdown, a crash) resurrects it on the next boot as an ordinary, ANNOUNCED
item, at the position it was created.

Measured 2026-09-25 (a storage stand mod): a restore built containers-with-cargo
on the ground two metres from the box for one frame before moving them inside,
with `ECE_LOCAL | ECE_PLACE_ON_SURFACE | ECE_NOLIFETIME`. Copies accumulated
beside the box across restarts, one per save that caught the frame, each also
still listed in the mod's own record — a duplicate the mod could not see,
because on its side the item was inside the container. Any scratch object a
script makes needs BOTH flags.

### Deleting a container fires `EECargoOut` for every item in it

`ObjectDelete` on a container walks its cargo and calls `EECargoOut` (and
`EEItemDetached` for attachments) once per child, with nothing to distinguish
that from a player emptying it. A mod that audits those hooks writes one
"taken" row per item every time it tears a container down: a 121-item container
released at the end of a session produced 121 phantom take events in the admin
history (measured 2026-09-25, storage stand mod). Set a "this is a teardown"
flag on the container before deleting it and check it in the audit hook — the
same shape as the `m_Restoring` flag most mods already have for the fill side.

## A living player's inventory, changed by the server (measured 2026-11-11, 1.30.164289)

Measured on a diag server with one client connected, by a stand mod that runs one
operation per bridge command on the character of that client. Every result was read on
the server inside the script call that caused it and on the frames after it, and the
client's inventory was written out and compared with the server's line by line (network
ids, places, sizes, amounts). The server idled at about 2000 frames a second, so "one
frame" below is half a millisecond. Each paragraph says how often a thing was tried.

### Creating at a planned place works, and a place that is not free gives null

`GameInventory.LocationCreateEntity(loc, type, ECE_IN_INVENTORY, RF_DEFAULT)` with
`loc.SetCargo(holder, null, 0, row, col, flip)` put the item at exactly that cell and
turn, in the same call, in worn clothing, a backpack and the pouches of a vest (12
creations, among them a turned item and a chosen cell that was not the first free one).
`CreateEntityInCargoEx(type, 0, row, col, flip)` did the same (3 tries). On the top-left
cell of another item, with a 1x3 item at the bottom-right cell, and with a rectangle
whose first cell was free and whose third was taken, both calls returned **null and
created nothing**: nothing was dropped on the ground and nothing landed elsewhere (3
cases, both calls). With `loc.SetAttachment(player, null, slot)` an item was created worn
on a free character slot, a vanilla one and one a mod had added; on a taken slot the call
returned null. `CreateAttachmentEx(type, slot)` made a part on a part three levels below
the character (a battery in goggles on a worn helmet), and `CreateAttachment` made
attachments on an item that itself lay in a backpack's cargo.
`HumanInventory.CreateInHands(type)` and `LocationCreateEntity` with
`loc.SetHands(player, null)` put an item into free hands in the same call (a 10x15 barrel
too) and returned null with busy hands. The config `itemSize` of a class was the size of
its entity for all eleven classes tried, under `CfgVehicles`, `CfgWeapons` and
`CfgMagazines`. The client held every created item at the server's place a few seconds
later, with no extra message.

**Do:** treat null as "the plan was wrong" and stop; there is no stray item to look for.

### A creation asks the holder's script gate, and the engine has no depth rule of its own

`LocationCreateEntity` of a class the holder's `CanReceiveItemIntoCargo` refuses returned
null. A holder declared as an `Inventory_Base` with a cargo, whose gate names the classes
it takes and never asks its parent class (`MyMod_Wallet` taking `MyMod_Note`), took its
notes while lying in the cargo of a jacket and of a backpack, where
`AreChildrenAccessible()` is false: by `LocationCreateEntity`, `CreateEntityInCargoEx`
and `CreateEntityInCargo` alike. `CreateAttachmentEx` filled the slot of a holder lying
in a cargo too. A vanilla protector case lying in the same backpack refused a sheet of
paper: that refusal is the case's own script gate ("Nesting containers" below), not the
engine.

### `ObjectDelete` frees the place within the call; `Delete()` and `DeleteSafe()` do not

| call | the item in the same call | its cell asked in the same call | a creation there in the same call | the entity is gone |
|---|---|---|---|---|
| `GetGame().ObjectDelete(e)` | reference valid, `IsPendingDeletion()` and `ToDelete()` true, **no inventory location any more**, the holder's cargo counts one fewer | free (`LocationCanAddEntity` and the occupancy test) | works, and the new item stays | next frame (1-3 ms) |
| `e.Delete()` | still at its cell; `IsSetForDeletion()` true, the other two false | taken | null | next frame |
| `e.DeleteSafe()` | still at its cell; all three false | taken | null, and null one frame later too | 23-128 ms later (7 tries): a round trip through the client |

Three tries per row on a cargo cell. The first row also held for a worn item replaced on
its slot, for the held item replaced in the hands, and for a weapon with five
attachments: the attachments went with the parent at the same frame, and another item was
created in the weapon's cells right after the call. The client ended with exactly the
server's items every time.

**Do:** delete with `ObjectDelete` when the same call needs the room; never count on
`DeleteSafe()` having happened by any particular frame.

**A list of a container's items is a promise about one frame** (measured 2026-11-19,
1.30.164289). Walk the cargo (`GetItemCount` / `GetItem`) in the frame an item was
`Delete()`d -- by script or by vanilla code replacing it -- and the item is still listed;
walk that same list over the next frames, as a paced writer does, and it is null. A
serialiser that writes "N roots" up front and then one per root over several frames comes
out short: a stand mod's paced writer said 1000 and carried 990, and its reader refused
the file. Drop `IsSetForDeletion()` items when the list is made, and check each entry again
(null, `IsSetForDeletion()`) at the moment it is written; when one has gone, start the
write over from what the container holds then, rather than send a count that lies.

### `SetQuantity`'s bool means "destroyed"; zero frees the cell a frame late; an ammo pile at zero stays

`ItemBase.SetQuantity(n)` and `AddQuantity(d)` return true only when the call destroyed
the item: false for every change that worked (7 tries). A value above the maximum is
clamped without a word (500 asked of a stack of 99 gave 99; `ServerSetAmmoCount(45)` on
a pile of 20 gave 20). `SetQuantity(0)` on a class with `varQuantityDestroyOnMin` goes
through `Delete()`: the entity still reads quantity 0 at its cell for the rest of the
call and is gone a frame later. An ammunition pile set to 0 rounds with
`ServerSetAmmoCount(0)` **stays**, as an empty pile, on both sides. The client followed
every number.

**Do:** a stack that is spent whole and whose cell is needed now: `ObjectDelete` it
instead of setting it to zero; delete an emptied pile yourself.

### A magazine attached behind the weapon's back leaves its state machine without one

After `Weapon_Base.SpawnAttachedMagazine(type, WeaponWithAmmoFlags.NONE)` a rifle stood
in stable state 4 (`GetCurrentStableStateID()`). After a bare `CreateAttachment(magType)`
on a rifle of the same class, `GetMagazine()` returned the magazine and the state machine
stayed in stable state 1, where it had stood with no magazine at all:
`Weapon_Base.EEItemAttached` does nothing about a magazine. The other direction repairs
itself: when a magazine left a weapon by a server move, `EEItemDetached` ran
`ValidateAndRepair()` and the weapon read its no-magazine state at once (3 weapons).

**Do:** give a weapon its magazine through `SpawnAttachedMagazine`, or call
`RandomizeFSMState()` and `Synchronize()` yourself after attaching.

### A living player's `ServerTakeToDst` is a juncture: late, gate-bound, and it can desynchronise

`DayZPlayerInventory.TakeToDst(InventoryMode.SERVER, ...)` moves nothing by itself: for a
living character it serialises the move and sends a sync juncture
(dayzplayerinventory.c:3728 in 1.30). So `player.ServerTakeToDst(src, dst)` and
`ServerTakeEntityToTargetCargoEx(cargo, item, row, col)` answered true, left the item
where it was for the rest of the call, and landed it at the asked cell 126-131 ms later
(3 moves of attachments into cargo); `ServerTakeEntityToHands(item)` landed after
437-439 ms (2 moves). Three consequences, each measured:

* the item it sat on, deleted in the same call or one frame later, took the "moved" part
  with it: the part was destroyed (2 tries);
* a magazine whose weapon's `CanReleaseAttachment` said no (the weapon was not in the
  hands) never moved on the SERVER, and the CLIENT moved it: from then on the two sides
  held different inventories (2 weapons, one slung and one in a holster);
* for the attachments of an item lying in a backpack (the release gate says no there
  too) the call answered true and neither side moved anything.

**Do:** never judge these calls by their bool, and do not use them for anything that
must be true before the call returns.

### The synchronous server move: `LocationSyncMoveEntity`, then `SendServerMove`

What the base `GameInventory.TakeToDst(InventoryMode.SERVER, ...)` does when the holder
is not a living character (inventory.c:1057) also worked on a living player's items:

```c
if (GameInventory.LocationCanAddEntity(dst))    // occupancy and the destination's gates
{
    if (GameInventory.LocationSyncMoveEntity(src, dst))
        InventoryInputUserData.SendServerMove(null, InventoryCommandType.SYNC_MOVE, src, dst);
}
```

The item stood at the asked cell **in the same call** and the client followed (7 moves:
attachments of a slung rifle, the magazine of that rifle and of a holstered pistol three
levels below the character, the attachments of a pistol lying in a backpack, an item
from cargo into the hands). It does not ask the release gates: a magazine left a weapon
that was not in the hands, and the weapon settled into its no-magazine state by itself.
A part moved this way **survived** the deletion of its former parent in the same call,
on both sides. Into the hands, the hand state machine followed
(`GetDayZPlayerInventory().GetCurrentStateID()` went from 1 to 2, and back to 1 when the
item was deleted). `LocationSyncMoveEntity` **without** `SendServerMove` moved the item
on the server and told nobody: the client kept the part on its old parent and lost it
altogether when that parent was deleted.

**Do:** ask `LocationCanAddEntity(dst)` first and never move where it said no
("`FindFirstFreeLocationForNewEntity` proposes a cell that is not one" above). It said no
for a taken cell and for a holder whose script gate refuses the class.

**Two items changing places** (measured 2026-11-26, diag 1.30 server, a stand mod's dice:
one in a slot of a can laid out in the world, one carried by a player). With a free cargo
cell on the player two synchronous moves do it: the outgoing item into the cell, the
incoming one into the slot. With none, nothing tried did:

- `GameInventory.ServerLocationSwap(src1, src2, dst1, dst2, ctx)` with the context
  `InventoryInputUserData.SerializeSwap` fills (what `SendServerSwap` does; no vanilla script
  calls it) answered false and moved nothing.
- `GameInventory.LocationSwap(src1, src2, dst1, dst2)` answered true and both items stood
  swapped on the server; no client was told (as `LocationSyncMoveEntity` alone, above).
- Over the ground (the outgoing item to `SetGroundPosByOwner`, the incoming one into the
  slot, the outgoing one into the place the incoming one left): the last step failed when
  that place was an attachment slot of a container the player carries in cargo --
  `LocationCanAddEntity` said no for the item on the ground, in the same call and in four
  more tries over a second -- and the item stayed at his feet.
- That is where such an item comes from: `CreateInInventory` on a player whose cargo is
  full put a new die into a free slot of a can he carried, and
  `FindFreeLocationFor(item, FindInventoryLocationType.ANY_CARGO, loc)` does not look
  there.

**The slot's holder lying in cargo** (measured 2026-11-27, the same dice, the can now in a
backpack the player carries). The outgoing die left its slot by the synchronous move (the
release gate is not asked, above), and then `LocationCanAddEntity` said no for that slot --
for the incoming die and for the outgoing one alike, in the same call:
`ItemBase.CanReceiveAttachment` (itembase.c:4178 on 1.30) refuses whenever
`!GetInventory().AreChildrenAccessible()`, false for anything that lies in a cargo. So the
two-move exchange took a die out and could put nothing back: the can was left one short,
and the caller reported "no room". A holder the server itself is filling answers for
itself: a flag the server raises for the length of the call, read first in the holder's own
`CanReceiveAttachment` override (true for the classes it takes, without asking `super`),
let both moves through, and the client followed -- two exchanges into a can in a backpack,
one into a can laid out in the world. Whatever the reason a second move fails, put the
first one back and say so in the log when even that fails: a refusal must leave things as
they were.

### A location names its item: the item that moves needs a location of its own (measured 2026-11-26, diag 1.30)

An `InventoryLocation` holds the item as well as the place (`GetItem()`; the `e` of
`SetAttachment(parent, e, slot)`). A stand mod swapped two dice on the server: it read the
leaving die's place with `GetCurrentInventoryLocation(was)` (an attachment slot of a
container placed in the world), moved that die into the player's cargo with the synchronous
move above, then moved the arriving die from the player's cargo into the slot, handing `was`
itself as the destination. Afterwards the server listed the leaving die in the slot AND in
the player's cargo, and the arriving die nowhere. With a fresh
destination for the arriving die, `into.SetAttachment(was.GetParent(), comingIn,
was.GetSlot())`, the same swap left the arriving die in the slot (read back with the
container's `FindAttachment(slot)`) and the leaving one in the player's cargo, and the game
went on throwing the arriving die (once, for an attachment slot; a cargo cell was not tried).

**Do:** never hand the location one item came from as the destination of another: copy its
parent and slot (or cell) into a new location that names the item that moves.

### Read a holder's attachments by slot, not by index (measured 2026-11-26)

`GetInventory().GetAttachmentFromIndex(i)` is not a stable order. A stand mod's can held five
dice in slots `MyMod_Die1`..`MyMod_Die5` and took "the first die" as index 0; after one
restart index 0 was another die, while each die still stood in its own slot. Code that means
a particular slot reads it by name: `FindAttachment(InventorySlots.GetSlotIdFromString(name))`,
with the names from the class's `attachments[]`
(`GetGame().ConfigGetTextArray("CfgVehicles " + type + " attachments", names)`).

### Asking "may this go there" for a class that does not exist yet

Every engine question needs an entity. One made with
`CreateObjectEx(type, pos, ECE_LOCAL)` served: it has no network id, the client never saw
it (23 of them, a barrel and rifles among them, left the two inventories equal and
nothing in the world), and making or deleting it took under a millisecond. The flags of
`TestAddEntityInCargoEx(e, idx, row, col, flip, do_resevation_check, do_item_check,
do_lock_check, do_occupancy_test, do_script_check, do_script_load_check)` mean what
their names say:

* `(..., false, true, false, false, true, false)`, the item check and the script check
  without occupancy: yes on a taken cell and on a rectangle hanging over the edge, and
  exactly the holder's `CanReceiveItemIntoCargo` otherwise (14 cases). 0.9 microseconds
  a call (200 000 in a row). `GameInventory.LocationTestAddEntity(loc, ...)` with the
  same six flags answered the same.
* `(..., false, false, false, true, false, false)`, occupancy alone: it agreed with a
  map built from each item's own `GetCurrentInventoryLocation` on every cell of every
  cargo a dressed character carried (26 walks of 149-173 cells, never a difference).
* `LocationCanAddEntity(loc)` and `CanAddEntityInCargoEx` are both together.

For a slot, `CanAddAttachmentEx(e, slot)` was no on a taken slot and on a slot the item
does not belong to (a backpack on the hips: both script gates said yes there, the
engine's item check refused), and yes on a free one; the gates-only
`LocationTestAddEntity` was yes on a taken slot and no on the wrong slot. For the hands,
`HumanInventory.CanAddEntityInHands(e)` was yes with free hands (for a barrel too) and
no with busy ones.

### Many creations in one call, on a map the caller keeps itself (measured 2026-11-11)

The same stand, one step further: a commit that deletes with `ObjectDelete`, changes stack
amounts and then creates several items with `LocationCreateEntity` at cells taken from the
caller's own occupancy map, all in one script call. Fourteen such commits and three direct
tries ended with the client's inventory equal to the server's (up to three deletions and five
creations in one call); no creation returned null. Places freed inside the call were used in
it: a 2x2 item over the cells of two 1x2 items deleted a line earlier, four 1x1 items over the
cells of a deleted 2x2, an item worn on a free character slot, an item in free hands. The map
has to leave out what the call deletes and mark what it creates: no engine query can answer
for several items that do not exist yet.

A place the same call frees can also be a character slot or the hands (later the same day). A
backpack, a helmet and a rifle were each deleted from their worn slot with `ObjectDelete` and
a new item was created on that slot a line later; the same with the item in the hands while
every cargo was full. Four places, twice each, and the client's inventory equalled the
server's every time. Asked while the old item still stood there, the gates-only tests said
yes (`GameInventory.LocationTestAddEntity(loc, false, true, false, false, true, false)` for
the slot, `HumanInventory.TestAddEntityInHands(e, false, true, false, false, true)` for the
hands), where `CanAddAttachmentEx` and `CanAddEntityInHands` say no. The hand state machine
(`GetDayZPlayerInventory().GetCurrentStateID()`, read on the server and on the client) stayed
at 2 through the replacement and went on working: 1 after the held item was deleted in a
later call, 2 after the next creation in the hands.

A magazine created with `LocationCreateEntity` holds all its rounds (`ammo 30/30` for a
30-round magazine). Code that hands out an empty one calls `ServerSetAmmoCount(0)` on it in
the same call; it was empty on both sides. A rifle created the same way has nothing in it: no
attachment, no round in the chamber.

### A swap of parts asks only the part that arrives (measured 2026-11-12, 1.30 diag)

`GameInventory.LocationTestAddEntity(loc, false, true, false, false, true, false)` for a
part in a weapon's slot runs the rules of arrival -- the host's `CanReceiveAttachment`, the
part's `CanPutAsAttachment` -- and nothing about the part it replaces or the parts that
stay. Vanilla keeps the rest on the way off: `AK_RailHndgrd` and `M4_RISHndgrd` refuse
`CanDetachAttachment` while the weapon holds anything in `weaponFlashlight`
(ak_railhndgrd.c, m4_rishndgrd.c); `AtlasBipod.CanDetachAttachment` is always false;
`BurlapSackCover` never comes off its wearer and `MouthRag` only through its own action;
`UniversalLight.CanPutAsAttachment` wants a handguard with `hasRailFunctionality` in the
slots it checks. Measured on a stand: on an AKM carrying a rail handguard and a light, the
test said yes to a wooden handguard in the handguard slot (a stand mod's own move then left
the light on the wooden handguard -- a rifle the game never makes), and no to a light on an
AKM with a wooden handguard.

Code that takes parts off by its own moves (a trader, a crafting station) asks the pair of
removal itself -- `part.CanDetachAttachment(host)` and `host.CanReleaseAttachment(part)`, the
pair `ActionDetach` and `ActionTakeItem` ask -- and asks it in an order, because one part
off first can free another: the light off, then the rail. A local twin of the host
(`CreateObjectEx(type, pos, ECE_LOCAL)` with copies of the parts still on it) answered as the
real rifle would, rebuilt for each step. Two rules belong to the situation, not to what is
attached: `Weapon_Base.CanReleaseAttachment` lets a magazine out only of a weapon in its
player's hands (a twin never is), and `ItemBase.CanReleaseAttachment` asks
`AreChildrenAccessible`, which is false for anything that lies, at any depth, in a cargo.

### The cell an item left for the hands is not taken for the server

`ItemBase.EEItemLocationChanged` reserves the old location when an item is taken into
the hands. With the item in the hands the occupancy test showed that cell free, and
`LocationCreateEntity` created another item there; the client only draws the held item's
shadow in the cell.

### What "the player is doing nothing with their things" read

Standing idle, with empty hands and with a held item alike:
`GetDayZPlayerInventory().IsProcessing()` false, `PlayerBase.CanDeleteItems()` true,
`GetActionManager().GetRunningAction()` null, `g_Game.HasInventoryJunctureItem(held)`
false, the hand state machine idle (state 1 with empty hands, 2 holding). None of the
busy states was measured.

### A built-in part is an attachment in a slot the game does not show (measured 2026-11-11)

Some weapons carry parts the player never sees as parts. A revolver (`Magnum`) lists
`Magnum_Ejector` and `Magnum_Cylinder` among its attachments
(`GetInventory().GetAttachmentFromIndex`): `DummyItem`s the weapon creates for itself
(magnum.c:189-194), with no script gate of their own. What marks them is the slot:
`EntityAI.CanDisplayAttachmentSlot(slotId)`, the test the inventory screen draws slots by
(entityai.c:1788; by default `InventorySlots.GetShowForSlotId`), said no for both, and yes
for the five parts of a fitted AKM and for a plate carrier's pouches and holster.

**Do:** when a script walks a thing's attachments to take them off, store them or price
them, skip an attachment whose slot the host does not display. The synchronous move above
asks no release gate: it would hand the player a revolver's cylinder as an item.

### Off the thing and onto the ground, or wherever the engine likes (measured 2026-11-11)

Two more destinations took the same synchronous move. Each was tried on the three parts of
a slung rifle, with the rifle deleted right after in the same call, and the client's
inventory was the server's afterwards:

- the engine's own choice: `player.GetInventory().FindFreeLocationFor(part,
  FindInventoryLocationType.CARGO, loc)` named a cargo cell, `LocationCanAddEntity(loc)`
  agreed, and the part stood there;
- the ground: `GameInventory.SetGroundPosByOwner(player, part, loc)` fills a ground
  location at the player's feet (what `GameInventory.DropEntity` uses, inventory.c:1214);
  `LocationSyncMoveEntity(src, loc)` and `SendServerMove` put the part there, and the
  client's own inventory screen listed it nearby. `LocationCanAddEntity` was not asked for
  the ground location: the base `TakeToDst(SERVER)` does not ask it either.

The same move took a part off a weapon held in the hands, and the weapon was deleted out
of the hands in the same call: the hand state machine read 1 again on both sides.

### Asking about an item that exists: the item itself in the location (measured 2026-11-11)

`LocationCanAddEntity(dst)` with the real item in `dst` (`dst.SetCargo(holder, item, 0,
row, col, flip)`) answers for that item as it is, with what is in it and on it, while it
still hangs elsewhere. Asked for parts still attached to a worn vest: pouches with one
item in their cargo, and a holster with a pistol on it, were each accepted at a free cell
of worn trousers, and the move that followed landed there. A plan that places several
such items keeps its own map of the cells it has given out: the engine answers about the
inventory as it is.

### Rounds carry their own damage (measured 2026-11-11)

- A magazine's rounds: `Magazine.GetCartridgeAtIndex(i, out dmg, out type)` for `i` below
  `GetAmmoCount()`; `SetCartridgeDamageAtIndex(i, dmg)` sets one (30 of 30 answered true).
  `dmg` is 0 for a new round. `type` is the cartridge (`Bullet_...`); the pile it lies in
  when loose is `CfgAmmo <type> spawnPileType`, and a full pile holds
  `CfgMagazines <pile> count` rounds.
- A weapon's rounds, per muzzle: the chamber (`IsChamberEmpty(m)`, `IsChamberFiredOut(m)`,
  `GetCartridgeInfo(m, out dmg, out type)`) and the internal magazine
  (`GetInternalMagazineCartridgeCount(m)`, `GetInternalMagazineCartridgeInfo(m, i, out dmg,
  out type)`). A revolver read six muzzles with a chamber each and nothing internal; a
  bolt-action rifle after `FillInnerMagazine` and `FillChamber` read one muzzle, the
  chamber loaded and four rounds internal; an AKM one chamber and nothing internal (its
  rounds are its magazine's).
- Wearing a magazine wears its rounds: `Magazine.EEHealthLevelChanged` rewrites every
  round's damage to `1 - GetHealthLevelValue(newLevel) + 0.001` (magazine.c:408). A
  magazine set to health 0.6 held thirty rounds of the worn level right after. So a
  round's damage is set AFTER the health, as `Ammunition_Base.SetFromProjectile` says of
  itself.
- A pile that carries worn rounds: create it, `ServerSetAmmoCount(n)`,
  `SetHealth01("", "", h)`, then `SetCartridgeDamageAtIndex(i, 1 - h)` for every round. It
  read the health level of `h` on both sides.

### The order `EnumerateInventory(PREORDER)` gives (measured 2026-11-11)

Depth first: a worn thing, what hangs on it and what lies in it, before the next worn
thing. A magazine lying in a backpack came before the magazine of a rifle worn after the
backpack. A script that means "the nth item of a class" has to say which.

## Verify every `model=` path before shipping — a missing model CRASHES the client

An item whose `model` points at a non-existent p3d spawns fine and looks fine in config, but
taking it **into hands** crashes the client with `ACCESS_VIOLATION`. The script log shows
only unrelated vanilla noise, so this reads as "random crash".

One-line check against the game's PBO file tables (they are plaintext in the header):

```bash
cd "<DayZ>/Addons" && grep -ail "toolbox" *.pbo
```

Always sanity-check the method with a path you know works (e.g. `Protector_Case` → found)
before trusting a negative result. In 1.29 (124708) `\dz\gear\tools\Toolbox.p3d` does NOT
exist, while `RemoteDetonator_Receiver`, `Syringe_Full`, `Chemlight`, `Protector_Case` do. In
1.30 no `PersonalRadio.p3d` exists anywhere; PersonalRadio's model is
`\dz\gear\radio\WalkieTalkie.p3d` (checked 2026-11-01 against the Addons pbo headers).

## Making an item a radio: `simulation=`, not the script class

An entity's NATIVE type comes from the config field `simulation`, and from
nothing else. Not from the config parent, and not from the script class.

```cpp
class My_RadioBoard : Some_Base
{
    scope = 2;
    simulation = "itemTransmitter";   // <- the line that matters
};
```

```c
class My_RadioBoard extends TransmitterBase { }   // without the line above: ignored
```

Measured on 1.29: with `simulation` missing, the entity comes out a plain
`ItemBase` however faithfully its script class extends `TransmitterBase` —
silently. `ItemTransmitter.Cast(entity)` returns null, `ClassName()` reports
`ItemBase`, nothing is logged, and the item works as an ordinary object. Since
voice over radio is routed by the engine looking for a transmitter the player
carries, a board the engine does not consider a transmitter carries no voice at
all.

Reparenting the config to vanilla's `Transmitter_Base` does NOT help: that class
is an empty `Inventory_Base` with `scope=0` and carries no type information. The
vanilla `PersonalRadio` config declares `simulation="itemTransmitter"` itself.

Two consequences worth knowing:

* **A persisted item is re-created from the CURRENT config on load.** Fixing the
  config fixed the boards that were already lying in the world; no wipe needed.
* **A transmitter that gets switched on starts broadcasting on its own.**
  `SwitchOn(true)` is enough to put it on the air, so a push-to-talk device has
  to call `EnableBroadcast(false)` explicitly every time it syncs its power
  state — otherwise it transmits everything its owner says.

## Everything in the inventory really is an ItemBase (read 2026-09-22)

`4_world/entities/game/super/inventoryitem.c:4`:

```c
typedef ItemBase InventoryItemSuper;
```

So the classes that look like separate branches are not: `ItemTransmitter extends
InventoryItemSuper` and `Weapon extends InventoryItemSuper` both resolve to `ItemBase`
(`4_world/entities/core/inherited/inventoryitem.c:14`,
`4_world/entities/core/inherited/weapon.c:4`), and `Weapon_Base extends Weapon`
(`4_world/entities/firearms/weapon_base.c:38`). `ItemBase extends InventoryItem`
(`4_world/entities/itembase.c:23` in 1.30), `InventoryItem extends EntityAI`
(`3_game/entities/inventoryitem.c:1`).

Consequence worth remembering before writing `modded class ItemBase`: the override lands
on clothing, food, magazines, radios AND every firearm. A per-frame body there runs for
every item in the world.

## The inventory screen's gestures on PC (read from source 2026-09-26, the hooks measured)

- **There is no keyboard "quick transfer".** `UAUIFastTransferItem` (take to inventory)
  and `UAUIFastTransferToVicinity` (drop) exist as inputs and `inventory.c:906-1000` reads
  them, but `dta/bin.pbo`'s inputs bind them on the console presets only (`ps4X` click /
  hold, `x1X`); the keyboard preset lists them in the inventory context without a key. So
  on PC the calls behind them (`CargoContainer.TransferItem` ->
  `player.PredictiveTakeEntityToInventory(CARGO, item)`) are reached by nothing.
- **The one PC modifier click is Ctrl+LMB = drop to the ground**, and it is not an input
  at all: `g_Game.IsLeftCtrlDown()` inside the LEFT case of five click handlers --
  `Icon.MouseClick` (cargo icons and the hands preview), `PlayerContainer.MouseClick`
  (worn slots), `ContainerWithCargoAndAttachments.MouseClick2` (a container's own slots),
  `AttachmentCategoriesRow.MouseClick`, `HandsContainer.MouseClick2`. A modded gesture goes
  in the same five places, ahead of `super`. The slot handlers resolve the item with
  `SlotsIcon icon; w.GetUserData(icon); icon.GetEntity()`; the hands one through the
  `ItemPreviewWidget` named `PanelWidget`->`Render`.
- **Alt has no getter.** `DayZGame` keeps `m_IsLeftAltHolding` private (`IsLeftCtrlDown()`
  is the only one exposed). Read the key itself: `KeyState(KeyCode.KC_LMENU)` /
  `KC_RMENU` (1_Core `ensystem.c:291`, a global proto vanilla's script console uses).
- **`WidgetEventHandler` keeps one handler per widget per event** (`map<Widget, ref Param>`
  filled with `Insert`, widgeteventhandler.c:5-30): registering a second `MouseButtonDown`
  on a slot icon's panel does not add a handler -- override the container's method instead.
- **`GameInventory.CanSwapEntitiesEx(looseGroundItem, itemInLocalContainer)` is true**
  (measured 2026-09-26 on a client-local mirror container): the screen offers SWAP (`PerformCombination`
  -> `player.PredictiveSwapEntities(target, selected)`) for an item lying on the ground
  dropped onto an item in a client-local container. A ground `InventoryLocation` has no
  parent -- server code that names the source by `GetParent()` must branch on
  `GetType() == GROUND`.
- **Which call a drop makes** (icon.c): onto a grid cell -> `SplitItemUtils.
  TakeOrSplitToInventoryLocation` -> `PredictiveTakeToDst`; onto another item's icon ->
  `ItemManager.GetChosenCombinationFlag` in the order COMBINE_QUANTITY2 (`target.
  CanBeCombined(selected)` -> `target.CombineItemsClient(selected)`), ADD_AS_ATTACHMENT,
  ADD_AS_CARGO, SWAP_MAGAZINE, SWAP (`CanSwapEntitiesEx`), FSWAP (`CanForceSwapEntitiesEx`),
  else nothing at all, silently.

## A hidden player slot (read from source 2026-11-09, 1.30; not measured on a stand)

A slot in `SurvivorBase attachments[]` and NOT in `InventoryEquipment playerSlots[]` is a
real slot the inventory screen never draws (gui-layouts.md §23). Vanilla keeps four of its
seventeen player slots that way: `Head`, `Hands`, `LeftHand`, `Splint_Right` (characters_data
config). For an item the player carries but never sees:

- **Bodies hide it too.** Another player who opens a dead, unconscious or restrained
  character gets the same `PlayerContainer`, built from the same `playerSlots` list
  (vicinitycontainer.c:497-513, playercontainer.c:681-704).
- **Hidden is not unreachable.** The free-place search walks every slot: `ActionTakeItem`
  asks `FindFreeLocationFor(item, FindInventoryLocationType.ANY, il)` (actiontakeitem.c:76),
  a drop on the inventory header asks `PredictiveTakeEntityToInventory(CARGO | ATTACHMENT,
  item)` (playercontainer.c:725-727). Either can put ANY item whose `inventorySlot[]` names
  the slot there, and the item vanishes from view. Let one dedicated class name it.
- **Gate removal, not arrival.** Block `CanReleaseAttachment` if needed, never the receive
  hooks ("Inventory hooks" above). Create it on the server with
  `GetInventory().CreateAttachmentEx(type, InventorySlots.GetSlotIdFromString("MyMod_Hidden"))`.
- **Hidden from the screen, not from code.** `EnumerateInventory` returns attachments
  ("Inventory hooks" above), and the owning client holds the item like any attachment.

## Nesting containers: only under a slot (read from source, measured 2026-09-26)

`Container_Base.CanPutInCargo(parent)` and `CanReceiveItemIntoCargo(item)`
(container_base.c:8/19) both refuse when `AreChildrenAccessible()` is false, and
`EntityAI.AreChildrenAccessible()` (entityai.c:1685 in 1.30) walks up the hierarchy and returns
false the moment any ancestor sits in CARGO or PROXYCARGO. So a bag lying in a crate's
cargo can neither take an item nor be put into another bag there; a jacket HUNG IN AN
ATTACHMENT SLOT (a player's Body slot, a mod's slot on a container) keeps its pockets
usable. Measured: a bandage moved into a bag in a container's cargo -> `LocationCanAddEntity`
false; the same into a hoodie in a slot -> fine. Vanilla's own sea chest behaves the same.
A container arriving WITH contents is fine either way (the tree moves as a whole).

## A placed item from a structure p3d (measured 2026-09-26)

`class X: Inventory_Base { model = "\DZ\structures\Furniture\Cases\locker\locker_closed_v1.p3d"; ... }`
works as a placed item: it stands upright on `PlaceOnSurface`, gets a network id, takes
`SetLifetime`, is saved with the world and comes back after a restart, and an
`ActionInteractBase` with `CCTCursor` finds it (measured on 1.29; since 1.30 the server
judges `CCTCursor` by the object's origin distance + collision radius, see actions.md). Overrides that give back what a
`HouseNoDestruct` had for free: `IsInventoryVisible() false` (not in the vicinity panel),
`IsTakeable() false`, `CanPutInCargo/CanPutIntoHands/CanPutAsAttachment false`, hitpoints
in `DamageSystem`. A `House` created by script is NOT in the world save -- it is gone at
the next boot -- which is why a script-placed static "disappears".

## A weapon draws its magazine only when told to (read from source, measured 2026-09-26)

`Weapon_Base.ShowMagazine()`/`HideMagazine()` (weapon_base.c:2133/:2141 in 1.30) switch the magazine
selection: `SelectionMagazineShow()/Hide()` (proto native on `Weapon`, weapon.c:447) or
`SetSimpleHiddenSelectionState(m_magazineSimpleSelectionIndex, ...)` on the weapons that
have one. The game calls them from exactly two places: the weapon FSM
(`SyncSelectionState(has_bullet, has_mag)` in `LoadCurrentFSMState`, `AfterStoreLoad`
and weaponfsm.c:557) and `ForceSyncSelectionState()` (weapon_base.c:454, used by
`RandomizeFSMState`, scarh.c, magnum.c). `Weapon_Base.EEItemAttached` (line 1108) only
calls `GetPropertyModifierObject().UpdateModifiers()` -- attaching a magazine by itself
shows nothing. MEASURED: a magazine created with `CreateAttachmentEx` into the slot of a
client-local (`ECE_LOCAL`) weapon is listed by the inventory panel, but the weapon's
preview is drawn without it. The fix is to call `weapon.ForceSyncSelectionState()` after
the attach (it reads what is attached now; `IsChamberFull` is false on such a weapon, so
the bullet stays hidden), and `HideMagazine()` directly when the magazine is deleted:
`ObjectDelete` is deferred to the end of the frame and `GetMagazine()` still answers the
doomed item until then. (The fix was written on 2026-09-26; its in-game verification
was still pending a rebuild at that date.)

## A RUINED container dumps its inventory; a hidden server-local container still takes damage (measured 2026-09-26)

`Container_Base.EEHealthLevelChanged` (container_base.c:96) calls
`MiscGameplayFunctions.DropAllItemsInInventoryInBounds(this, m_HalfExtents)` when the new
level is RUINED and the container has no parent -- every cargo item and attachment is
`TakeToDst`-ed to the GROUND at the container's own position (the same is done by
FireplaceBase, TentBase and GiftBox_Base). An object created with `ECE_LOCAL |
ECE_NOPERSISTENCY_WORLD` is not announced to any client but it is solid on the server and
TAKES DAMAGE like anything else: an explosive charge set off beside a placed box ruined the
unannounced container standing in the box's coordinates and dumped its 264 entities as
server-local ghosts on the ground. `Object.SetAllowDamage(false)` (proto native,
object.c:1196 in 1.30) is the switch that makes an entity ignore damage; call it right after
creation. Entities made with `LocationCreateLocalEntity` inside a non-persistent container
do NOT inherit the flag: once dropped on the ground they are ordinary local entities and
are written to the world save.

## ObjectDelete does not flag the entity within the frame; EntityAI.Delete() does (measured 2026-09-27)

`EntityAI.IsSetForDeletion()` is `IsPreparedToDelete() || m_PendingDelete || ToDelete() ||
IsPendingDeletion()` (entityai.c:812 in 1.30). `GetGame().ObjectDelete(e)` schedules the engine's
deletion but a tree walk in the same frame still met the entity (a merged-away stack was
written into a record right after the call). `EntityAI.Delete()` sets `m_PendingDelete = true`
and then queues `g_Game.ObjectDelete` through the system call queue (entityai.c:779 in 1.30,
object.c:82), so `IsSetForDeletion()` is true from the next line on. Delete mid-operation
entities with `e.Delete()` when anything in the same frame walks the tree.

On 1.30.164289 (2026-11-11, a diag server, a networked item in a living player's inventory)
`ObjectDelete` did more than schedule: within the same call `IsPendingDeletion()` and
`ToDelete()` read true, the item had no inventory location any more and its holder's cargo
counted one item fewer ("`ObjectDelete` frees the place within the call" above), while after
`Delete()` the item still stood at its cell. The walk that still met the entity was on the
retail build of 2026-09, on an unannounced container.


## A class of scope 1 is not saved with the world (measured 2026-11-24, diag 1.30.164289)

Three things made by one `CreateObjectEx(type, pos, ECE_PLACE_ON_SURFACE | ECE_NOLIFETIME)` on one
spot of a stand's own world, then the server stopped by its window (which writes the world) and
started again: the two whose config class had `scope = 1` were gone, the one of `scope = 2` stood
where it was made. A stand mod's `Inventory_Base` class of `scope = 1`, given `SetLifetime` when it
was made and an `OnStoreSave` of its own, never had that `OnStoreSave` called at the save (a line
printed in it never appeared); the same class at `scope = 2` was written, read back
(`OnStoreLoad`, then `EEOnAfterLoad`) and stood after the restart. So `scope = 1` is not only
"hidden from spawn lists": **the world's storage skips the class.** Use it for what must never be
saved -- a hologram's projection, a marker made on one client, an item that exists only while it is
held -- and give `scope = 2` to anything that must come back after a restart.

## A kit's deploy: the hold is longer than the deploy time (measured 2026-11-24)

`ActiondeployObjectCB` asks the kit for `GetDeployTime()` and the progress runs that long, but the
full-body deploy animation kneels the character down first. A one-handed kit with a
`GetDeployTime()` of 2 s: a hold of 5 s placed nothing, 6 s and 9 s placed it (virtual gamepad
trigger, diag client). With the game's default deploy time a hold of 7 s was too short and 14 s
enough (2026-11-23).

On the server the action makes a hologram of its own, and its projection is a REAL object:
`Hologram`'s constructor creates it with `ECE_PLACE_ON_SURFACE` when
`IsMultiplayer() && IsServer()` and with `ECE_TRACE | ECE_LOCAL` otherwise (hologram.c, 1.30). The
server's `ActionConditionContinue` calls that hologram's `EvaluateCollision` on every tick of the
hold, and `OnFinishProgressServer` calls it once more and returns without placing when it collides;
a kit is deleted only after it was placed. So a `modded class Hologram` that adds a refusal for its
own projection refuses on the server too, and the kit stays in the player's hands. What the action
sends with the deploy is its to extend: an action that inherits `ActionDeployObject` writes one more
value after `super.WriteToContext`, reads it after `super.ReadFromContext` into a receive-data class
of its own (made BEFORE the call to `super`, which only makes one when none was handed in) and takes
it in `HandleReciveData` -- a value chosen while aiming reached the server that way.

## A hidden selection blanked in EEInit, and shown again (measured 2026-11-24)

An item held in hands whose eight hidden selections were emptied with `SetObjectTexture(i, "")` in the
client's `EEInit` (its synchronised count still 0) and given their texture in the first
`OnVariablesSynchronized` drew nothing at all, on its holder and on two other characters, while a
`Print` in the same function said "6 of 6 shown" with the right texture path. Left as the config
made it until the synchronised count arrived, and given
`SetObjectMaterial(i, <its hiddenSelectionsMaterials entry>)` together with the texture when shown,
it drew. Both changes went in together, so which of the two was needed is not known; the rule that
came out: blank nothing before the first synchronisation, and set the material when a selection is
shown again. Blanking a selection of a model that is drawn does work
(`SetObjectTexture(i, "")` hid the cards a hand did not hold).

Not every selection, though (measured 2026-11-30, diag 1.30.164423): with each card made two
selections -- its back and its face, each its own section, the faces' polygons wearing a texture
baked into the p3d that differs from the backs' -- `SetObjectTexture(i, "")` on a face left it
drawn with the p3d's own texture, while a back so emptied did hide. `simpleHiddenSelections[]` in
the config (the same names) and `SetSimpleHiddenSelectionState(i, false)` (`i` is the index in
that list; `true` shows it again) hid and showed both, the textures put on through
`SetObjectTexture` as before.

## The server does not turn a player; the client's heading model does (measured 2026-11-24)

`player.SetPosition(p)` on the server puts a connected player on the point. `SetOrientation(o)`
beside it left the client's view facing where it had faced: where a body faces is its own client's
heading. The client turns it through one frame of the heading model -- a `modded class PlayerBase`
whose `HeadingModel(float pDt, SDayZPlayerHeadingModel pModel)` sets `pModel.m_fHeadingAngle` and
`pModel.m_fOrientationAngle` to `-yaw * Math.DEG2RAD` (the heading is in radians and counts the
other way round) and returns true once, then goes back to `super`. A body facing 180 was put on a
spot whose wanted facing was 90 and faced 90 after that frame.

## Health cannot be read on a client (measured 2026-11-24)

`player.GetHealth("", "")` in a client's menu `Update` threw
`Virtual Machine Exception -- Reason: Object::GetHealth cannot be called on client` on every frame
(a script log of 76,000 lines in three minutes); the function ends at that line, so everything a
menu did after it never ran. A client learns that its player was hit from
`PlayerBase.OnPlayerRecievedHit()` -- the call on which the game closes its own map -- and a mod's
window that must close on a hit listens there.

## Fifty-two more inventory slots, and what a thing full of attachments costs (measured 2026-11-24, diag 1.30.164289)

A stand mod declared fifty-two slots of its own (`CfgSlots`, `class Slot_MyMod_C00 { name =
"MyMod_C00"; ... }` to `C51`), a box whose `attachments[]` names them all, fifty-two small items
each with one of the names in `inventorySlot[]`, and the same box as a cargo of 13 by 4. Loaded
beside a framework, an admin tool and one terrain with its objects:

- **Every one of the fifty-two names answered a slot id** (`InventorySlots.GetSlotIdFromString`,
  none `INVALID`). The list of slot names is one for all mods, and no ceiling on it is documented:
  `inventoryslots.c` names 32 "pre-populated" slots and no maximum. Counted on 2026-11-24 in PBO
  configs (the `Slot_*` class names of every `config.bin`, nothing booted): the game's own declare
  about 470, the seventy mods of one live server's pack about 1500 more, so two thousand slots on a
  server are an everyday thing. A slot's id is no small index either:
  `InventorySlots.GetSlotIdFromString("Body")` read 5119774. Do not write "a heavy modpack's slot
  table" down as a risk without a source: it was written so once here, as a guess.
- **`InventorySlots.COUNT` is not the number of slots**: it read 32 with the fifty-two declared.
- **Filling**: fifty-two `CreateAttachmentEx(type, slotId)` took 14.1 ms and the box held fifty-two
  (`AttachmentCount`); fifty-two `CreateEntityInCargo` into the 13-wide grid took 6.1 ms and the
  cargo held fifty-two (`GetCargo().GetItemCount()`). A cargo wider than the game's own ten
  columns is taken by the engine; how the inventory screen draws it was not looked at.
- A slot with no proxy in the holder's model works and shows nothing on the model.

## A kit that goes into what it placed (read in the game's scripts and measured 2026-11-24, diag 1.30.164289)

A stand mod's deployable kit (`MyMod_Deck`: `IsBasebuildingKit()` true, placed with the game's own
`ActionDeployObject` and a hologram) makes a mat (`MyMod_Mat`) in `OnPlacementComplete` and has to end
up INSIDE that mat, as its attachment, with the fifty-two attachments it carries itself.

- **The game deletes a placed kit when the action ends**: `ActionDeployObject.OnEndServer`
  (actiondeployobject.c:205-238) calls `m_MainItem.Delete()` when the item was placed and
  `IsBasebuildingKit()`. A kit is not dropped while it is being placed (`ActionDeployBase.DropDuringPlacing`
  returns for a kit) and is not moved to the spot (`MoveEntityToFinalPosition` returns for a kit): at
  `OnPlacementComplete` it is still in the placer's hands.
- **Sparing it**: a flag on the kit that makes `IsBasebuildingKit()` answer false, raised only for the
  length of `super.OnEndServer(action_data)` in an override of the action (a `modded class
  ActionDeployObject`, or the mod's own action class). A statement later it is a kit again: back in the
  hands, the client offers "Choose placement" for it.
- **Into the mat**: in `OnPlacementComplete` on the server,
  `player.ServerTakeEntityToTargetAttachmentEx(mat, this, slotId)`, which is what the game does in
  `ActionCreateIndoorFireplace.OnExecuteServer`. The call answered `true` and the kit's parent was still
  the player when it returned: a move out of a player's hands is a hand event, stored
  (`DayZPlayerInventory.HandEvent`) and sent through a juncture (`HandleHandEvent`, SERVER mode), and
  `HumanInventory.RedirectToHandEvent` answers true whether or not the event is taken. The mat's
  `EEItemAttached` fired 73 ms later (one client, on the same machine). After that the mat held the kit,
  the kit its fifty-two attachments, and the hands were empty on the server and on the client. Whoever
  asks has to look again; the answer of the call says nothing.
- **The placer's own client is asked too**: `HandGuardCanMove` (hand_guards.c:290-313) calls
  `GameInventory.LocationCanMoveEntity` unless the event is another player's, so the target's
  `CanReceiveAttachment` has to say yes on that client. Not measured: what a "no" on the client does.
- **A restart**: the mat came back from storage holding the kit and the kit its fifty-two attachments.
  `EEItemAttached` fires for the kit while the mat is being loaded.
- **Back out**: `mat.GetInventory().DropEntityWithTransform(InventoryMode.SERVER, mat, kit, transform)`
  had the kit on the ground inside the call (no parent at once: `GameInventory.TakeToDst` in SERVER mode
  is `LocationSyncMoveEntity` and a message to the clients), so the mat can be deleted in the same tick
  without taking the kit with it. `player.ServerTakeEntityToHands(kit)` (the game: `ActionRepackTent`)
  then had it in the player's hands, attachments and all, within three seconds, on both sides.
- The bridge's `world_delete` does not reach a thing in a player's hands (0 deleted);
  `GetGame().ObjectDelete(item)` on the server does, and the hands are free a tick later.

## Universal slots, a container that is shut, and hands that are too far (measured 2026-11-24, diag 1.30.164289)

A stand mod's box (`MyMod_Deck`) lists sixty-two attachment slots of the mod's own (`MyMod_Card01` to
`MyMod_Card62`; a smaller box lists the first fifty-two), and every one of fifty-two item classes
(`MyMod_Card_*`) names all sixty-two in `inventorySlot[]`. A mat (`MyMod_Mat`) holds one such box in a slot
of its own and a few loose cards in a small cargo.

- **An item that fits many slots goes into the first free one.** `box.GetInventory().CreateAttachment(type)`
  fifty-two times filled the fifty-two slots of the smaller box; in the larger one ten further cards went
  into the ten further slots. For an item that exists already,
  `box.GetInventory().FindFreeLocationFor(item, FindInventoryLocationType.ATTACHMENT, loc)` names a
  free slot and `TakeToDst(InventoryMode.SERVER, src, loc)` puts it there inside the call.
- **What a player sees of it.** An item in the hands shows its attachment slots under its picture in the
  inventory, eight to a row: a filled slot as the attachment's picture, an empty one as the slot's ghost
  icon. The cursor over a filled slot names the attachment (its `displayName` and `descriptionShort`), over
  an empty one the slot (`CfgSlots` `displayName`). With the real mouse: a drag from a slot into clothing
  took the attachment out; a drag from clothing onto an empty slot put it in; a drop on the hands item's
  own picture did NOT attach it, the game swapped the hands (the dragged item into the hands, the box with
  all its attachments into the clothing, where it takes the cells of its own size); a double click on an
  attachment in its slot took nothing out.
- **A container that says no to everything still gets its own back from storage.** The mat's
  `CanReceiveAttachment`, `CanReleaseAttachment`, `CanReceiveItemIntoCargo` and `CanReleaseCargo` answered
  false on the server when it stopped. After the restart it held its box, the box its sixty-two
  attachments, and the cargo its loose cards, read before any client joined: the storage load does not
  ask those four. So a thing may be shut to players for good and opened only for the moments its own
  server code moves something (a time stamp the four overrides look at).
- **Hands that are too far take nothing, and the call does not say so.** `player.ServerTakeEntityToHands(item)`
  with the item on the ground 0.7 m from the player: in the hands within the next few seconds. Twelve
  metres away: the hands stayed empty and the item lay where it was. The take is the game's hand event,
  and it checks its source against `GameInventory.c_MaxItemDistanceRadius`, 2.5 m (inventory.c:815;
  `HandEventTake.CheckRequestSrc`, hand_events.c:222-224). An action whose cursor reaches farther than
  that (`CCTCursor(3.2)`) can therefore hand a player something his hands will not take: leave the thing
  where a player finds it.
- **An item with attachments that was ever stored can be told from a new one for free**: `OnStoreLoad`
  runs only for the former. A flag set there, and a fill deferred by a fraction of a second after
  `EEInit` that looks at the flag, fills a new box once and never an old one; nothing of the box's own is
  written to storage for it. The price: boxes that existed before the build that added the contents come
  back empty.

## Textures, the inventory picture, the ground and the hand (measured 2026-11-24, diag 1.30)

**Textures that differ only by their folder were drawn as one.** A stand mod's card item has
two hidden selections, `face` and `back`, and gets its pictures by `SetObjectTexture` on the
server and on each client. Two decks of such cards kept their pictures in two folders under
the same names (`MyMod\data\cards\red\c_2s_co.paa`, `MyMod\data\cards\blue\c_2s_co.paa`).
With both decks open in one inventory, every card of a face drew the same picture in both
decks: one deck's for some faces, the other's for the rest. A `Print` beside each
`SetObjectTexture` showed the right path for every card on the server and on the client,
and the files in the pbo were the right ones (decoded back to PNG). Renamed to
`red_2s_co.paa` and `blue_2s_co.paa`, nothing else changed, each deck drew its own. Give
every texture a file name no other texture has: the mod's prefix and the variant in the
NAME, not only in the folder.

**The inventory picture's camera is in the model.** The game's `icon.c` gives the preview
the item (`SetItem`), the orientation `"0 0 0"` and `SetView(GetViewIndex())`; the camera
stands at the Memory LOD point `invView` and frames the points `boundingbox_min` and
`boundingbox_max`. A card standing in its model (in X-Y, thin along Z) and a box of cards
had neither point and were drawn edge-on. With `invView` 0.30 in front of the card's -Z
side and the box points 2 mm round it, the slot showed the card's face; a box with
`invView` 0.24 in front of one large side, a little aside and above, showed that side and
two edges. The game's own models carry the same points with `ce_center` and `ce_radius`
beside them; `invView` of PunchedCard is (-0.0145, 0.0116, -0.352), of Cassette (0.0544,
0.0216, -0.2348), of Matchbox (-0.2171, 0.2961, -0.3394), of Paper (-0.2745, -0.2918, 0.2992)
(read off the unpacked models).

**`rotationFlags = 16` lays an item with +Z on top.** On the ground, the model's Z axis
stood upright and its +Z side faced the sky: a card standing in its model lay with its +Z
side up, a box standing in its model likewise, and the same box modelled lying (Z along its
length) stood on its end. `rotationFlags = 32` left the standing box standing on its end
-- on its OTHER end: 32 turns the model upside down. Measured 2026-11-25 (diag 1.30) on an
open tray modelled the way it stands on a table, its open side towards +Y and the origin
under the middle of its underside: dropped with 32 it lay upside down, showing its
underside; with 0 it lay as modelled, open side up. 0 is also what the game's own Pot,
Candle and gas canisters get, which name no `rotationFlags` and stand upright.
Only 0, 16 and 32 were tried. The values in the game's own configs (the unpacked `dz`, 1.30):
1 (168 classes: books, mushrooms), 2 (69: bags, masks, ammunition), 4 and 8 (car doors, a
value a side), 12 (46), 16 (55: hats, optics, Paper), 17 (223: weapon parts), 32 (3:
TunaCan, CarRadiator, LegsCover_Improvised), 34 (56: eyewear, crossbow bolts), 63 (7: tins),
64 (6: bottles, fireplaces), 256 (1: PileOfWoodenPlanks).

**The game's hold poses can be borrowed.** In a `modded class ModItemRegisterCallbacks`,
`RegisterOneHanded`:
`pType.AddItemInHandsProfileIK("MyMod_Card", "dz/anims/workspaces/player/player_main/player_main_1h.asi", pBehavior, "dz/anims/anm/player/ik/gear/PunchedCard.anm");`
Seen on a character: `PunchedCard.anm` holds a card standing in its model, origin at its
middle, by its end between thumb and fingers, the -Z side seen from in front of the
character; `Matchbox.anm` holds a box in the palm with the model's -Z towards the thigh;
`paper.anm` holds a sheet by a corner; `cassette.anm` holds a cassette by an end, edge-on;
`tuna.anm` (TunaCan and TunaCan_Opened) holds a round tray modelled upright, origin under
its middle, by its rim with the open side turned outwards -- the way the game shows its own
open tins in the hand: `foodcan100g.anm` holds Pate_Opened with its opening towards
whoever looks at the character too (seen 2026-11-25).
So a box that shows +Z on the ground (`rotationFlags = 16`) and is held in the Matchbox
pose turns its -Z side to its holder's body: if both are to show the same picture, give
both sides that picture.

**An item's own animation set reaches the sitting gestures too.** The `.asi` named in
`AddItemInHandsProfileIK` can be the mod's own: a text file in the mod's PBO, in the game's
format, which names the game's set as its parent and overrides only the lines it lists:

```
AnimSetInstanceSource {
 Template "{F0C651DE8E24A5DE}DZ/anims/workspaces/player/player_main/player_main.ast"
 ParentTemplates {
  "{7324B2E80BB624A1}DZ/anims/workspaces/player/player_main/player_main_1h.asi"
 }
 Lines {
  AnimSetInstanceSource_Line "Gesture.SitACro.Loop" {
   Resource "{1CC3CFA0FC0FD2D8}DZ/anims/anm/player/gestures/campfire/p_1hd_campfire_idle01.anm"
  }
  AnimSetInstanceSource_Line "Locomotion.Erc.Idle" {
   Resource "{9CBBB4234C464A06}DZ/anims/anm/player/gestures/campfire/p_campfire_idle01.anm"
  }
 }
}
```

registered as `AddItemInHandsProfileIK("MyMod_Item", "MyMod/anims/mymod_item.asi", pBehavior,
"dz/anims/anm/player/ik/gear/paper.anm")`. Measured 2026-11-30 (DayZDiag 1.30.164423, a
dedicated diag server, with a graph-replacing animation mod loaded): while the item was in
the hands, standing still played the overriding clip (the character sat on the ground
while its stance stayed erect) on the local player and on a remote one alike, and the
emote "sit A" (`EmoteSitA`, gesture 14) played the `Gesture.SitACro.In/Loop/Out` clips of
the item's set, not the game's. The game does the same itself: `player_main_1h.asi` gives
`Gesture.CampfireCro.*` its own `p_1hd_campfire_*` clips. So a held item can have its own
way of being sat with, with no graph file shipped; the lines of a set are those of
`player_main.asi` (`Gesture.SitBCro.*`, `Gesture.CampfireCro.*`, `Locomotion.Erc.Idle` and
its `Idle01`..`Idle05`, `Locomotion.Cro.Idle`, ...).

**Which sitting emotes take an item in the hands** (`4_World/classes/emoteclasses/
emoteclasses.c`, 1.30): `EmoteSitA` (14) takes one and shows it (`m_HideItemInHands =
false`, no condition); `EmoteSitB` (15) and `EmoteCampfireSit` (13) refuse while anything is
held (`EmoteCondition` returns `!m_Player.GetItemInHands()`), and the campfire one hides
the item besides (`m_HideItemInHands = true`). `CanPlayEmote` asks `EmoteCondition`, so a
refused emote is dropped without a word. A `modded class EmoteSitB` / `EmoteCampfireSit`
whose `EmoteCondition` returns true when the held item is the mod's own (else `super`), and
an `EmoteCampfireSit.GetHideItemInHands()` that returns false for it, let both play with
that item shown and change nothing for any other item (measured 2026-11-30, same build).

**A grip of one's own** (measured 2026-11-30, same build). A game grip
(`dz/anims/anm/player/ik/gear/*.anm`) keys the hand and its fingers, `RightHandOrigin` and
`RightHand_Dummy`; the item is drawn at `hand(body) * inverse(RightHandOrigin) *
RightHand_Dummy` (references/anm-format.md). A copy of a game grip with only the dummy's key
moved -- and, where wanted, the fingers' keys replaced -- registered with
`AddItemInHandsProfileIK` like a game grip, held the mod's item where the key put it: a box
hung beside the thigh by one edge, a 16 mm cube and small pieces pinched between the thumb
and the index finger, a flat item pinched between the thumb and the side of the index finger
with the other three fingers closed. An item with no registration of its own takes
`Inventory_Base`'s, the apple's grip (`dayzplayercfgbase.c`): a small item then floats beside
the closed fist.

**A full-body gesture of an item's set brings its own fingers.** The game's sitting clips key
the right hand's fingers (an open hand); played as an item set's `Gesture.*` lines they
override the grip's fingers, and the item hangs from an open hand. Key the fingers of those
clips to the grip's (measured 2026-11-30, same build).

**A gesture on a character no player controls** (measured 2026-11-30, same build).
`PlayerBase.CommandHandler` updates the emote manager only for a selected player
(`if (m_EmoteManager && IsPlayerSelected()) m_EmoteManager.Update(pDt)`), and a gesture asked
for the usual way -- the server's `SJ_GESTURE_REQUEST` sync juncture, what it sends for a
player's request (`EmoteManager.OnInputUserDataProcess`) -- only sets a deferred gesture for
that update: on a character the server made (`CreateObjectEx("SurvivorM_...")`) nothing
started. The server plays it at once with `EmoteManager.PlayEmote(id)` (which asks
`CanPlayEmote`, then starts the gesture's command) and ends it with `EndCallbackCommand()`:
two such characters took `EmoteSitA`, `EmoteSitB` and `EmoteCampfireSit` one after another,
seen from a client. `HumanCommandMove.ForceStance(DayZPlayerConstants.STANCEIDX_CROUCH)` on
the server crouched them.

**A clip of one's own for one empty-handed player** (measured 2026-12-01, diag 1.30.164423).
The empty-handed animation set is everybody's, so a clip for one player only (a squat for the
crouch, say, without changing everyone's crouch) rides on an invisible item put into his empty
hands: an `Inventory_Base` class with `model = "\DZ\data\empty.p3d"` (the game gives that model
only to invisible buildings), registered with `AddItemInHandsProfileIK` to an animation set of
its own whose parent is `player_main_1h.asi` and which overrides `Locomotion.Cro.Idle`. Put into
the hands by the server (`GetHumanInventory().CreateInHands`), it drew nothing and left no line
in the server's log or the client's RPT, and the crouch played the set's clip: on the server the
skeleton's head stood 0.345 m above Spine3, the clip's 0.34 against the game crouch's 0.23 (seen
on two server-made characters and on a player). The one-handed parent holds an item in the
campfire gesture and the standing idles (`Gesture.CampfireCro.*` are `p_1hd_campfire_*`, the
idle variants pistol idles); point those lines back at `player_main.asi`'s empty-handed
resources -- the sit A and B gestures the 1h set does not override, so they are the empty-handed
ones already. `EmoteSitB` and `EmoteCampfireSit` refuse anything held (`EmoteCondition` returns
`!GetItemInHands()`) unless modded, and the campfire hides what is held (`m_HideItemInHands`). The
item's name shows where the HUD names what the hands hold.
