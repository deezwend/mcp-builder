package com.mcpbuilder.world;

import java.util.ArrayList;
import java.util.List;
import java.util.function.ToIntFunction;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.LanternBlock;
import net.minecraft.world.level.block.TorchBlock;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Where monsters could actually appear, and how many lamps are in sight.
 *
 * <p>In the overworld the game spawns monsters only where block light is 0
 * (dimension type: monster_spawn_block_light_limit = 0), so that is the only thing safety needs.
 * Everything brighter is a matter of taste.
 */
public final class LightSurvey {
   public record Result(int floorCells, int coveredFloorCells, List<BlockPos> darkRoofed, List<BlockPos> darkOpen, int visibleLamps) {
   }

   private LightSurvey() {
   }

   /**
    * @param blockLight the light from blocks at a position
    * @param skyLight   the light from the sky; below 15 means something is overhead
    */
   public static Result survey(
      WorldView world, BlockPos from, BlockPos to, ToIntFunction<BlockPos> blockLight, ToIntFunction<BlockPos> skyLight
   ) {
      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, java.util.Map.of());
      List<BlockPos> darkRoofed = new ArrayList<>();
      List<BlockPos> darkOpen = new ArrayList<>();
      int floor = 0;
      int covered = 0;
      int lamps = 0;

      for (BlockPos cursor : BlockPos.betweenClosed(from, to)) {
         if (!world.isLoaded(cursor)) {
            continue;
         }

         BlockState state = world.get(cursor);
         if (state.getBlock() instanceof LanternBlock || state.getBlock() instanceof TorchBlock) {
            lamps++;
         }

         if (!standable(reader, cursor, state)) {
            continue;
         }

         floor++;
         boolean roofed = skyLight.applyAsInt(cursor) < 15;
         if (roofed) {
            covered++;
         }

         if (blockLight.applyAsInt(cursor) == 0) {
            (roofed ? darkRoofed : darkOpen).add(cursor.immutable());
         }
      }

      return new Result(floor, covered, darkRoofed, darkOpen, lamps);
   }

   /** Two free cells over a block with a complete top face. */
   private static boolean standable(AutoConnector.VirtualLevelReader reader, BlockPos pos, BlockState state) {
      if (!free(reader, pos, state)) {
         return false;
      }

      BlockPos above = pos.above();
      if (!free(reader, above, reader.getBlockState(above))) {
         return false;
      }

      BlockPos below = pos.below();
      BlockState ground = reader.getBlockState(below);
      return ground.isFaceSturdy(reader, below, Direction.UP) && ground.isCollisionShapeFullBlock(reader, below);
   }

   private static boolean free(AutoConnector.VirtualLevelReader reader, BlockPos pos, BlockState state) {
      return state.getFluidState().isEmpty() && state.getCollisionShape(reader, pos).isEmpty();
   }
}
