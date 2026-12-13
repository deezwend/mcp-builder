package com.mcpbuilder.world;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;

/** The part of a world that planning needs. The game implements it with a Level; tests use a plain map. */
public interface WorldView {
   BlockState get(BlockPos pos);

   /** False for positions that are unloaded or outside the build height. */
   boolean isLoaded(BlockPos pos);

   /** The backing level, or null in offline tests. */
   default Level level() {
      return null;
   }

   static boolean loaded(Level level, BlockPos pos) {
      return level.isInWorldBounds(pos) && level.getChunkSource().getChunk(pos.getX() >> 4, pos.getZ() >> 4,
         net.minecraft.world.level.chunk.status.ChunkStatus.FULL, false) != null;
   }

   static WorldView of(Level level) {
      return new WorldView() {
         @Override
         public BlockState get(BlockPos pos) {
            return level.getBlockState(pos);
         }

         @Override
         public boolean isLoaded(BlockPos pos) {
            return loaded(level, pos);
         }

         @Override
         public Level level() {
            return level;
         }
      };
   }
}
