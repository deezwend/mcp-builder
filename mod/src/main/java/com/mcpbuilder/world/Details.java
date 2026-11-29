package com.mcpbuilder.world;

import com.mcpbuilder.mcp.ToolException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;

/**
 * Trapdoor decorations described by what they are for. facing, half and open are worked out here.
 *
 * <p>An open trapdoor is a thin upright panel on the side of its cell opposite to its facing, so a panel
 * that should lie against a block faces away from that block.
 */
public final class Details {
   public static final List<String> KINDS = List.of("window_shutters", "planter_edge", "tabletop", "cornice", "apron", "window_sill");
   private static final Set<String> AUTHORED = Set.of("facing", "half", "open");

   private Details() {
   }

   /**
    * @param kind    one of {@link #KINDS}
    * @param from    one corner of the thing being decorated: the window, soil bed, table or wall run
    * @param to      the opposite corner
    * @param outward for wall decorations, the direction the outside of the wall faces
    * @param trapdoor any trapdoor state; only its block is used
    */
   public static Map<BlockPos, CommandPlanner.Target> plan(String kind, BlockPos from, BlockPos to, Direction outward, BlockState trapdoor) {
      if (!(trapdoor.getBlock() instanceof TrapDoorBlock)) {
         throw new ToolException("'block' must be a trapdoor, e.g. minecraft:spruce_trapdoor");
      }

      int x0 = Math.min(from.getX(), to.getX());
      int x1 = Math.max(from.getX(), to.getX());
      int y0 = Math.min(from.getY(), to.getY());
      int y1 = Math.max(from.getY(), to.getY());
      int z0 = Math.min(from.getZ(), to.getZ());
      int z1 = Math.max(from.getZ(), to.getZ());
      if ((long)(x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) > 4096) {
         throw new ToolException("A decoration covers at most 4096 blocks");
      }

      Map<BlockPos, CommandPlanner.Target> out = new LinkedHashMap<>();
      switch (kind) {
         case "tabletop" -> {
            for (BlockPos pos : BlockPos.betweenClosed(x0, y0, z0, x1, y1, z1)) {
               out.put(pos.immutable(), panel(trapdoor, Direction.NORTH, Half.TOP, false));
            }
         }
         case "planter_edge" -> {
            // A ring around the bed; each panel lies against the soil and so faces away from it.
            for (int y = y0; y <= y1; y++) {
               for (int x = x0; x <= x1; x++) {
                  out.put(new BlockPos(x, y, z0 - 1), panel(trapdoor, Direction.NORTH, Half.BOTTOM, true));
                  out.put(new BlockPos(x, y, z1 + 1), panel(trapdoor, Direction.SOUTH, Half.BOTTOM, true));
               }

               for (int z = z0; z <= z1; z++) {
                  out.put(new BlockPos(x0 - 1, y, z), panel(trapdoor, Direction.WEST, Half.BOTTOM, true));
                  out.put(new BlockPos(x1 + 1, y, z), panel(trapdoor, Direction.EAST, Half.BOTTOM, true));
               }
            }
         }
         default -> {
            if (outward == null || !outward.getAxis().isHorizontal()) {
               throw new ToolException("'" + kind + "' needs 'facing': the direction the outside of the wall faces");
            }

            Direction.Axis across = outward.getClockWise().getAxis();
            if (across == Direction.Axis.X ? z0 != z1 : x0 != x1) {
               throw new ToolException("from/to must lie flat in the wall: one block thick along " + outward.getAxis().getName());
            }

            switch (kind) {
               case "window_shutters" -> {
                  // One cell out from the wall, just left and right of the window opening.
                  Direction side = outward.getClockWise();
                  for (int y = y0; y <= y1; y++) {
                     BlockPos low = new BlockPos(x0, y, z0).relative(outward);
                     BlockPos high = new BlockPos(x1, y, z1).relative(outward);
                     Direction positive = Direction.fromAxisAndDirection(side.getAxis(), Direction.AxisDirection.POSITIVE);
                     out.put(low.relative(positive.getOpposite()), panel(trapdoor, outward, Half.BOTTOM, true));
                     out.put(high.relative(positive), panel(trapdoor, outward, Half.BOTTOM, true));
                  }
               }
               case "cornice", "window_sill" -> {
                  // A thin ledge flush with the top of its cell; a sill sits one below the window.
                  int y = kind.equals("window_sill") ? y0 - 1 : y1;
                  for (BlockPos pos : BlockPos.betweenClosed(x0, y, z0, x1, y, z1)) {
                     out.put(pos.immutable().relative(outward), panel(trapdoor, outward, Half.TOP, false));
                  }
               }
               case "apron" -> {
                  // Upright boards lying flat against the wall.
                  for (BlockPos pos : BlockPos.betweenClosed(x0, y0, z0, x1, y1, z1)) {
                     out.put(pos.immutable().relative(outward), panel(trapdoor, outward, Half.BOTTOM, true));
                  }
               }
               default -> throw new ToolException("Unknown decoration '" + kind + "'. Use one of " + KINDS);
            }
         }
      }

      return out;
   }

   private static CommandPlanner.Target panel(BlockState base, Direction facing, Half half, boolean open) {
      BlockState state = base.getBlock()
         .defaultBlockState()
         .setValue(TrapDoorBlock.FACING, facing)
         .setValue(TrapDoorBlock.HALF, half)
         .setValue(TrapDoorBlock.OPEN, open);
      return new CommandPlanner.Target(state, AUTHORED);
   }
}
