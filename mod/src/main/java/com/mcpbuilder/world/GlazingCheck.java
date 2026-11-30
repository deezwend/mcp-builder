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
 * open air (a railing, an unglazed arch) is left alone. Glass in the layer behind closes such a hole too.
 *
 * <p>Glass may also stand a block behind the wall whose opening it fills. In the glass's own layer the top of
 * the glass then borders open room, so the wall in front is looked at as well: its closed in opening and the
 * glass layer together must leave nothing to see through. Glass that covers only the lesser part of the
 * opening is taken for a balustrade.
 */
public final class GlazingCheck {
   /** Samples per block side. */
   private static final int N = 8;
   /** A hole larger than this many blocks is an open design, not a slit. */
   private static final int OPEN_BLOCKS = 6;
   /** Arched windows can be large; with glass behind them they are still closed designs. */
   private static final int RECESSED_BLOCKS = 40;
   /** Glass set back has to cover this much of an opening to count as its glazing. */
   private static final double GLAZED_SHARE = 0.5;
   private static final int MIN_SAMPLES = 4;

   /** behind: the glass stands a layer behind the opening, which it does not fill. */
   public record Hole(BlockPos glass, Set<BlockPos> cells, double area, boolean behind) {
   }

   private GlazingCheck() {
   }

   public static List<Hole> find(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions, int limit) {
      List<Hole> out = new ArrayList<>();
      Map<Direction.Axis, Set<Long>> done = new HashMap<>();
      Map<Direction.Axis, Map<BlockPos, boolean[]>> masks = new HashMap<>();
      // Looking behind is judged per side, and with its own idea of what counts as open.
      Map<String, Set<Long>> doneBehind = new HashMap<>();
      Map<Direction.Axis, Set<Long>> openInLayer = new HashMap<>();
      Map<Direction.Axis, Set<Long>> openInFront = new HashMap<>();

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

               Hole hole = hole(reader, cache, pos, across, seed, seen, openInLayer.computeIfAbsent(across, k -> new HashSet<>()));
               if (hole != null && out.stream().noneMatch(h -> h.cells().equals(hole.cells()))) {
                  out.add(hole);
               }
            }

            for (int side : new int[]{1, -1}) {
               BlockPos front = deeper(pos, across, side);
               if (isGlass(reader.getBlockState(front))) {
                  continue;
               }

               Set<Long> looked = doneBehind.computeIfAbsent(across.getName() + side, k -> new HashSet<>());
               Set<Long> open = openInFront.computeIfAbsent(across, k -> new HashSet<>());

               for (long seed : seeds(reader, cache, front, across)) {
                  if (looked.contains(seed)) {
                     continue;
                  }

                  Hole hole = behind(reader, cache, pos, front, across, seed, looked, open);
                  if (hole != null && out.size() < limit && out.stream().noneMatch(h -> h.cells().equals(hole.cells()))) {
                     out.add(hole);
                  }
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

   /** An enclosed hole in the glass's own layer, unless glass in the layer in front or behind closes it. */
   private static Hole hole(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos glass, Direction.Axis across, long seed,
      Set<Long> seen, Set<Long> openAir
   ) {
      Set<Long> region = flood(reader, cache, glass, across, seed, OPEN_BLOCKS, openAir);
      seen.addAll(region == null ? Set.of(seed) : region);
      if (region == null || region.size() < MIN_SAMPLES) {
         return null;
      }

      for (int side : new int[]{1, -1}) {
         BlockPos layer = deeper(glass, across, side);
         long open = region.stream().filter(k -> !glazed(reader, cache, layer, across, u(k), v(k))).count();
         if (open < MIN_SAMPLES) {
            return null;
         }
      }

      Set<BlockPos> cells = new HashSet<>();
      region.forEach(k -> cells.add(cell(glass, across, Math.floorDiv(u(k), N), Math.floorDiv(v(k), N))));
      return new Hole(glass, cells, region.size() / (double)(N * N), false);
   }

   /** What stays open when the wall opening in front of this glass is laid over the glass layer. */
   private static Hole behind(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos glass, BlockPos front,
      Direction.Axis across, long seed, Set<Long> looked, Set<Long> openAir
   ) {
      Set<Long> region = flood(reader, cache, front, across, seed, RECESSED_BLOCKS, openAir);
      looked.add(seed);
      if (region == null) {
         return null;
      }

      // The verdict is the same for every piece of glass in this layer, so one look per opening is enough.
      looked.addAll(region);

      Set<BlockPos> opening = new HashSet<>();
      region.forEach(k -> opening.add(cell(front, across, Math.floorDiv(u(k), N), Math.floorDiv(v(k), N))));

      // With glass in the opening itself, its own layer is where it is judged.
      for (BlockPos pos : opening) {
         if (isGlass(reader.getBlockState(pos))) {
            return null;
         }
      }

      BlockPos further = deeper(glass, across, depth(glass, across) - depth(front, across));
      int covered = 0;
      List<Long> open = new ArrayList<>();

      for (long k : region) {
         if (glazed(reader, cache, glass, across, u(k), v(k))) {
            covered++;
         } else if (!covered(reader, cache, glass, across, u(k), v(k)) && !covered(reader, cache, further, across, u(k), v(k))) {
            open.add(k);
         }
      }

      if (covered < region.size() * GLAZED_SHARE || open.size() < MIN_SAMPLES) {
         return null;
      }

      Set<BlockPos> cells = new HashSet<>();
      open.forEach(k -> cells.add(cell(front, across, Math.floorDiv(u(k), N), Math.floorDiv(v(k), N))));
      return new Hole(glass, cells, open.size() / (double)(N * N), true);
   }

   /** The uncovered samples reachable from the seed in one layer, or null when they lead out into the open. */
   private static Set<Long> flood(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos plane, Direction.Axis across, long seed,
      int blocks, Set<Long> openAir
   ) {
      if (openAir.contains(seed)) {
         return null;
      }

      Deque<Long> open = new ArrayDeque<>();
      Set<Long> region = new HashSet<>();
      open.add(seed);
      region.add(seed);

      while (!open.isEmpty()) {
         long at = open.poll();
         if (region.size() > blocks * N * N) {
            openAir.addAll(region);
            return null;
         }

         for (int[] step : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
            int u = u(at) + step[0];
            int v = v(at) + step[1];
            long k = key(u, v, plane, across);
            if (!region.contains(k) && !covered(reader, cache, plane, across, u, v)) {
               if (openAir.contains(k)) {
                  openAir.addAll(region);
                  return null;
               }

               region.add(k);
               open.add(k);
            }
         }
      }

      return region;
   }

   private static int u(long key) {
      return (int)(key >> 36);
   }

   private static int v(long key) {
      return (int)(key << 28 >> 44);
   }

   private static int depth(BlockPos pos, Direction.Axis across) {
      return across == Direction.Axis.X ? pos.getZ() : pos.getX();
   }

   private static BlockPos deeper(BlockPos pos, Direction.Axis across, int by) {
      return across == Direction.Axis.X ? pos.offset(0, 0, by) : pos.offset(by, 0, 0);
   }

   private static boolean glazed(
      AutoConnector.VirtualLevelReader reader, Map<BlockPos, boolean[]> cache, BlockPos plane, Direction.Axis across, int u, int v
   ) {
      BlockPos pos = cell(plane, across, Math.floorDiv(u, N), Math.floorDiv(v, N));
      return isGlass(reader.getBlockState(pos)) && covered(reader, cache, plane, across, u, v);
   }

   private static boolean isGlass(BlockState state) {
      return !wallDirections(state).isEmpty();
   }

   /** u in the top 28 bits, v in the next 20, the wall's depth in the rest. */
   private static long key(int u, int v, BlockPos plane, Direction.Axis across) {
      int depth = depth(plane, across);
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
