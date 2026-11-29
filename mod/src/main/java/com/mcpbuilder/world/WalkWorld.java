package com.mcpbuilder.world;

import com.mcpbuilder.walk.Walker;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.block.BaseFireBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CampfireBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Copies a box of the world, optionally with planned blocks laid over it, into plain collision data.
 * The copy is taken on the client thread; the walker can then run anywhere.
 */
public final class WalkWorld implements Walker.Grid {
   private final Walker.Bounds area;
   private final Walker.Cell[] cells;
   private final int sizeX;
   private final int sizeZ;

   private WalkWorld(Walker.Bounds area) {
      this.area = area;
      this.sizeX = area.maxX() - area.minX() + 1;
      this.sizeZ = area.maxZ() - area.minZ() + 1;
      this.cells = new Walker.Cell[this.sizeX * this.sizeZ * (area.maxY() - area.minY() + 1)];
   }

   public static WalkWorld capture(WorldView world, Map<BlockPos, BlockState> overlay, Walker.Bounds area) {
      WalkWorld result = new WalkWorld(area);
      AutoConnector.VirtualLevelReader reader = new AutoConnector.VirtualLevelReader(world, overlay);
      Map<BlockState, Walker.Cell> cache = new HashMap<>();
      BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
      int i = 0;

      for (int y = area.minY(); y <= area.maxY(); y++) {
         for (int z = area.minZ(); z <= area.maxZ(); z++) {
            for (int x = area.minX(); x <= area.maxX(); x++) {
               pos.set(x, y, z);
               if (!overlay.containsKey(pos) && !world.isLoaded(pos)) {
                  result.cells[i++] = Walker.Cell.UNLOADED;
                  continue;
               }

               BlockState state = reader.getBlockState(pos);
               Walker.Cell cell = cache.get(state);
               if (cell == null) {
                  cell = cell(state, reader, pos);
                  // Shapes of a few blocks depend on where they stand; those are not shared.
                  if (!state.hasOffsetFunction() && !state.is(Blocks.SCAFFOLDING)) {
                     cache.put(state, cell);
                  }
               }

               result.cells[i++] = cell;
            }
         }
      }

      return result;
   }

   @Override
   public Walker.Cell cell(int x, int y, int z) {
      if (x < this.area.minX() || x > this.area.maxX() || z < this.area.minZ() || z > this.area.maxZ()) {
         return Walker.Cell.UNLOADED;
      }

      if (y < this.area.minY() || y > this.area.maxY()) {
         return Walker.Cell.AIR;
      }

      return this.cells[((y - this.area.minY()) * this.sizeZ + (z - this.area.minZ())) * this.sizeX + (x - this.area.minX())];
   }

   /** Collision boxes as the player meets them: hand-operated doors and fence gates count as open. */
   public static double[][] boxes(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      if (opensByHand(state)) {
         return new double[0][];
      }

      VoxelShape shape = state.getCollisionShape(reader, pos);
      List<AABB> aabbs = shape.toAabbs();
      double[][] boxes = new double[aabbs.size()][];

      for (int i = 0; i < boxes.length; i++) {
         AABB b = aabbs.get(i);
         boxes[i] = new double[]{b.minX, b.minY, b.minZ, b.maxX, b.maxY, b.maxZ};
      }

      return boxes;
   }

   private static boolean opensByHand(BlockState state) {
      Block block = state.getBlock();
      return block instanceof FenceGateBlock || block instanceof DoorBlock door && door.type().canOpenByHand();
   }

   private static Walker.Cell cell(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      boolean lava = state.getFluidState().is(FluidTags.LAVA);
      boolean hazard = lava
         || state.getBlock() instanceof BaseFireBlock
         || state.getBlock() instanceof CampfireBlock && state.getValue(CampfireBlock.LIT)
         || state.is(Blocks.MAGMA_BLOCK)
         || state.is(Blocks.CACTUS)
         || state.is(Blocks.SWEET_BERRY_BUSH)
         || state.is(Blocks.WITHER_ROSE)
         || state.is(Blocks.POWDER_SNOW);
      return new Walker.Cell(
         boxes(state, reader, pos),
         state.is(BlockTags.CLIMBABLE),
         state.getFluidState().is(FluidTags.WATER),
         hazard,
         true,
         BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString()
      );
   }
}
