package com.mcpbuilder.live;

import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.WorldView;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.BaseFireBlock;
import net.minecraft.world.level.block.BasePressurePlateBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.ButtonBlock;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.LeverBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.SpongeBlock;
import net.minecraft.world.level.block.StainedGlassBlock;
import net.minecraft.world.level.block.TntBlock;
import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.piston.PistonBaseBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;

/** Which blocks {@link CinematicOrder} may move, and which make it leave a whole job alone. */
public final class CinematicBlocks {
   private CinematicBlocks() {
   }

   /**
    * Exactly these classes, not their subclasses: they inherit every reaction to placing, neighbours and updates from
    * Block, which has none. A slab only reacts when there is water in it.
    */
   public static boolean inert(BlockState state) {
      Class<?> type = state.getBlock().getClass();
      return !state.isAir() && !state.hasBlockEntity()
         && (type == Block.class || type == RotatedPillarBlock.class || type == TransparentBlock.class || type == StainedGlassBlock.class
            || type == SlabBlock.class && state.getFluidState().isEmpty());
   }

   /** Why the job is sent the ordinary way, or null when it may rise slowly. */
   public static String refusal(WorldView world, Map<BlockPos, CommandPlanner.Target> placed) {
      for (Map.Entry<BlockPos, CommandPlanner.Target> e : placed.entrySet()) {
         BlockState state = e.getValue().state();
         if (dependsOnTime(state)) {
            return state.typeHolder().getRegisteredName() + " moves or spreads by itself";
         }

         if (flows(world, e.getKey())) {
            return "there is water or lava at " + e.getKey().toShortString();
         }

         for (Direction side : Direction.values()) {
            BlockPos beside = e.getKey().relative(side);
            if (!placed.containsKey(beside) && flows(world, beside)) {
               return "there is water or lava at " + beside.toShortString();
            }
         }
      }

      return null;
   }

   private static boolean flows(WorldView world, BlockPos pos) {
      return world.isLoaded(pos) && !world.get(pos).getFluidState().isEmpty();
   }

   /** With these, what stands in the end can depend on how much time passes between two commands. */
   private static boolean dependsOnTime(BlockState state) {
      Block block = state.getBlock();
      if (!state.getFluidState().isEmpty() || block instanceof FallingBlock || block instanceof PistonBaseBlock
         || block instanceof BaseFireBlock || block instanceof SpongeBlock || block instanceof TntBlock) {
         return true;
      }

      boolean atRest = (block instanceof ButtonBlock || block instanceof LeverBlock || block instanceof BasePressurePlateBlock)
         && !(state.hasProperty(BlockStateProperties.POWERED) && state.getValue(BlockStateProperties.POWERED));
      return state.isSignalSource() && !atRest;
   }
}
