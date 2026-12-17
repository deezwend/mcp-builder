package com.mcpbuilder.world;

import com.mcpbuilder.walk.StraightWalk;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.block.BaseFireBlock;
import net.minecraft.world.level.block.BasePressurePlateBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CampfireBlock;
import net.minecraft.world.level.block.EndGatewayBlock;
import net.minecraft.world.level.block.EndPortalBlock;
import net.minecraft.world.level.block.NetherPortalBlock;
import net.minecraft.world.level.block.SculkSensorBlock;
import net.minecraft.world.level.block.SculkShriekerBlock;
import net.minecraft.world.level.block.TripWireBlock;
import net.minecraft.world.level.block.TurtleEggBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;

/**
 * Real collision boxes and traversal risks of a world, read on demand. Unlike {@link WalkWorld} nothing is assumed
 * open: a closed door is a wall. Reads the backing world, so it belongs on the client thread.
 */
public final class TraversalGrid implements StraightWalk.Grid {
   private final WorldView world;
   private final AutoConnector.VirtualLevelReader reader;

   public TraversalGrid(WorldView world) {
      this.world = world;
      this.reader = new AutoConnector.VirtualLevelReader(world, Map.of());
   }

   @Override
   public StraightWalk.Cell cell(int x, int y, int z) {
      BlockPos pos = new BlockPos(x, y, z);
      if (!this.world.isLoaded(pos)) {
         // Above and below the world there is nothing to stand on; an unloaded chunk could hold anything.
         var level = this.world.level();
         return level != null && level.isOutsideBuildHeight(y) ? StraightWalk.Cell.AIR : StraightWalk.Cell.UNLOADED;
      }

      BlockState state = this.world.get(pos);
      if (state.isAir()) {
         return StraightWalk.Cell.AIR;
      }

      List<AABB> aabbs = state.getCollisionShape(this.reader, pos).toAabbs();
      double[][] boxes = new double[aabbs.size()][];
      for (int i = 0; i < boxes.length; i++) {
         AABB b = aabbs.get(i);
         boxes[i] = new double[]{b.minX, b.minY, b.minZ, b.maxX, b.maxY, b.maxZ};
      }

      return new StraightWalk.Cell(boxes, risk(state), BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString());
   }

   public static StraightWalk.Risk risk(BlockState state) {
      Block block = state.getBlock();
      if (state.getFluidState().getType().isSame(Fluids.LAVA)
         || state.getFluidState().is(FluidTags.LAVA)
         || state.is(Blocks.LAVA_CAULDRON)
         || block instanceof BaseFireBlock
         || block instanceof CampfireBlock && state.getValue(CampfireBlock.LIT)
         || state.is(Blocks.MAGMA_BLOCK)
         || state.is(Blocks.CACTUS)
         || state.is(Blocks.SWEET_BERRY_BUSH)
         || state.is(Blocks.WITHER_ROSE)
         || state.is(Blocks.POWDER_SNOW)
         || state.is(Blocks.COBWEB)) {
         return StraightWalk.Risk.HAZARD;
      }

      // Walking onto these does something to the world or sends the player elsewhere.
      if (block instanceof BasePressurePlateBlock || block instanceof TripWireBlock || block instanceof TurtleEggBlock
         || block instanceof NetherPortalBlock || block instanceof EndPortalBlock || block instanceof EndGatewayBlock
         || block instanceof SculkSensorBlock || block instanceof SculkShriekerBlock) {
         return StraightWalk.Risk.TRIGGER;
      }

      if (!state.getFluidState().isEmpty()) {
         return StraightWalk.Risk.FLUID;
      }

      return block.getFriction() > 0.7F ? StraightWalk.Risk.SLIPPERY : StraightWalk.Risk.NONE;
   }
}
