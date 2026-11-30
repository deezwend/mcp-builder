package com.mcpbuilder.world;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BedPart;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;

/** Blocks that come in two cells: doors and tall plants (lower, upper) and beds (foot, head). */
final class Parts {
   private Parts() {
   }

   /** Where the other half of this block belongs, or null for a block that has none. */
   static BlockPos partnerPos(BlockPos pos, BlockState state) {
      if (state.hasProperty(BlockStateProperties.DOUBLE_BLOCK_HALF)) {
         return state.getValue(BlockStateProperties.DOUBLE_BLOCK_HALF) == DoubleBlockHalf.LOWER ? pos.above() : pos.below();
      }

      if (state.hasProperty(BlockStateProperties.BED_PART) && state.hasProperty(BlockStateProperties.HORIZONTAL_FACING)) {
         Direction facing = state.getValue(BlockStateProperties.HORIZONTAL_FACING);
         return state.getValue(BlockStateProperties.BED_PART) == BedPart.FOOT ? pos.relative(facing) : pos.relative(facing.getOpposite());
      }

      return null;
   }

   /** Is other the missing half of state: the same block, the other part. */
   static boolean matches(BlockState state, BlockState other) {
      if (other.getBlock() != state.getBlock()) {
         return false;
      }

      if (state.hasProperty(BlockStateProperties.DOUBLE_BLOCK_HALF)) {
         return other.getValue(BlockStateProperties.DOUBLE_BLOCK_HALF) != state.getValue(BlockStateProperties.DOUBLE_BLOCK_HALF);
      }

      return state.hasProperty(BlockStateProperties.BED_PART)
         && other.getValue(BlockStateProperties.BED_PART) != state.getValue(BlockStateProperties.BED_PART);
   }
}
