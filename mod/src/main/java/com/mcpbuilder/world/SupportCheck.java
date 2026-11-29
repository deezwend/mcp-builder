package com.mcpbuilder.world;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Deque;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.TorchBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Support problems judged by the game's own rules and block shapes instead of block names.
 *
 * <ul>
 *   <li>breaks: the game says the block cannot stay there (error);</li>
 *   <li>gap: it should rest on the block below, but that block's top is lower, so it hovers (warning);</li>
 *   <li>floating: a group of blocks that touches nothing else, which may well be intentional (warning).</li>
 * </ul>
 */
public final class SupportCheck {
   private static final double EPS = 1.0E-4;

   public record Issue(String kind, BlockPos pos, String block, String message) {
   }

   private SupportCheck() {
   }

   /**
    * Checks the given positions as they are seen through the overlay.
    *
    * @param positions the planned or scanned positions; air among them is ignored
    * @param limit     the most issues to report of each kind
    */
   public static List<Issue> check(WorldView world, Map<BlockPos, BlockState> overlay, Collection<BlockPos> positions, int limit) {
      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, overlay);
      Set<BlockPos> solid = new LinkedHashSet<>();

      for (BlockPos pos : positions) {
         if (!reader.getBlockState(pos).isAir()) {
            solid.add(pos);
         }
      }

      List<Issue> breaks = new ArrayList<>();
      List<Issue> gaps = new ArrayList<>();

      for (BlockPos pos : solid) {
         BlockState state = reader.getBlockState(pos);
         if (breaks.size() < limit && !survives(state, reader, pos)) {
            breaks.add(issue("breaks", pos, state, "the game would not keep this block here (missing support)"));
         } else if (gaps.size() < limit && hovers(state, reader, pos)) {
            BlockState below = reader.getBlockState(pos.below());
            gaps.add(issue("gap", pos, state, "hovers above " + name(below) + "; use a top or double slab, or a full block below"));
         }
      }

      List<Issue> out = new ArrayList<>(breaks);
      out.addAll(gaps);
      out.addAll(floating(world, reader, solid, limit));
      return out;
   }

   private static boolean survives(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      try {
         return state.canSurvive(reader, pos);
      } catch (RuntimeException needsRealWorld) {
         // A few blocks ask for light or tick data a planned world does not have.
         return true;
      }
   }

   /** Fences, walls, gates and floor torches over a block whose top sits well below them. */
   private static boolean hovers(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      boolean restsOnFloor = state.getBlock() instanceof FenceBlock
         || state.getBlock() instanceof WallBlock
         || state.getBlock() instanceof FenceGateBlock
         || state.getBlock() instanceof TorchBlock && !state.getBlock().getDescriptionId().contains("wall");
      if (!restsOnFloor) {
         return false;
      }

      BlockPos under = pos.below();
      BlockState below = reader.getBlockState(under);
      if (below.isAir()) {
         return false; // a fence over open air is a rail or a bracket; the floating check covers loose groups
      }

      VoxelShape shape = below.getCollisionShape(reader, under);
      if (shape.isEmpty()) {
         return false;
      }

      // The highest part of the block below that is under the middle of this cell.
      double top = 0;

      for (AABB box : shape.toAabbs()) {
         if (box.minX < 0.5 + EPS && box.maxX > 0.5 - EPS && box.minZ < 0.5 + EPS && box.maxZ > 0.5 - EPS) {
            top = Math.max(top, box.maxY);
         }
      }

      return top > EPS && top < 1.0 - 0.07;
   }

   /** Groups of face-connected blocks with no neighbour outside the group. */
   private static List<Issue> floating(WorldView world, AutoConnector.VirtualLevelReader reader, Set<BlockPos> solid, int limit) {
      List<Issue> out = new ArrayList<>();
      Set<BlockPos> seen = new HashSet<>();

      for (BlockPos start : solid) {
         if (out.size() >= limit) {
            break;
         }

         if (!seen.add(start)) {
            continue;
         }

         Deque<BlockPos> open = new ArrayDeque<>();
         open.add(start);
         int size = 0;
         boolean anchored = false;
         BlockPos lowest = start;

         while (!open.isEmpty()) {
            BlockPos pos = open.poll();
            size++;
            if (pos.getY() < lowest.getY()) {
               lowest = pos;
            }

            for (Direction dir : Direction.values()) {
               BlockPos next = pos.relative(dir);
               if (solid.contains(next)) {
                  if (seen.add(next)) {
                     open.add(next);
                  }
               } else if (!world.isLoaded(next)) {
                  anchored = true;
               } else {
                  BlockState other = reader.getBlockState(next);
                  if (!other.isAir() && other.getFluidState().isEmpty()) {
                     anchored = true;
                  }
               }
            }
         }

         if (!anchored) {
            out.add(issue("floating", lowest, reader.getBlockState(lowest),
               size + " connected block(s) touch nothing else; fine if intended"));
         }
      }

      return out;
   }

   private static Issue issue(String kind, BlockPos pos, BlockState state, String message) {
      return new Issue(kind, pos, name(state), message);
   }

   private static String name(BlockState state) {
      return state.typeHolder().getRegisteredName();
   }
}
