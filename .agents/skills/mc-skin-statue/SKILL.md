---
name: mc-skin-statue
description: Build a giant 3D block statue of a Minecraft player skin in the connected Minecraft world (MCP Builder mod, mc__* tools). Use when the user asks for a statue/heykel/model of a skin, a player, a minesk.in / mineskin.org link, a skin PNG or a player name. Handles download, pixel-to-block colour matching, outer skin layer, rotation, pedestal, preview and fast sending.
---

# Minecraft skin statue

A skin is a 64x64 PNG. Every pixel becomes an S x S patch of the best-matching
block on the matching face of a 3D box (head 8x8x8, body 8x12x4, arms 4x12x4
(slim 3x12x4), legs 4x12x4). The outer layer (hat, jacket, sleeves, pants) is a
1-block shell around each box. Everything is done by `scripts/skin_statue.py`.
**Do not hand-place pixels or write your own UV mapping.** The script is tested.

Reply to the user in their language (often Turkish).

## What you need from the user
1. **Skin**: minesk.in/mineskin link or uuid, a player name, a .png URL or a local .png path.
2. **Scale**: 2x (~64 blocks tall), 3x (~96, default), 4x (~128). Height is 32*S blocks plus the pedestal.
3. **Place** (optional): if not given, put it in front of the player on free ground.

If the skin and scale are given, do not ask more questions. Pick the place yourself.

## Steps (follow in order)

### 1. Look at the world
- Call `mc__status`. Note the player position, the facing and the world y-limits.
- Call `mc__scene` with radius 40..63 (max 63). Read the map legend.
- Footprint at scale S, pedestal included:
  - The figure is `16*S + 2` wide (across the shoulders) and `8*S + 2` deep.
  - The pedestal adds 4 blocks each side. At 3x that is about 56 x 34 blocks.
- Find a rectangle of plain ground (grass, dirt, sand, `^` etc.) with **no player
  builds** (concrete, wool, planks, glass, lanterns ...). Keep 3+ blocks from anything built.
- Choose `--facing` so the statue LOOKS TOWARD the player or the main road/village.
  - If the player looks east, the statue sits east of them and faces **west**.
  - If the player looks south, it sits south and faces **north**, and so on.
- Note `--ground`: the y of the ground surface block, i.e. the top grass block. Not the air above it.
- Make sure `ground + 4 + 32*S + 2` is below the world top (usually 319).
- Check your memory notes for builds you must not touch.

### 2. Generate
Downloads go to a fresh temp dir automatically.
```bash
python "C:/Users/remix/.claude/skills/mc-skin-statue/scripts/skin_statue.py" --skin "<link|name|png>" --center <X> <Z> --ground <Y> --facing <west|east|north|south> --scale 3 --out "<scratchpad>/statue.json"
```
Useful options:
- `--pedestal 0` builds without a pedestal (default height is 4).
- `--hollow` leaves the core empty and uses about 60% fewer blocks.
- `--slim yes|no` forces the arm width. Default is auto: Alex/slim skins use 3px arms.
- `--exclude coal_block,gold_block` stops a block from being used.

Read the printed `bbox`. It must lie entirely on the free ground you chose.
If it does not, move `--center` and run the command again.

### 3. Look at the preview (mandatory)
Open `<out>.preview.png` with the Read tool.
- The left half is the front view and the right half is the side view.
- Check that the face, clothes and colours look like the skin.
- Read the `colour map` line. If a large area got an ugly block (e.g. skin -> brown
  wool), rerun with `--exclude <that_block>` and look again.

### 4. Send to the game
```bash
python "C:/Users/remix/.claude/skills/mc-skin-statue/scripts/send_blocks.py" "<scratchpad>/statue.json"
```
- 50k blocks take about 5-10 s. Run it in the foreground with a 600000 ms timeout.
- Write down the printed **undo_id**. `mc__undo` removes the statue.
- `TOTAL FAILED COMMANDS` must be 0.
  - If it is not 0, run the same command again. That is safe: it only fixes blocks that differ.
  - Common causes are unloaded chunks: the player must be within render distance.
- Endpoint default is `http://127.0.0.1:25590/mcp`. Use `--endpoint` if `mc__status` shows another one.
- Do **not** send 50k blocks through the `mc__place` / `mc__build` tool arguments.
  It is far too big for your context. Always use the script.

### 5. Check
- `mc__scan` a thin slab through the face. The volume must stay under 32768 cells.
  - Example for facing west: the slab is the 4 front-most x columns over the full height and width.
- You should see skin, hair and eye blocks there, not only air.
- Tell the user these things:
  - the location (bbox), which way it faces, the height and the block count
  - the undo_id
  - that you have not seen it in-game yourself
- Save a memory note: location, undo_id and skin link.

## Pitfalls (learned the hard way)
- **Facing** = where the statue's FACE looks. Facing toward the player means the opposite of the player's own facing.
- **Ground y**: one too high and the statue floats; one too low and the pedestal is buried.
  Use `mc__inspect` on a ground block if unsure.
- **Big statues**: 4x and above is about 110k+ blocks. The script batches 90k per call, so that is fine.
- **HD skins** (128x128+) are rejected. Old 64x32 skins work (left limbs mirror the right ones).
- **Colours**: dark skins/shadows can map to coal_block or black wool. Pants often map to blue_terracotta.
  That is the nearest match. Explain it rather than hand-editing hundreds of blocks.
- **Never edit the UV/face logic** in the script. If something looks mirrored, first check `--facing`.
- **Poses** (raised arm etc.) are not supported by the script. For a pose, build the statue,
  then tell the user it is a straight pose. Do not hack the script under time pressure.
