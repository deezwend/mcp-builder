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

   /** An entity a player cannot walk through (a boat, a shulker): its box becomes part of the cells it touches. */
   public void addSolid(AABB box, String name) {
      for (int y = (int)Math.floor(box.minY); y < box.maxY && y <= this.area.maxY(); y++) {
         for (int z = (int)Math.floor(box.minZ); z < box.maxZ && z <= this.area.maxZ(); z++) {
            for (int x = (int)Math.floor(box.minX); x < box.maxX && x <= this.area.maxX(); x++) {
               if (x < this.area.minX() || y < this.area.minY() || z < this.area.minZ()) {
                  continue;
               }

               int i = ((y - this.area.minY()) * this.sizeZ + (z - this.area.minZ())) * this.sizeX + (x - this.area.minX());
               Walker.Cell old = this.cells[i];
               double[][] boxes = java.util.Arrays.copyOf(old.boxes(), old.boxes().length + 1);
               boxes[boxes.length - 1] = new double[]{
                  Math.max(0, box.minX - x), Math.max(0, box.minY - y), Math.max(0, box.minZ - z),
                  Math.min(1, box.maxX - x), Math.min(1, box.maxY - y), Math.min(1, box.maxZ - z)
               };
               this.cells[i] = new Walker.Cell(boxes, old.climbable(), old.water(), old.hazard(), old.loaded(), name);
            }
         }
      }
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

      return aabbs(state.getCollisionShape(reader, pos));
   }

   private static double[][] aabbs(VoxelShape shape) {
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
      String name = BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString();
      double[][] boxes;
      if (state.getBlock() instanceof DoorBlock && opensByHand(state)) {
         // A door on the way is opened, and then its leaf stands somewhere: across the passage if it was placed
         // sideways. Treating it as air would call that walkable.
         boxes = aabbs(state.setValue(DoorBlock.OPEN, true).getCollisionShape(reader, pos));
         name += " (opened; if it stands across the way, its facing is wrong)";
      } else {
         boxes = boxes(state, reader, pos);
      }

      return new Walker.Cell(
         boxes,
         state.is(BlockTags.CLIMBABLE),
         state.getFluidState().is(FluidTags.WATER),
         hazard,
         true,
         name
      );
   }
}
