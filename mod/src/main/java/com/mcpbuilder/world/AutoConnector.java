package com.mcpbuilder.world;

import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;
import java.util.Set;
import java.util.Map.Entry;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.RegistryAccess;
import net.minecraft.util.RandomSource;
import net.minecraft.world.attribute.EnvironmentAttributeReader;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.flag.FeatureFlagSet;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeManager;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.lighting.LevelLightEngine;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.minecraft.world.ticks.BlackholeTickAccess;
import net.minecraft.world.ticks.LevelTickAccess;
import net.minecraft.world.ticks.ScheduledTick;
import net.minecraft.world.ticks.TickPriority;

/**
 * Computes neighbour-dependent block state properties (fence/wall/pane connections,
 * stair corner shapes, and fence gate in_wall flags) against both existing world
 * blocks and planned blocks before /setblock or /fill commands are emitted.
 */
public final class AutoConnector {
   private static final Set<String> CROSS_PROPS = Set.of("north", "south", "east", "west");
   private static final Set<String> WALL_PROPS = Set.of("north", "south", "east", "west", "up");
   private static final Set<String> STAIR_PROPS = Set.of("shape");
   private static final Set<String> GATE_PROPS = Set.of("in_wall");
   public static final ScheduledTickAccess NOOP_TICKS = new NoopScheduledTickAccess();

   private AutoConnector() {
   }

   /**
    * Recomputes connectable blocks until nothing changes any more.
    *
    * <p>Planned blocks are always computed. With updateExistingNeighbors, existing world blocks next to a
    * real change are recomputed too, and so is whatever depends on them (a wall under a changed wall).
    * Only connection properties change; no existing block is ever replaced by another block.
    */
   public static void resolve(WorldView world, Map<BlockPos, CommandPlanner.Target> filtered, boolean updateExistingNeighbors) {
      if (filtered.isEmpty()) {
         return;
      }

      Map<BlockPos, CommandPlanner.Target> planned = new HashMap<>(filtered);
      Map<BlockPos, BlockState> overlay = new HashMap<>(filtered.size() * 2);
      for (Entry<BlockPos, CommandPlanner.Target> e : planned.entrySet()) {
         overlay.put(e.getKey(), e.getValue().state());
      }

      VirtualLevelReader reader = new VirtualLevelReader(world, overlay);
      RandomSource rand = RandomSource.create(0L);

      // Highest first: a wall needs the final state of the wall above it.
      PriorityQueue<BlockPos> queue = new PriorityQueue<>(
         Comparator.<BlockPos>comparingInt(BlockPos::getY).reversed()
            .thenComparingInt(BlockPos::getZ)
            .thenComparingInt(BlockPos::getX)
      );
      Set<BlockPos> queued = new HashSet<>();
      Set<BlockPos> touched = new LinkedHashSet<>();

      for (BlockPos pos : filtered.keySet()) {
         if (isConnectable(planned.get(pos).state().getBlock()) && queued.add(pos)) {
            queue.add(pos);
         }
      }

      if (updateExistingNeighbors) {
         for (BlockPos pos : filtered.keySet()) {
            if (world.get(pos) != planned.get(pos).state()) {
               enqueueExisting(world, reader, planned, pos, queue, queued);
            }
         }
      }

      // Connection states settle in a few passes; the budget only guards against a cycle.
      long budget = 16L * (queue.size() + filtered.size()) + 4096L;

      while (!queue.isEmpty() && budget-- > 0) {
         BlockPos pos = queue.poll();
         queued.remove(pos);
         CommandPlanner.Target target = planned.get(pos);
         BlockState before = reader.getBlockState(pos);
         if (!isConnectable(before.getBlock())) {
            continue;
         }

         BlockState after = recompute(
            reader, pos, before, target == null ? null : target.state(), target == null ? null : target.explicit(), rand
         );
         if (target == null) {
            touched.add(pos);
         }

         if (after == before) {
            continue;
         }

         overlay.put(pos, after);

         for (Direction dir : Direction.values()) {
            BlockPos next = pos.relative(dir);
            boolean isPlanned = planned.containsKey(next);
            if ((isPlanned || updateExistingNeighbors && world.isLoaded(next))
               && isConnectable(reader.getBlockState(next).getBlock())
               && queued.add(next)) {
               queue.add(next);
            }
         }
      }

      for (Entry<BlockPos, CommandPlanner.Target> e : planned.entrySet()) {
         CommandPlanner.Target target = e.getValue();
         Block block = target.state().getBlock();
         if (!isConnectable(block)) {
            continue;
         }

         Set<String> nextExplicit = null;
         if (target.explicit() != null) {
            nextExplicit = new HashSet<>(target.explicit());
            nextExplicit.addAll(autoProps(block));
         }

         filtered.put(e.getKey(), new CommandPlanner.Target(overlay.get(e.getKey()), nextExplicit));
      }

      for (BlockPos pos : touched) {
         BlockState updated = reader.getBlockState(pos);
         if (updated != world.get(pos)) {
            filtered.put(pos, new CommandPlanner.Target(updated, null));
         }
      }
   }

   private static void enqueueExisting(
      WorldView world, VirtualLevelReader reader, Map<BlockPos, CommandPlanner.Target> planned, BlockPos changed,
      PriorityQueue<BlockPos> queue, Set<BlockPos> queued
   ) {
      for (Direction dir : Direction.values()) {
         BlockPos next = changed.relative(dir);
         if (!planned.containsKey(next)
            && world.isLoaded(next)
            && isConnectable(reader.getBlockState(next).getBlock())
            && queued.add(next)) {
            queue.add(next);
         }
      }
   }

   /** The world with planned blocks laid over it. */
   public static VirtualLevelReader reader(WorldView world, Map<BlockPos, BlockState> overlay) {
      return new VirtualLevelReader(world, overlay);
   }

   public static boolean isConnectable(Block block) {
      return block instanceof FenceBlock
         || block instanceof WallBlock
         || block instanceof IronBarsBlock
         || block instanceof StairBlock
         || block instanceof FenceGateBlock;
   }

   private static Set<String> autoProps(Block block) {
      if (block instanceof WallBlock) {
         return WALL_PROPS;
      } else if (block instanceof StairBlock) {
         return STAIR_PROPS;
      } else if (block instanceof FenceGateBlock) {
         return GATE_PROPS;
      } else if (block instanceof FenceBlock || block instanceof IronBarsBlock) {
         return CROSS_PROPS;
      } else {
         return Set.of();
      }
   }

   private static BlockState recompute(
      VirtualLevelReader reader, BlockPos pos, BlockState state, BlockState authored, Set<String> explicit, RandomSource rand
   ) {
      Block block = state.getBlock();
      if (!isConnectable(block)) {
         return state;
      }

      BlockState current = state;
      if (block instanceof FenceBlock || block instanceof IronBarsBlock) {
         for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockPos nPos = pos.relative(dir);
            current = current.updateShape(reader, NOOP_TICKS, pos, dir, nPos, reader.getBlockState(nPos), rand);
         }
      } else if (block instanceof WallBlock) {
         for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockPos nPos = pos.relative(dir);
            current = current.updateShape(reader, NOOP_TICKS, pos, dir, nPos, reader.getBlockState(nPos), rand);
         }
         BlockPos upPos = pos.above();
         current = current.updateShape(reader, NOOP_TICKS, pos, Direction.UP, upPos, reader.getBlockState(upPos), rand);
      } else if (block instanceof StairBlock) {
         BlockPos nPos = pos.north();
         current = current.updateShape(reader, NOOP_TICKS, pos, Direction.NORTH, nPos, reader.getBlockState(nPos), rand);
      } else if (block instanceof FenceGateBlock && current.hasProperty(FenceGateBlock.FACING)) {
         Direction facing = current.getValue(FenceGateBlock.FACING);
         for (Direction side : new Direction[]{facing.getClockWise(), facing.getCounterClockWise()}) {
            BlockPos nPos = pos.relative(side);
            current = current.updateShape(reader, NOOP_TICKS, pos, side, nPos, reader.getBlockState(nPos), rand);
         }
      }

      if (authored != null && explicit != null && !explicit.isEmpty()) {
         for (Property<?> p : authored.getProperties()) {
            if (explicit.contains(p.getName())) {
               current = copyProp(authored, current, p);
            }
         }
      }

      return current;
   }

   private static <T extends Comparable<T>> BlockState copyProp(BlockState from, BlockState to, Property<T> prop) {
      return to.hasProperty(prop) ? to.setValue(prop, from.getValue(prop)) : to;
   }

   public static final class VirtualLevelReader implements LevelReader {
      private final WorldView world;
      private final Level delegate;
      private final Map<BlockPos, BlockState> overlay;

      VirtualLevelReader(WorldView world, Map<BlockPos, BlockState> overlay) {
         this.world = world;
         this.delegate = world.level();
         this.overlay = overlay;
      }

      @Override
      public BlockState getBlockState(BlockPos pos) {
         BlockState s = this.overlay.get(pos);
         if (s != null) {
            return s;
         }
         return this.world.isLoaded(pos) ? this.world.get(pos) : Blocks.AIR.defaultBlockState();
      }

      @Override
      public FluidState getFluidState(BlockPos pos) {
         return this.getBlockState(pos).getFluidState();
      }

      @Override
      public BlockEntity getBlockEntity(BlockPos pos) {
         return this.delegate == null ? null : this.delegate.getBlockEntity(pos);
      }

      @Override
      public int getHeight() {
         return this.delegate == null ? 384 : this.delegate.getHeight();
      }

      @Override
      public int getMinY() {
         return this.delegate == null ? -64 : this.delegate.getMinY();
      }

      @Override
      public ChunkAccess getChunk(int x, int z, ChunkStatus status, boolean create) {
         return this.delegate.getChunk(x, z, status, create);
      }

      @Override
      public boolean hasChunk(int x, int z) {
         return this.delegate.hasChunk(x, z);
      }

      @Override
      public int getHeight(Heightmap.Types type, int x, int z) {
         return this.delegate.getHeight(type, x, z);
      }

      @Override
      public int getSkyDarken() {
         return this.delegate.getSkyDarken();
      }

      @Override
      public BiomeManager getBiomeManager() {
         return this.delegate.getBiomeManager();
      }

      @Override
      public Holder<Biome> getUncachedNoiseBiome(int x, int y, int z) {
         return this.delegate.getUncachedNoiseBiome(x, y, z);
      }

      @Override
      public boolean isClientSide() {
         return this.delegate.isClientSide();
      }

      @Override
      public int getSeaLevel() {
         return this.delegate.getSeaLevel();
      }

      @Override
      public DimensionType dimensionType() {
         return this.delegate.dimensionType();
      }

      @Override
      public RegistryAccess registryAccess() {
         return this.delegate.registryAccess();
      }

      @Override
      public FeatureFlagSet enabledFeatures() {
         return this.delegate.enabledFeatures();
      }

      @Override
      public EnvironmentAttributeReader environmentAttributes() {
         return this.delegate.environmentAttributes();
      }

      @Override
      public LevelLightEngine getLightEngine() {
         return this.delegate.getLightEngine();
      }

      @Override
      public WorldBorder getWorldBorder() {
         return this.delegate.getWorldBorder();
      }

      @Override
      public BlockGetter getChunkForCollisions(int x, int z) {
         return this;
      }

      @Override
      public List<VoxelShape> getEntityCollisions(Entity entity, AABB box) {
         return this.delegate.getEntityCollisions(entity, box);
      }
   }

   private static final class NoopScheduledTickAccess implements ScheduledTickAccess {
      @Override
      public <T> ScheduledTick<T> createTick(BlockPos pos, T type, int delay, TickPriority priority) {
         return new ScheduledTick<>(type, pos, 0L, priority, 0L);
      }

      @Override
      public <T> ScheduledTick<T> createTick(BlockPos pos, T type, int delay) {
         return ScheduledTick.probe(type, pos);
      }

      @Override
      public LevelTickAccess<Block> getBlockTicks() {
         return BlackholeTickAccess.emptyLevelList();
      }

      @Override
      public LevelTickAccess<Fluid> getFluidTicks() {
         return BlackholeTickAccess.emptyLevelList();
      }
   }
}
