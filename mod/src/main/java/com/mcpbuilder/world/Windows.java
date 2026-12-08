package com.mcpbuilder.world;

import com.mcpbuilder.mcp.ToolException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.SlabType;

/**
 * Semantic window builder. Guarantees zero see-through slits around arched, pointed-arch, round, and
 * transom windows by either placing a full sealed glazing layer 1 block inward (recessed) or keeping full
 * connected glazing in the wall plane with the arch trim 1 block outward (protruding).
 */
public final class Windows {
   public static final List<String> STYLES = List.of("flat", "arched", "pointed_arch", "round", "transom");
   public static final List<String> DEPTH_MODES = List.of("recessed", "protruding");
   private static final Set<String> STAIR_PROPS = Set.of("facing", "half");
   private static final Set<String> SLAB_PROPS = Set.of("type");
   private static final Set<String> TRAPDOOR_PROPS = Set.of("facing", "half", "open");

   private Windows() {
   }

   public static Map<BlockPos, CommandPlanner.Target> plan(
      String style, String depthMode, BlockPos from, BlockPos to, Direction outward,
      BlockState glass, BlockState frameStair, BlockState frameFull, BlockState sill, BlockState shutter
   ) {
      if (!STYLES.contains(style)) {
         throw new ToolException("Unknown window style '" + style + "'. Use one of " + STYLES);
      }
      if (!DEPTH_MODES.contains(depthMode)) {
         throw new ToolException("Unknown depth_mode '" + depthMode + "'. Use one of " + DEPTH_MODES);
      }
      if (outward == null || !outward.getAxis().isHorizontal()) {
         throw new ToolException("'facing' must be north, south, east, or west");
      }

      int x0 = Math.min(from.getX(), to.getX());
      int x1 = Math.max(from.getX(), to.getX());
      int y0 = Math.min(from.getY(), to.getY());
      int y1 = Math.max(from.getY(), to.getY());
      int z0 = Math.min(from.getZ(), to.getZ());
      int z1 = Math.max(from.getZ(), to.getZ());

      Direction right = outward.getClockWise();
      Direction left = right.getOpposite();
      if (right.getAxis() == Direction.Axis.X ? z0 != z1 : x0 != x1) {
         throw new ToolException("from/to must lie flat in the wall: one block thick along " + outward.getAxis().getName());
      }

      int width = right.getAxis() == Direction.Axis.X ? (x1 - x0 + 1) : (z1 - z0 + 1);
      int height = y1 - y0 + 1;
      if ((long)width * height > 4096L) {
         throw new ToolException("A window covers at most 4096 blocks");
      }
      if (style.equals("round") && (width < 2 || height < 2)) {
         throw new ToolException("round window needs at least 2x2 opening");
      }
      if (!style.equals("flat") && !(frameStair.getBlock() instanceof StairBlock)) {
         throw new ToolException("'frame_block' must be a stair block (or a block with a matching *_stairs), got: "
            + frameStair.typeHolder().getRegisteredName());
      }
      if (shutter != null && !(shutter.getBlock() instanceof TrapDoorBlock)) {
         throw new ToolException("'shutters_block' must be a trapdoor, e.g. minecraft:spruce_trapdoor");
      }

      BlockPos base = new BlockPos(right.getStepX() >= 0 ? x0 : x1, y0, right.getStepZ() >= 0 ? z0 : z1);
      Map<BlockPos, CommandPlanner.Target> out = new LinkedHashMap<>();

      if (style.equals("flat")) {
         CommandPlanner.Target glassTarget = new CommandPlanner.Target(glass, Set.of());
         for (int v = 0; v < height; v++) {
            for (int u = 0; u < width; u++) {
               out.put(cell(base, right, outward, u, v, 0), glassTarget);
            }
         }
      } else {
         Map<Long, CommandPlanner.Target> trim = buildTrim(style, width, height, left, right, frameStair, frameFull);
         if (depthMode.equals("recessed")) {
            CommandPlanner.Target air = new CommandPlanner.Target(Blocks.AIR.defaultBlockState(), Set.of());
            CommandPlanner.Target sealedGlass = new CommandPlanner.Target(sealedGlassState(glass), Set.of());
            for (int v = 0; v < height; v++) {
               for (int u = 0; u < width; u++) {
                  CommandPlanner.Target t = trim.get(packUV(u, v));
                  out.put(cell(base, right, outward, u, v, 0), t != null ? t : air);
                  out.put(cell(base, right, outward, u, v, -1), sealedGlass);
               }
            }
         } else {
            CommandPlanner.Target wallGlass = new CommandPlanner.Target(glass, Set.of());
            for (int v = 0; v < height; v++) {
               for (int u = 0; u < width; u++) {
                  out.put(cell(base, right, outward, u, v, 0), wallGlass);
                  CommandPlanner.Target t = trim.get(packUV(u, v));
                  if (t != null) {
                     out.put(cell(base, right, outward, u, v, 1), t);
                  }
               }
            }
         }
      }

      if (sill != null) {
         CommandPlanner.Target sillTarget = sillTarget(sill, outward);
         for (int u = 0; u < width; u++) {
            out.put(cell(base, right, outward, u, -1, 1), sillTarget);
         }
      }

      if (shutter != null) {
         CommandPlanner.Target shutterTarget = new CommandPlanner.Target(
            shutter.getBlock().defaultBlockState()
               .setValue(TrapDoorBlock.FACING, outward)
               .setValue(TrapDoorBlock.HALF, Half.BOTTOM)
               .setValue(TrapDoorBlock.OPEN, true),
            TRAPDOOR_PROPS
         );
         for (int v = 0; v < height; v++) {
            out.put(cell(base, right, outward, -1, v, 1), shutterTarget);
            out.put(cell(base, right, outward, width, v, 1), shutterTarget);
         }
      }

      return out;
   }

   private static Map<Long, CommandPlanner.Target> buildTrim(
      String style, int width, int height, Direction left, Direction right, BlockState frameStair, BlockState frameFull
   ) {
      Map<Long, CommandPlanner.Target> trim = new LinkedHashMap<>();
      CommandPlanner.Target full = new CommandPlanner.Target(frameFull, Set.of());
      CommandPlanner.Target topLeft = stairTarget(frameStair, left, Half.TOP);
      CommandPlanner.Target topRight = stairTarget(frameStair, right, Half.TOP);
      CommandPlanner.Target botLeft = stairTarget(frameStair, left, Half.BOTTOM);
      CommandPlanner.Target botRight = stairTarget(frameStair, right, Half.BOTTOM);

      switch (style) {
         case "arched", "transom" -> {
            if (width >= 5 && height >= 3) {
               trim.put(packUV(0, height - 1), full);
               trim.put(packUV(width - 1, height - 1), full);
               trim.put(packUV(1, height - 1), topLeft);
               trim.put(packUV(width - 2, height - 1), topRight);
               trim.put(packUV(0, height - 2), topLeft);
               trim.put(packUV(width - 1, height - 2), topRight);
            } else if (width >= 2) {
               trim.put(packUV(0, height - 1), topLeft);
               trim.put(packUV(width - 1, height - 1), topRight);
            }
         }
         case "pointed_arch" -> {
            if (width >= 3 && height >= 3) {
               int rows = Math.min(height - 1, (width - 1) / 2);
               for (int r = 0; r < rows; r++) {
                  int v = height - 1 - r;
                  int shoulder = rows - 1 - r;
                  for (int u = 0; u < shoulder; u++) {
                     trim.put(packUV(u, v), full);
                     trim.put(packUV(width - 1 - u, v), full);
                  }
                  trim.put(packUV(shoulder, v), topLeft);
                  trim.put(packUV(width - 1 - shoulder, v), topRight);
               }
            } else if (width >= 2) {
               trim.put(packUV(0, height - 1), topLeft);
               trim.put(packUV(width - 1, height - 1), topRight);
            }
         }
         case "round" -> {
            if (width >= 4 && height >= 4) {
               trim.put(packUV(0, height - 1), full);
               trim.put(packUV(width - 1, height - 1), full);
               trim.put(packUV(0, 0), full);
               trim.put(packUV(width - 1, 0), full);
               trim.put(packUV(1, height - 1), topLeft);
               trim.put(packUV(0, height - 2), topLeft);
               trim.put(packUV(width - 2, height - 1), topRight);
               trim.put(packUV(width - 1, height - 2), topRight);
               trim.put(packUV(1, 0), botLeft);
               trim.put(packUV(0, 1), botLeft);
               trim.put(packUV(width - 2, 0), botRight);
               trim.put(packUV(width - 1, 1), botRight);
            } else {
               trim.put(packUV(0, height - 1), topLeft);
               trim.put(packUV(width - 1, height - 1), topRight);
               trim.put(packUV(0, 0), botLeft);
               trim.put(packUV(width - 1, 0), botRight);
            }
         }
         default -> {
         }
      }

      return trim;
   }

   private static BlockState sealedGlassState(BlockState glass) {
      String fullId = GlazingCheck.toFullGlassId(glass);
      if (fullId == null) {
         return glass;
      }
      Identifier ident = Identifier.tryParse(fullId);
      if (ident == null) {
         return glass;
      }
      Block b = BuiltInRegistries.BLOCK.getOptional(ident).orElse(null);
      return b == null ? glass : b.defaultBlockState();
   }

   private static CommandPlanner.Target stairTarget(BlockState stair, Direction facing, Half half) {
      BlockState s = stair.getBlock().defaultBlockState()
         .setValue(StairBlock.FACING, facing)
         .setValue(StairBlock.HALF, half);
      return new CommandPlanner.Target(s, STAIR_PROPS);
   }

   private static CommandPlanner.Target sillTarget(BlockState sill, Direction outward) {
      Block b = sill.getBlock();
      if (b instanceof TrapDoorBlock) {
         return new CommandPlanner.Target(
            b.defaultBlockState()
               .setValue(TrapDoorBlock.FACING, outward)
               .setValue(TrapDoorBlock.HALF, Half.TOP)
               .setValue(TrapDoorBlock.OPEN, false),
            TRAPDOOR_PROPS
         );
      }
      if (b instanceof SlabBlock) {
         return new CommandPlanner.Target(b.defaultBlockState().setValue(SlabBlock.TYPE, SlabType.TOP), SLAB_PROPS);
      }
      if (b instanceof StairBlock) {
         return new CommandPlanner.Target(
            b.defaultBlockState().setValue(StairBlock.FACING, outward.getOpposite()).setValue(StairBlock.HALF, Half.TOP),
            STAIR_PROPS
         );
      }
      return new CommandPlanner.Target(sill, Set.of());
   }

   private static BlockPos cell(BlockPos base, Direction right, Direction outward, int u, int v, int depthOffset) {
      return base.relative(right, u).above(v).relative(outward, depthOffset);
   }

   private static long packUV(int u, int v) {
      return ((long)u << 32) ^ (v & 0xFFFFFFFFL);
   }
}
