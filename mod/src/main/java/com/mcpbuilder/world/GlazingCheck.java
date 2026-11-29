package com.mcpbuilder.world;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Holes in glazed openings. A wall with glass is looked at from the front, every block's real shape
 * flattened onto it. A hole that touches glass and is closed in on all sides is a mistake: a pane that does
 * not reach the stair beside it, or the empty corners of an arch made of stairs. A gap that leads out into
 * open air (a railing, an unglazed arch) is left alone.
 */
public final class GlazingCheck {
   /** Samples per block side. */
   private static final int N = 8;
   /** A hole larger than this many blocks is an open design, not a slit. */
   private static final int OPEN_BLOCKS = 6;
   private static final int MIN_SAMPLES = 4;

   public record Hole(BlockPos glass, Set<BlockPos> cells, double area) {
   }

   private GlazingCheck() {
   }

   public static List<Hole> find(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions, int limit) {
      List<Hole> out = new ArrayList<>();
      Map<Direction.Axis, Set<Long>> done = new HashMap<>();
      Map<Direction.Axis, Map<BlockPos, boolean[]>> masks = new HashMap<>();

      for (BlockPos pos : positions) {
         BlockState state = reader.getBlockState(pos);
         for (Direction.Axis across : wallDirections(state)) {
            if (out.size() >= limit) {
               return out;
            }

            Set<Long> seen = done.computeIfAbsent(across, k -> new HashSet<>());
            Map<BlockPos, boolean[]> cache = masks.computeIfAbsent(across, k -> new HashMap<>());

            for (long seed : seeds(reader, cache, pos, across)) {
               if (seen.contains(seed)) {
                  continue;
               }

               Hole hole = flood(reader, cache, pos, across, seed, seen);
               if (hole != null && out.stream().noneMatch(h -> h.cells().equals(hole.cells()))) {
                  out.add(hole);
               }
            }
         }
      }

      return out;
   }

   /** The horizontal directions the glass wall may run along. */
   private static List<Direction.Axis> wallDirections(BlockState state) {
      if (state.getBlock() instanceof IronBarsBlock) {
         boolean alongX = state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.EAST)
            || state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.WEST);
         boolean alongZ = state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.NORTH)
            || state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.SOUTH);
         boolean straightX = state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.EAST)
            && state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.WEST);
         boolean straightZ = state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.NORTH)
            && state.getValue(net.minecraft.world.level.block.CrossCollisionBlock.SOUTH);
         // A pane in the middle of a straight run belongs to that wall; a stray side arm does not turn it.
         if (straightX != straightZ) {
            return List.of(straightX ? Direction.Axis.X : Direction.Axis.Z);
         }

         if (alongX && !alongZ) {
            return List.of(Direction.Axis.X);
         }

         if (alongZ && !alongX) {
            return List.of(Direction.Axis.Z);
         }

         return List.of(Direction.Axis.X, Direction.Axis.Z);
      }

      return state.getBlock() instanceof TransparentBlock && state.typeHolder().getRegisteredName().endsWith("glass")
         ? List.of(Direction.Axis.X, Direction.Axis.Z)
         : List.of();
   }

   /** Uncovered samples in the glass block itself and along the edges its four neighbours share with it. */
   private static List<Long> seeds(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos glass, Direction.Axis across
   ) {
      int u = coordinate(glass, across) * N;
      int v = glass.getY() * N;
      List<Long> out = new ArrayList<>();

      for (int i = 0; i < N; i++) {
         for (int j = 0; j < N; j++) {
            add(reader, cache, glass, across, u + i, v + j, out);
         }

         add(reader, cache, glass, across, u - 1, v + i, out);
         add(reader, cache, glass, across, u + N, v + i, out);
         add(reader, cache, glass, across, u + i, v - 1, out);
         add(reader, cache, glass, across, u + i, v + N, out);
      }

      return out;
   }

   private static void add(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos plane, Direction.Axis across, int u, int v,
      List<Long> out
   ) {
      if (!covered(reader, cache, plane, across, u, v)) {
         out.add(key(u, v, plane, across));
      }
   }

   private static Hole flood(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos glass, Direction.Axis across, long seed,
      Set<Long> seen
   ) {
      Deque<int[]> open = new ArrayDeque<>();
      Set<Long> region = new HashSet<>();
      Set<BlockPos> cells = new HashSet<>();
      open.add(new int[]{(int)(seed >> 36), (int)(seed << 28 >> 44)});
      region.add(seed);
      boolean leadsOut = false;

      while (!open.isEmpty()) {
         int[] p = open.poll();
         cells.add(cell(glass, across, Math.floorDiv(p[0], N), Math.floorDiv(p[1], N)));
         if (region.size() > OPEN_BLOCKS * N * N) {
            leadsOut = true;
            break;
         }

         for (int[] step : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
            int u = p[0] + step[0];
            int v = p[1] + step[1];
            long k = key(u, v, glass, across);
            if (!region.contains(k) && !covered(reader, cache, glass, across, u, v)) {
               region.add(k);
               open.add(new int[]{u, v});
            }
         }
      }

      seen.addAll(region);
      return leadsOut || region.size() < MIN_SAMPLES ? null : new Hole(glass, cells, region.size() / (double)(N * N));
   }

   /** u in the top 28 bits, v in the next 20, the wall's depth in the rest. */
   private static long key(int u, int v, BlockPos plane, Direction.Axis across) {
      int depth = across == Direction.Axis.X ? plane.getZ() : plane.getX();
      return (long)u << 36 | (v & 0xFFFFFL) << 16 | (depth & 0xFFFFL);
   }

   private static int coordinate(BlockPos pos, Direction.Axis across) {
      return across == Direction.Axis.X ? pos.getX() : pos.getZ();
   }

   private static BlockPos cell(BlockPos plane, Direction.Axis across, int u, int y) {
      return across == Direction.Axis.X ? new BlockPos(u, y, plane.getZ()) : new BlockPos(plane.getX(), y, u);
   }

   private static boolean covered(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos plane, Direction.Axis across, int u, int v
   ) {
      BlockPos pos = cell(plane, across, Math.floorDiv(u, N), Math.floorDiv(v, N));
      boolean[] mask = cache.computeIfAbsent(pos, p -> mask(reader, p, across));
      return mask[Math.floorMod(v, N) * N + Math.floorMod(u, N)];
   }

   private static boolean[] mask(AutoConnector.VirtualLevelReader reader, BlockPos pos, Direction.Axis across) {
      boolean[] mask = new boolean[N * N];
      BlockState state = reader.getBlockState(pos);
      if (state.getBlock() instanceof DoorBlock || state.getBlock() instanceof FenceGateBlock) {
         java.util.Arrays.fill(mask, true); // a doorway is closed by its door
         return mask;
      }

      VoxelShape shape = state.getShape(reader, pos);
      if (shape.isEmpty()) {
         return mask;
      }

      for (AABB box : shape.toAabbs()) {
         double u0 = across == Direction.Axis.X ? box.minX : box.minZ;
         double u1 = across == Direction.Axis.X ? box.maxX : box.maxZ;

         for (int i = 0; i < N; i++) {
            for (int j = 0; j < N; j++) {
               double u = (i + 0.5) / N;
               double v = (j + 0.5) / N;
               // Sample points fall on pixel edges, where the game splits shapes into boxes: count the lower edge.
               if (u >= u0 - 1.0E-6 && u < u1 - 1.0E-6 && v >= box.minY - 1.0E-6 && v < box.maxY - 1.0E-6) {
                  mask[j * N + i] = true;
               }
            }
         }
      }

      return mask;
   }
}
