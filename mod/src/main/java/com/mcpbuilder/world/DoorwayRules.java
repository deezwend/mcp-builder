package com.mcpbuilder.world;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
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
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.TntBlock;
import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;

/**
 * Thin blocks over and beside doors. A door stands at one edge of its cell, a pane, bar, fence or wall in the
 * middle of its own, so where the two meet there is a gap to see through. Panes become full glass of the same
 * colour; bars, fences and walls become the block the wall around them is made of.
 *
 * <p>A door in a cage or a fence line is left alone, and so is a railing that merely runs over a doorway.
 */
public final class DoorwayRules {
   /** A window larger than this is a glass facade; it is reported, not rewritten. */
   private static final int MAX_WINDOW = 256;
   private static final int MAX_RUN = 8;

   public record Fix(BlockPos pos, BlockState from, BlockState to) {
   }

   /** certain: a door set in a wall. Otherwise bars stand on both sides of it, which may be meant as a cage. */
   public record Finding(BlockPos pos, boolean certain) {
   }

   private record Spot(BlockPos pos, Direction along, boolean certain) {
   }

   private DoorwayRules() {
   }

   public static List<Finding> find(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions) {
      return spots(reader, positions).stream().map(spot -> new Finding(spot.pos(), spot.certain())).toList();
   }

   /** Only blocks of this build, or of an earlier one of this session, are changed. */
   public static List<Fix> apply(
      WorldView world, Map<BlockPos, CommandPlanner.Target> filtered, Set<BlockPos> own, Predicate<BlockPos> ownedByUs,
      Predicate<BlockState> mayReplace
   ) {
      Map<BlockPos, BlockState> overlay = new HashMap<>();
      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         overlay.put(e.getKey(), e.getValue().state());
      }

      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, overlay);
      Predicate<BlockPos> changeable = pos -> own.contains(pos)
         || ownedByUs.test(pos) && (mayReplace == null || mayReplace.test(world.get(pos)));
      List<Fix> fixes = new ArrayList<>();

      for (Spot spot : spots(reader, own)) {
         if (!spot.certain()) {
            continue;
         }

         BlockState state = reader.getBlockState(spot.pos());
         Map<BlockPos, BlockState> changes = new java.util.LinkedHashMap<>();
         if (GlazingCheck.isGlassPane(state)) {
            // The whole window, so that panes and full glass do not end up mixed in it.
            Set<BlockPos> window = window(reader, spot.pos(), spot.along());
            List<BlockPos> panes = window.stream().filter(p -> GlazingCheck.isGlassPane(reader.getBlockState(p))).toList();
            if (window.size() >= MAX_WINDOW || !panes.stream().allMatch(changeable)) {
               continue;
            }

            for (BlockPos pane : panes) {
               BlockState full = GlazingRules.toFullGlassState(reader.getBlockState(pane));
               if (full != null) {
                  changes.put(pane, full);
               }
            }
         } else if (barrier(state) && changeable.test(spot.pos())) {
            BlockState wall = material(reader, spot.pos(), spot.along());
            if (wall != null) {
               changes.put(spot.pos(), wall);
            }
         }

         changes.forEach((pos, to) -> {
            fixes.add(new Fix(pos, reader.getBlockState(pos), to));
            filtered.put(pos, new CommandPlanner.Target(to, null));
            overlay.put(pos, to);
         });
      }

      return fixes;
   }

   private static List<Spot> spots(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions) {
      Set<BlockPos> doors = new LinkedHashSet<>();

      for (BlockPos pos : positions) {
         BlockState state = reader.getBlockState(pos);
         if (state.getBlock() instanceof DoorBlock) {
            doors.add(lowerHalf(state, pos));
         } else if (thin(state)) {
            BlockState below = reader.getBlockState(pos.below());
            if (below.getBlock() instanceof DoorBlock) {
               doors.add(lowerHalf(below, pos.below()));
            }

            for (Direction dir : Direction.Plane.HORIZONTAL) {
               BlockState beside = reader.getBlockState(pos.relative(dir));
               if (beside.getBlock() instanceof DoorBlock) {
                  doors.add(lowerHalf(beside, pos.relative(dir)));
               }
            }
         }
      }

      List<Spot> out = new ArrayList<>();
      Set<BlockPos> doorways = new HashSet<>();

      for (BlockPos door : doors) {
         if (!lowerDoor(reader, door)) {
            continue;
         }

         Direction along = reader.getBlockState(door).getValue(DoorBlock.FACING).getClockWise();
         BlockPos first = door;
         for (int i = 0; i < MAX_RUN && lowerDoor(reader, first.relative(along.getOpposite())); i++) {
            first = first.relative(along.getOpposite());
         }

         if (!doorways.add(first)) {
            continue;
         }

         BlockPos last = first;
         for (int i = 0; i < MAX_RUN && lowerDoor(reader, last.relative(along)); i++) {
            last = last.relative(along);
         }

         BlockPos left = first.relative(along.getOpposite());
         BlockPos right = last.relative(along);
         // Two or more bars in a row beside the door: it stands in a cage or a fence line.
         boolean cage = barrier(reader.getBlockState(left)) && barrier(reader.getBlockState(left.relative(along.getOpposite())))
            || barrier(reader.getBlockState(right)) && barrier(reader.getBlockState(right.relative(along)));
         boolean bothSides = (barrier(reader.getBlockState(left)) || barrier(reader.getBlockState(left.above())))
            && (barrier(reader.getBlockState(right)) || barrier(reader.getBlockState(right.above())));

         for (BlockPos side : new BlockPos[]{left, left.above(), right, right.above()}) {
            BlockState state = reader.getBlockState(side);
            if (GlazingCheck.isGlassPane(state)) {
               out.add(new Spot(side, along, true));
            } else if (barrier(state) && !cage) {
               out.add(new Spot(side, along, !bothSides));
            }
         }

         for (BlockPos column = first; ; column = column.relative(along)) {
            BlockPos top = column.above(2);
            BlockState state = reader.getBlockState(top);
            if (thin(state) && framed(reader, top, along)) {
               if (GlazingCheck.isGlassPane(state)) {
                  out.add(new Spot(top, along, true));
               } else if (!cage) {
                  out.add(new Spot(top, along, !bothSides));
               }
            }

            if (column.equals(last)) {
               break;
            }
         }
      }

      return out;
   }

   private static BlockPos lowerHalf(BlockState door, BlockPos pos) {
      return door.getValue(DoorBlock.HALF) == DoubleBlockHalf.UPPER ? pos.below() : pos;
   }

   private static boolean lowerDoor(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      return state.getBlock() instanceof DoorBlock && state.getValue(DoorBlock.HALF) == DoubleBlockHalf.LOWER;
   }

   private static boolean barrier(BlockState state) {
      return state.getBlock() instanceof IronBarsBlock && !GlazingCheck.isGlassPane(state)
         || state.getBlock() instanceof FenceBlock
         || state.getBlock() instanceof WallBlock;
   }

   private static boolean thin(BlockState state) {
      return GlazingCheck.isGlassPane(state) || barrier(state);
   }

   private static boolean full(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      return reader.getBlockState(pos).isCollisionShapeFullBlock(reader, pos);
   }

   /** The first cell along the row that holds no thin block. */
   private static BlockPos end(AutoConnector.VirtualLevelReader reader, BlockPos from, Direction dir) {
      BlockPos pos = from.relative(dir);
      for (int i = 0; i < MAX_RUN && thin(reader.getBlockState(pos)); i++) {
         pos = pos.relative(dir);
      }

      return pos;
   }

   /** Set into a wall, not a railing that runs over the doorway under open sky. */
   private static boolean framed(AutoConnector.VirtualLevelReader reader, BlockPos top, Direction along) {
      return full(reader, top.above())
         || full(reader, end(reader, top, along)) && full(reader, end(reader, top, along.getOpposite()));
   }

   /** The block the surrounding wall is made of, or null when there is none to copy. */
   private static BlockState material(AutoConnector.VirtualLevelReader reader, BlockPos pos, Direction along) {
      BlockState seeThrough = null;

      for (BlockPos from : new BlockPos[]{end(reader, pos, along.getOpposite()), end(reader, pos, along), pos.above()}) {
         BlockState state = reader.getBlockState(from);
         if (!full(reader, from) || state.hasBlockEntity() || state.getBlock() instanceof FallingBlock
            || state.getBlock() instanceof TntBlock) {
            continue;
         }

         if (!(state.getBlock() instanceof TransparentBlock)) {
            return state;
         }

         seeThrough = state;
      }

      return seeThrough;
   }

   private static Set<BlockPos> window(AutoConnector.VirtualLevelReader reader, BlockPos start, Direction along) {
      Set<BlockPos> window = new LinkedHashSet<>();
      Deque<BlockPos> open = new ArrayDeque<>();
      window.add(start);
      open.add(start);

      while (!open.isEmpty() && window.size() < MAX_WINDOW) {
         BlockPos at = open.poll();
         for (Direction dir : new Direction[]{Direction.UP, Direction.DOWN, along, along.getOpposite()}) {
            BlockPos next = at.relative(dir);
            BlockState state = reader.getBlockState(next);
            if ((GlazingCheck.isGlassPane(state) || GlazingCheck.isFullGlass(state)) && window.add(next)) {
               open.add(next);
            }
         }
      }

      return window;
   }
}
