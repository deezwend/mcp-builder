package com.mcpbuilder.world;

import com.mcpbuilder.mcp.ToolException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Safe automatic sealing for glazed openings that leave see-through holes (arched windows with glass in the
 * arch's own layer, a backing glass layer that stops short of the arch, or glass panes beside doors). Only
 * moves glazing inward when the interior side is unambiguous and free, and verifies the result has no
 * remaining glazing hole.
 */
public final class GlazingRules {
   public enum Mode {
      OFF, AUTO;

      public static Mode parse(String name) {
         return switch (name) {
            case "off" -> OFF;
            case "auto" -> AUTO;
            default -> throw new ToolException("glazing_fix must be auto or off");
         };
      }
   }

   public record Fix(BlockPos anchor, int addedBacking, int clearedFront, BlockState glassUsed, String why) {
   }

   private GlazingRules() {
   }

   public static List<Fix> apply(
      WorldView world, Map<BlockPos, CommandPlanner.Target> filtered, Mode mode, Predicate<BlockState> mayReplace
   ) {
      List<Fix> fixes = new ArrayList<>();
      if (mode == Mode.OFF || filtered.isEmpty()) {
         return fixes;
      }

      Map<BlockPos, BlockState> overlay = new HashMap<>();
      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         overlay.put(e.getKey(), e.getValue().state());
      }

      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, overlay);
      List<GlazingCheck.Hole> holes = GlazingCheck.find(reader, filtered.keySet(), 500);
      Set<BlockPos> planned = filtered.keySet();
      Set<BlockPos> handled = new HashSet<>();

      for (GlazingCheck.Hole hole : holes) {
         if (handled.contains(hole.glass())) {
            continue;
         }

         if (hole.kind() == GlazingCheck.Kind.GLAZING_BEHIND) {
            Fix fix = fixBehind(world, reader, overlay, filtered, hole, mayReplace, handled);
            if (fix != null) {
               fixes.add(fix);
            }
         } else if (hole.kind() == GlazingCheck.Kind.GLAZING_SAME_LAYER) {
            Fix fix = fixSameLayer(world, reader, overlay, filtered, planned, hole, holes, mayReplace, handled);
            if (fix != null) {
               fixes.add(fix);
            }
         }
      }

      return fixes;
   }

   private static Fix fixBehind(
      WorldView world, AutoConnector.VirtualLevelReader reader, Map<BlockPos, BlockState> overlay,
      Map<BlockPos, CommandPlanner.Target> filtered, GlazingCheck.Hole hole, Predicate<BlockState> mayReplace,
      Set<BlockPos> handled
   ) {
      BlockPos plane = hole.backingPlane();
      if (plane == null) {
         return null;
      }

      Direction.Axis across = hole.across();
      int targetDepth = depth(plane, across);
      Set<BlockPos> backingCells = new LinkedHashSet<>();

      for (BlockPos c : hole.cells()) {
         if (reader.getBlockState(c).getBlock() instanceof DoorBlock) {
            return null;
         }
         BlockPos target = atDepth(c, across, targetDepth);
         if (!world.isLoaded(target) || !reader.getBlockState(target).isAir()) {
            return null;
         }
         if (mayReplace != null && !mayReplace.test(world.get(target))) {
            return null;
         }
         backingCells.add(target);
      }

      if (backingCells.isEmpty()) {
         return null;
      }

      BlockState anchorState = reader.getBlockState(plane);
      BlockState chosen = tryUniformSeal(world, overlay, backingCells, anchorState, plane);
      if (chosen == null) {
         BlockState fullGlass = toFullGlassState(anchorState);
         if (fullGlass != null && fullGlass != anchorState) {
            chosen = tryUniformSeal(world, overlay, backingCells, fullGlass, plane);
         }
      }

      if (chosen == null) {
         return null;
      }

      for (BlockPos pos : backingCells) {
         filtered.put(pos, new CommandPlanner.Target(chosen, Set.of()));
         overlay.put(pos, chosen);
      }

      handled.add(plane);
      handled.addAll(hole.cells());
      return new Fix(plane, backingCells.size(), 0, chosen, "extended backing glass to seal arch");
   }

   private static Fix fixSameLayer(
      WorldView world, AutoConnector.VirtualLevelReader reader, Map<BlockPos, BlockState> overlay,
      Map<BlockPos, CommandPlanner.Target> filtered, Set<BlockPos> planned, GlazingCheck.Hole hole,
      List<GlazingCheck.Hole> allHoles, Predicate<BlockState> mayReplace, Set<BlockPos> handled
   ) {
      BlockPos anchor = hole.glass();
      BlockState anchorState = reader.getBlockState(anchor);
      BlockState fullGlass = toFullGlassState(anchorState);
      if (fullGlass == null) {
         return null;
      }

      Direction.Axis across = hole.across();
      Set<BlockPos> glassCluster = collectGlassCluster(reader, anchor, across);
      if (glassCluster.isEmpty()) {
         return null;
      }

      Set<BlockPos> allHoleCells = new LinkedHashSet<>(hole.cells());
      for (GlazingCheck.Hole other : allHoles) {
         if (other.kind() == GlazingCheck.Kind.GLAZING_SAME_LAYER && glassCluster.contains(other.glass())) {
            allHoleCells.addAll(other.cells());
         }
      }

      // Branch A: Pure unconnected pane (e.g. flat glass_pane next to a door, with no stair/slab cutout).
      if (!hasNonGlassCutout(reader, allHoleCells)) {
         Map<BlockPos, BlockState> inPlace = new LinkedHashMap<>();
         for (BlockPos p : glassCluster) {
            if (mayReplace != null && !mayReplace.test(world.get(p))) {
               return null;
            }
            inPlace.put(p, fullGlassFor(reader, p, glassCluster, fullGlass));
         }
         if (inPlace.isEmpty() || !trySealWith(world, overlay, inPlace, Set.of(), inPlace.keySet())) {
            return null;
         }
         for (Entry<BlockPos, BlockState> e : inPlace.entrySet()) {
            filtered.put(e.getKey(), new CommandPlanner.Target(e.getValue(), Set.of()));
            overlay.put(e.getKey(), e.getValue());
         }
         handled.addAll(glassCluster);
         handled.addAll(allHoleCells);
         return new Fix(anchor, inPlace.size(), 0, fullGlass,
            "upgraded unconnected glass_pane beside door/frame to full glass");
      }

      // Branch B: Arch/stair opening with glass in the same layer.
      Set<BlockPos> opening = new LinkedHashSet<>(glassCluster);
      opening.addAll(allHoleCells);

      int uMin = Integer.MAX_VALUE;
      int uMax = Integer.MIN_VALUE;
      int vMin = Integer.MAX_VALUE;
      int vMax = Integer.MIN_VALUE;
      for (BlockPos p : opening) {
         int u = coord(p, across);
         int v = p.getY();
         uMin = Math.min(uMin, u);
         uMax = Math.max(uMax, u);
         vMin = Math.min(vMin, v);
         vMax = Math.max(vMax, v);
      }

      int side = detectInteriorSide(reader, planned, anchor, across, uMin, uMax, vMin, vMax);
      if (side == 0) {
         return null;
      }

      int d0 = depth(anchor, across);
      int dTarget = d0 + side;
      Set<BlockPos> doorSidePanes = new LinkedHashSet<>();
      Set<BlockPos> recessedFront = new LinkedHashSet<>();
      for (BlockPos p : glassCluster) {
         if (isHorizontallyNextToDoor(reader, p, across)) {
            doorSidePanes.add(p);
         } else {
            recessedFront.add(p);
         }
      }

      Map<BlockPos, BlockState> toPlace = new LinkedHashMap<>();
      for (BlockPos p : doorSidePanes) {
         if (mayReplace != null && !mayReplace.test(world.get(p))) {
            return null;
         }
         toPlace.put(p, fullGlassFor(reader, p, glassCluster, fullGlass));
      }

      for (BlockPos p : opening) {
         BlockState ws = reader.getBlockState(p);
         if (ws.getBlock() instanceof DoorBlock || doorSidePanes.contains(p)) {
            continue;
         }
         BlockPos target = atDepth(p, across, dTarget);
         if (!world.isLoaded(target) || !reader.getBlockState(target).isAir()) {
            return null;
         }
         if (mayReplace != null && !mayReplace.test(world.get(target))) {
            return null;
         }
         toPlace.put(target, fullGlassFor(reader, p, glassCluster, fullGlass));
      }

      for (BlockPos p : recessedFront) {
         if (mayReplace != null && !mayReplace.test(world.get(p))) {
            return null;
         }
      }

      if (toPlace.isEmpty() || !trySealWith(world, overlay, toPlace, recessedFront, toPlace.keySet())) {
         return null;
      }

      CommandPlanner.Target air = new CommandPlanner.Target(Blocks.AIR.defaultBlockState(), Set.of());
      for (BlockPos p : recessedFront) {
         filtered.put(p, air);
         overlay.put(p, air.state());
      }
      for (Entry<BlockPos, BlockState> e : toPlace.entrySet()) {
         filtered.put(e.getKey(), new CommandPlanner.Target(e.getValue(), Set.of()));
         overlay.put(e.getKey(), e.getValue());
      }

      handled.addAll(glassCluster);
      handled.addAll(allHoleCells);
      return new Fix(anchor, toPlace.size(), recessedFront.size(), fullGlass,
         "sealed arch glazing with full glass (inward backing + door-side in-place)");
   }

   private static BlockState tryUniformSeal(
      WorldView world, Map<BlockPos, BlockState> baseOverlay, Set<BlockPos> backingCells, BlockState glassState, BlockPos probe
   ) {
      Map<BlockPos, BlockState> map = new LinkedHashMap<>();
      for (BlockPos p : backingCells) {
         map.put(p, glassState);
      }
      return trySealWith(world, baseOverlay, map, Set.of(), List.of(probe)) ? glassState : null;
   }

   private static boolean trySealWith(
      WorldView world, Map<BlockPos, BlockState> baseOverlay, Map<BlockPos, BlockState> toPlace,
      Set<BlockPos> clearCells, Collection<BlockPos> probes
   ) {
      Map<BlockPos, BlockState> testOverlay = new HashMap<>(baseOverlay);
      for (BlockPos p : clearCells) {
         testOverlay.put(p, Blocks.AIR.defaultBlockState());
      }
      testOverlay.putAll(toPlace);

      AutoConnector.VirtualLevelReader testReader = AutoConnector.reader(world, testOverlay);
      List<GlazingCheck.Hole> remaining = GlazingCheck.find(testReader, probes, 20);
      for (GlazingCheck.Hole h : remaining) {
         if (h.kind() == GlazingCheck.Kind.GLAZING_SAME_LAYER
            || h.kind() == GlazingCheck.Kind.GLAZING_BEHIND
            || h.kind() == GlazingCheck.Kind.MIXED_GLASS) {
            return false;
         }
      }
      return true;
   }

   private static boolean hasNonGlassCutout(AutoConnector.VirtualLevelReader reader, Set<BlockPos> cells) {
      for (BlockPos c : cells) {
         if (!isGlazingBlock(reader.getBlockState(c))) {
            return true;
         }
      }
      return false;
   }

   private static boolean isHorizontallyNextToDoor(
      AutoConnector.VirtualLevelReader reader, BlockPos pos, Direction.Axis across
   ) {
      Direction posU = across == Direction.Axis.X ? Direction.EAST : Direction.SOUTH;
      return reader.getBlockState(pos.relative(posU)).getBlock() instanceof DoorBlock
         || reader.getBlockState(pos.relative(posU.getOpposite())).getBlock() instanceof DoorBlock;
   }

   private static BlockState fullGlassFor(
      AutoConnector.VirtualLevelReader reader, BlockPos pos, Set<BlockPos> glassCluster, BlockState fallback
   ) {
      BlockState direct = toFullGlassState(reader.getBlockState(pos));
      if (direct != null) {
         return direct;
      }

      BlockPos bestPos = null;
      int bestDist = Integer.MAX_VALUE;
      for (BlockPos g : glassCluster) {
         int d = pos.distManhattan(g);
         if (d < bestDist) {
            bestDist = d;
            bestPos = g;
         }
      }
      if (bestPos != null) {
         BlockState nearest = toFullGlassState(reader.getBlockState(bestPos));
         if (nearest != null) {
            return nearest;
         }
      }
      return fallback;
   }

   private static Set<BlockPos> collectGlassCluster(
      AutoConnector.VirtualLevelReader reader, BlockPos start, Direction.Axis across
   ) {
      Set<BlockPos> cluster = new LinkedHashSet<>();
      Deque<BlockPos> queue = new ArrayDeque<>();
      if (!isGlazingBlock(reader.getBlockState(start))) {
         return cluster;
      }
      cluster.add(start);
      queue.add(start);

      Direction posU = across == Direction.Axis.X ? Direction.EAST : Direction.SOUTH;
      Direction negU = posU.getOpposite();
      Direction[] dirs = new Direction[]{Direction.UP, Direction.DOWN, posU, negU};

      while (!queue.isEmpty() && cluster.size() < 128) {
         BlockPos cur = queue.poll();
         for (Direction d : dirs) {
            BlockPos next = cur.relative(d);
            if (!cluster.contains(next) && isGlazingBlock(reader.getBlockState(next))) {
               cluster.add(next);
               queue.add(next);
            }
         }
      }
      return cluster;
   }

   private static boolean isGlazingBlock(BlockState state) {
      return GlazingCheck.isGlassPane(state) || GlazingCheck.isFullGlass(state);
   }

   /**
    * Returns +1 or -1 when one side of the wall is clearly the room interior (ceiling at depth 2..3 so 1-block
    * exterior cornices/eaves are ignored, inward-facing doors, or an opposing planned wall), or 0 when ambiguous.
    */
   private static int detectInteriorSide(
      AutoConnector.VirtualLevelReader reader, Set<BlockPos> planned, BlockPos anchor, Direction.Axis across,
      int uMin, int uMax, int vMin, int vMax
   ) {
      int d0 = depth(anchor, across);
      SideScore pos = scoreSide(reader, planned, across, d0, 1, uMin, uMax, vMin, vMax);
      SideScore neg = scoreSide(reader, planned, across, d0, -1, uMin, uMax, vMin, vMax);

      if (pos.ceilingCols > 0 && neg.ceilingCols == 0) {
         return 1;
      }
      if (neg.ceilingCols > 0 && pos.ceilingCols == 0) {
         return -1;
      }
      if (pos.doorScore > neg.doorScore) {
         return 1;
      }
      if (neg.doorScore > pos.doorScore) {
         return -1;
      }
      if (pos.ceilingCols == 0 && neg.ceilingCols == 0) {
         if (pos.wallHit > neg.wallHit) {
            return 1;
         }
         if (neg.wallHit > pos.wallHit) {
            return -1;
         }
      }
      return 0;
   }

   private record SideScore(int ceilingCols, int doorScore, int wallHit) {
   }

   private static SideScore scoreSide(
      AutoConnector.VirtualLevelReader reader, Set<BlockPos> planned, Direction.Axis across, int d0, int side,
      int uMin, int uMax, int vMin, int vMax
   ) {
      int ceilingCols = 0;
      int doorScore = 0;
      Direction inwardDir = across == Direction.Axis.X
         ? (side > 0 ? Direction.SOUTH : Direction.NORTH)
         : (side > 0 ? Direction.EAST : Direction.WEST);

      for (int u = uMin; u <= uMax; u++) {
         for (int dy = 1; dy <= 12; dy++) {
            BlockPos deep2 = cell(across, u, vMax + dy, d0 + 2 * side);
            BlockPos deep3 = cell(across, u, vMax + dy, d0 + 3 * side);
            if (!reader.getBlockState(deep2).isAir() || !reader.getBlockState(deep3).isAir()) {
               ceilingCols++;
               break;
            }
         }
      }

      for (int u = uMin - 1; u <= uMax + 1; u++) {
         for (int y = vMin - 2; y <= vMax; y++) {
            BlockPos doorPos = cell(across, u, y, d0);
            BlockState ds = reader.getBlockState(doorPos);
            if (ds.getBlock() instanceof DoorBlock && ds.getValue(DoorBlock.FACING) == inwardDir) {
               doorScore++;
            }
         }
      }

      int wallHit = 0;
      int uMid = (uMin + uMax) / 2;
      for (int dist = 2; dist <= 20; dist++) {
         BlockPos w1 = cell(across, uMid, vMin, d0 + dist * side);
         BlockPos w2 = cell(across, uMid, vMax, d0 + dist * side);
         boolean hit1 = !reader.getBlockState(w1).isAir() && (planned.isEmpty() || planned.contains(w1));
         boolean hit2 = !reader.getBlockState(w2).isAir() && (planned.isEmpty() || planned.contains(w2));
         if (hit1 || hit2) {
            wallHit = 1;
            break;
         }
      }

      return new SideScore(ceilingCols, doorScore, wallHit);
   }

   private static BlockState toFullGlassState(BlockState state) {
      String id = GlazingCheck.toFullGlassId(state);
      if (id == null) {
         return null;
      }
      Identifier ident = Identifier.tryParse(id);
      if (ident == null) {
         return null;
      }
      Block block = BuiltInRegistries.BLOCK.getOptional(ident).orElse(null);
      return block == null ? null : block.defaultBlockState();
   }

   private static int coord(BlockPos pos, Direction.Axis across) {
      return across == Direction.Axis.X ? pos.getX() : pos.getZ();
   }

   private static int depth(BlockPos pos, Direction.Axis across) {
      return across == Direction.Axis.X ? pos.getZ() : pos.getX();
   }

   private static BlockPos atDepth(BlockPos pos, Direction.Axis across, int d) {
      return across == Direction.Axis.X ? new BlockPos(pos.getX(), pos.getY(), d) : new BlockPos(d, pos.getY(), pos.getZ());
   }

   private static BlockPos cell(Direction.Axis across, int u, int y, int d) {
      return across == Direction.Axis.X ? new BlockPos(u, y, d) : new BlockPos(d, y, u);
   }
}
