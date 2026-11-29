package com.mcpbuilder.world;

import net.minecraft.world.level.block.BedBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.ButtonBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.LadderBlock;
import net.minecraft.world.level.block.LanternBlock;
import net.minecraft.world.level.block.LeverBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;

/** Plain-language meaning of facing/half/axis for the block families LLMs usually get wrong. */
public final class Orientation {
   private Orientation() {
   }

   public static String note(Block block) {
      BlockState def = block.defaultBlockState();
      String id = def.typeHolder().getRegisteredName();
      if (block instanceof StairBlock) {
         return "facing = the direction you walk UP; the tall back half sits on the facing side. A staircase climbing south is a "
            + "diagonal of stairs[facing=south]. Roof: north slope facing=south, south slope facing=north, east slope facing=west, "
            + "west slope facing=east. half=top = upside-down. As a chair the back rest is on the facing side. Leave shape out.";
      } else if (block instanceof DoorBlock) {
         return "facing = the direction you walk when going in through it. Place only the lower half; the upper half is added. "
            + "Keep the cells in front of and behind the door free, 2 high. Double doors: both face the same way; their hinges "
            + "are paired automatically so they open against the frame (leave hinge out).";
      } else if (block instanceof TrapDoorBlock) {
         return "half=top = thin panel at the top of the block (tables, ledges), half=bottom at the bottom. open=true = vertical "
            + "panel on the side opposite to facing (facing=south stands against the north edge).";
      } else if (block instanceof FenceGateBlock) {
         return "facing = the direction you walk through it (perpendicular to the fence line: an east-west fence uses facing=north or south). "
            + "in_wall=true is computed automatically when placed beside walls.";
      } else if (block instanceof FenceBlock || block instanceof WallBlock || block instanceof IronBarsBlock) {
         return "north/south/east/west (and up on walls) are computed automatically from neighbours via auto_connect; omit them when placing.";
      } else if (block instanceof BedBlock) {
         return "facing = direction from the foot to the head. Place only the foot; the head goes on the facing side.";
      } else if (block instanceof SlabBlock) {
         return "type=bottom (lower half), top (upper half, flush with full blocks for ceilings/floors), double (full block). "
            + "Do NOT place floor-standing blocks (fences, torches, doors, beds, furniture) on type=bottom — they will float 0.5 blocks in midair; use type=top or double.";
      } else if (block instanceof LadderBlock || id.contains("wall_torch") || id.contains("wall_sign") || id.contains("wall_banner")
         || id.contains("wall_head") || id.contains("wall_skull") || id.endsWith("tripwire_hook")) {
         return "facing points AWAY from the wall it hangs on; the block on the opposite side must be solid. A torch on the inside "
            + "of a north wall uses facing=south.";
      } else if (block instanceof ButtonBlock || block instanceof LeverBlock) {
         return "face=floor|wall|ceiling; for face=wall, facing points away from the wall.";
      } else if (block instanceof LanternBlock) {
         return "hanging=true hangs from the block above (or a chain), hanging=false stands on the block below.";
      } else if (def.hasProperty(BlockStateProperties.ROTATION_16)) {
         return "rotation 0..15 instead of facing: 0 = front faces south, 4 = west, 8 = north, 12 = east.";
      } else if (block instanceof RotatedPillarBlock) {
         return "axis=y vertical, x runs east-west, z runs north-south.";
      } else if (def.hasProperty(BlockStateProperties.HORIZONTAL_FACING) || def.hasProperty(BlockStateProperties.FACING)) {
         return "facing = the direction the front/opening looks toward (a chest against the north wall opening into the room "
            + "uses facing=south).";
      } else {
         return null;
      }
   }
}
