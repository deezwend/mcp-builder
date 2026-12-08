package com.mcpbuilder.world;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.material.Fluids;

/**
 * Fences, walls, bars and panes along a curve. The game never connects diagonally, so wherever two of them
 * touch only at a corner the line is broken; a block in one of the two cells beside both closes it.
 *
 * <p>Only runs are closed: two lone posts corner to corner (table legs, lamp posts) stay as they are. The
 * cell with something under it is preferred, then the inner one, so that a ring stays on its floor and
 * symmetric.
 */
public final class CornerRules {
   private static final int MAX_RUN = 4096;

   public record Fix(BlockPos pos, BlockState state) {
   }

   /** a and b touch only at a corner; corner is where a block would join them, or null when both cells are taken. */
   public record Gap(BlockPos a, BlockPos b, BlockPos corner) {
   }

   /** The thin blocks that touch each other, corners included, at one height. */
   private record Run(Set<BlockPos> cells, double x, double z) {
   }

   private CornerRules() {
   }

   public static List<Gap> find(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions) {
      List<Gap> gaps = new ArrayList<>();
      Set<BlockPos> done = new HashSet<>();

      for (BlockPos pos : positions) {
         if (done.contains(pos) || group(reader.getBlockState(pos)) == null) {
            continue;
         }

         Run run = run(reader, pos);
         done.addAll(run.cells());
         for (BlockPos a : run.cells()) {
            for (int dz : new int[]{1, -1}) {
               BlockPos b = a.offset(1, 0, dz);
               if (!broken(reader, run, a, b)) {
                  continue;
               }

               BlockPos corner = choose(reader, run, a, b, p -> reader.getBlockState(p).canBeReplaced());
               gaps.add(new Gap(a, b, corner));
            }
         }
      }

      return gaps;
   }

   /** Adds the missing corners of runs this build touches; runs somebody else built are left alone. */
   public static List<Fix> apply(
      WorldView world, Map<BlockPos, CommandPlanner.Target> filtered, Set<BlockPos> planned, Predicate<BlockPos> ownedByUs,
      Predicate<BlockState> mayReplace, Predicate<BlockPos> reserved
   ) {
      Map<BlockPos, BlockState> overlay = new HashMap<>();
      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         overlay.put(e.getKey(), e.getValue().state());
      }

      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, overlay);
      // From the bottom up: a corner added below is what the one above it then stands on.
      List<BlockPos> starts = new ArrayList<>(planned);
      starts.sort(Comparator.<BlockPos>comparingInt(p -> p.getY()).thenComparingInt(p -> p.getX()).thenComparingInt(p -> p.getZ()));

      List<Fix> fixes = new ArrayList<>();
      Set<BlockPos> done = new HashSet<>();
      Predicate<BlockPos> free = pos -> world.isLoaded(pos) && reader.getBlockState(pos).canBeReplaced() && !reserved.test(pos)
         && (planned.contains(pos) || mayReplace == null || mayReplace.test(world.get(pos)));

      for (BlockPos start : starts) {
         if (done.contains(start) || group(reader.getBlockState(start)) == null) {
            continue;
         }

         Run run = run(reader, start);
         done.addAll(run.cells());
         List<BlockPos> cells = new ArrayList<>(run.cells());
         cells.sort(Comparator.<BlockPos>comparingInt(p -> p.getX()).thenComparingInt(p -> p.getZ()));

         for (BlockPos a : cells) {
            for (int dz : new int[]{1, -1}) {
               BlockPos b = a.offset(1, 0, dz);
               if (!broken(reader, run, a, b) || !ofThisBuild(planned, ownedByUs, a, b)) {
                  continue;
               }

               BlockPos corner = choose(reader, run, a, b, free);
               if (corner == null) {
                  continue;
               }

               BlockState state = reader.getBlockState(a).getBlock().defaultBlockState();
               Set<String> explicit = new HashSet<>();
               if (state.hasProperty(BlockStateProperties.WATERLOGGED) && world.get(corner).getFluidState().isSourceOfType(Fluids.WATER)) {
                  state = state.setValue(BlockStateProperties.WATERLOGGED, true);
                  explicit.add(BlockStateProperties.WATERLOGGED.getName());
               }

               filtered.put(corner, new CommandPlanner.Target(state, explicit));
               overlay.put(corner, state);
               fixes.add(new Fix(corner, state));
            }
         }
      }

      return fixes;
   }

   /**
    * Part of this build, or placed earlier this session next to something this build adds: placing a ring one
    * block at a time must close it too.
    */
   private static boolean ofThisBuild(Set<BlockPos> planned, Predicate<BlockPos> ownedByUs, BlockPos a, BlockPos b) {
      if (planned.contains(a) || planned.contains(b)) {
         return true;
      }

      if (!ownedByUs.test(a) || !ownedByUs.test(b)) {
         return false;
      }

      for (BlockPos end : new BlockPos[]{a, b}) {
         for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
               if (planned.contains(end.offset(dx, 0, dz))) {
                  return true;
               }
            }
         }
      }

      return false;
   }

   /** Blocks of one group connect to each other; null for blocks that are not thin. */
   private static Object group(BlockState state) {
      Block block = state.getBlock();
      if (block instanceof FenceBlock) {
         return state.is(BlockTags.WOODEN_FENCES) ? BlockTags.WOODEN_FENCES : block;
      }

      return block instanceof IronBarsBlock || block instanceof WallBlock ? IronBarsBlock.class : null;
   }

   private static Run run(AutoConnector.VirtualLevelReader reader, BlockPos start) {
      Object group = group(reader.getBlockState(start));
      Set<BlockPos> cells = new LinkedHashSet<>();
      Deque<BlockPos> open = new ArrayDeque<>();
      cells.add(start);
      open.add(start);
      double x = 0;
      double z = 0;

      while (!open.isEmpty()) {
         BlockPos at = open.poll();
         x += at.getX();
         z += at.getZ();
         for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
               BlockPos next = at.offset(dx, 0, dz);
               if (cells.size() < MAX_RUN && !cells.contains(next) && group.equals(group(reader.getBlockState(next)))) {
                  cells.add(next);
                  open.add(next);
               }
            }
         }
      }

      return new Run(cells, x / cells.size(), z / cells.size());
   }

   private static boolean broken(AutoConnector.VirtualLevelReader reader, Run run, BlockPos a, BlockPos b) {
      return run.cells().contains(b)
         && !joins(reader, new BlockPos(b.getX(), a.getY(), a.getZ()), reader.getBlockState(a))
         && !joins(reader, new BlockPos(a.getX(), a.getY(), b.getZ()), reader.getBlockState(a))
         && (run.cells().size() >= 3 || anchored(reader, a) && anchored(reader, b));
   }

   /** Whether the block in this cell already ties the two ends of a corner step together. */
   private static boolean joins(AutoConnector.VirtualLevelReader reader, BlockPos corner, BlockState end) {
      BlockState state = reader.getBlockState(corner);
      return group(end).equals(group(state)) || state.getBlock() instanceof FenceGateBlock || solid(reader, corner);
   }

   private static boolean solid(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      return state.isCollisionShapeFullBlock(reader, pos) && !Block.isExceptionForConnection(state);
   }

   private static boolean anchored(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      return Direction.Plane.HORIZONTAL.stream().anyMatch(dir -> solid(reader, pos.relative(dir)));
   }

   private static BlockPos choose(
      AutoConnector.VirtualLevelReader reader, Run run, BlockPos a, BlockPos b, Predicate<BlockPos> free
   ) {
      BlockPos first = new BlockPos(b.getX(), a.getY(), a.getZ());
      BlockPos second = new BlockPos(a.getX(), a.getY(), b.getZ());
      boolean firstFree = free.test(first);
      boolean secondFree = free.test(second);
      if (!firstFree || !secondFree) {
         return firstFree ? first : secondFree ? second : null;
      }

      boolean firstStands = !reader.getBlockState(first.below()).isAir();
      boolean secondStands = !reader.getBlockState(second.below()).isAir();
      if (firstStands != secondStands) {
         return firstStands ? first : second;
      }

      return distance(run, second) < distance(run, first) - 1.0E-6 ? second : first;
   }

   private static double distance(Run run, BlockPos pos) {
      double dx = pos.getX() - run.x();
      double dz = pos.getZ() - run.z();
      return dx * dx + dz * dz;
   }
}
