package com.mcpbuilder.world;

import java.util.LinkedHashMap;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

/** Which block ends up where when a box is moved or copied, also when the two places overlap. */
public final class RegionMove {
   private RegionMove() {
   }

   /**
    * @param changed  what each affected position will be
    * @param previous what those positions are now, for undo
    */
   public record Plan(Map<BlockPos, BlockState> changed, Map<BlockPos, BlockState> previous) {
   }

   public static Plan plan(WorldView world, BlockPos low, BlockPos high, BlockPos offset, boolean move) {
      // Everything is read before anything is decided, so an overlapping destination cannot feed on itself.
      Map<BlockPos, BlockState> target = new LinkedHashMap<>();
      if (move) {
         for (BlockPos p : BlockPos.betweenClosed(low, high)) {
            target.put(p.immutable(), Blocks.AIR.defaultBlockState());
         }
      }

      for (BlockPos p : BlockPos.betweenClosed(low, high)) {
         target.put(p.offset(offset), world.get(p));
      }

      Map<BlockPos, BlockState> changed = new LinkedHashMap<>();
      Map<BlockPos, BlockState> previous = new LinkedHashMap<>();
      target.forEach((pos, state) -> {
         BlockState now = world.get(pos);
         // Two chests can look alike and hold different things.
         if (now != state || state.hasBlockEntity()) {
            changed.put(pos, state);
            previous.put(pos, now);
         }
      });
      return new Plan(changed, previous);
   }
}
