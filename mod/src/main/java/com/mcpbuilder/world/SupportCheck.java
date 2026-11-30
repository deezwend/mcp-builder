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
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.PitcherCropBlock;
import net.minecraft.world.level.block.state.properties.DoorHingeSide;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Support problems judged by the game's own rules and block shapes instead of block names.
 *
 * <ul>
 *   <li>breaks: the game says the block cannot stay there, or half of a door, tall plant or bed is missing
 *       (error);</li>
 *   <li>gap: a visible slit between two blocks that should meet, in either direction, see GapRules (warning);</li>
 *   <li>see-through: a closed in hole beside glass, see GlazingCheck (warning);</li>
 *   <li>door: a double door with swapped hinges, or halves that disagree (warning);</li>
 *   <li>stair: a step, flight or chair that faces the wrong way, see StairRules (warning);</li>
 *   <li>floating: a group of blocks that touches nothing else, which may well be intentional (warning).</li>
 * </ul>
 */
public final class SupportCheck {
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
         if (breaks.size() >= limit) {
            continue;
         }

         BlockPos partPos = Parts.partnerPos(pos, state);
         // A young pitcher plant has no upper half yet.
         if (partPos != null && !(state.getBlock() instanceof PitcherCropBlock) && world.isLoaded(partPos) && !Parts.matches(state, reader.getBlockState(partPos))) {
            breaks.add(issue("breaks", pos, state, "a lone half: the other half belongs at " + partPos.toShortString()
               + " but " + name(reader.getBlockState(partPos)) + " is there. Place the lower half (or the foot of a bed) "
               + "again with that cell free."));
         } else if (!survives(state, reader, pos)) {
            breaks.add(issue("breaks", pos, state, "the game would not keep this block here (missing support)"));
         }
      }

      for (GapRules.Finding finding : GapRules.find(reader, solid)) {
         if (gaps.size() >= limit) {
            break;
         }

         gaps.add(gapIssue(reader, finding));
      }

      List<Issue> out = new ArrayList<>(breaks);
      out.addAll(gaps);

      int doors = 0;

      for (BlockPos pos : solid) {
         BlockState state = reader.getBlockState(pos);
         if (doors < limit && state.getBlock() instanceof DoorBlock
            && state.getValue(DoorBlock.HALF) == DoubleBlockHalf.LOWER) {
            BlockState upper = reader.getBlockState(pos.above());
            if (Parts.matches(state, upper) && (upper.getValue(DoorBlock.FACING) != state.getValue(DoorBlock.FACING)
               || upper.getValue(DoorBlock.HINGE) != state.getValue(DoorBlock.HINGE)
               || upper.getValue(DoorBlock.OPEN).booleanValue() != state.getValue(DoorBlock.OPEN).booleanValue())) {
               doors++;
               out.add(issue("door", pos, state, "the two halves of this door disagree on facing, hinge or open. "
                  + "Place the lower half again."));
            }

            DoorHingeSide wanted = DoorRules.pairHinge(reader, pos);
            if (wanted != null && state.getValue(DoorBlock.HINGE) != wanted) {
               doors++;
               out.add(issue("door", pos, state, "double door with swapped hinges: both leaves open into the middle. "
                  + "This one needs hinge=" + wanted.getSerializedName() + " (both halves)."));
            }
         }
      }

      StairRules.describe(StairRules.find(reader, solid)).entrySet().stream().limit(limit)
         .forEach(e -> out.add(issue("stair", e.getKey(), reader.getBlockState(e.getKey()), e.getValue())));

      for (GlazingCheck.Hole hole : GlazingCheck.find(reader, solid, limit)) {
         String size = "about " + Math.round(hole.area() * 100) / 100.0 + " block of holes in " + hole.cells().size() + " cell(s)";
         BlockPos first = hole.cells().stream().min(java.util.Comparator.<BlockPos>comparingInt(p -> p.getY())
            .thenComparingInt(p -> p.getX()).thenComparingInt(p -> p.getZ())).orElse(hole.glass());
         out.add(issue("see-through", hole.glass(), reader.getBlockState(hole.glass()), hole.behind()
            ? "the glass set behind this opening does not cover all of it (" + size + ", from " + first.toShortString()
               + "). Carry the glass layer up and sideways until it fills the whole arch seen from the front."
            : "an enclosed opening beside this glass is not covered (" + size + "). A pane between upside down stairs does "
               + "not connect and stays a thin post. Keep the arch and put a layer of glass one block behind it that covers "
               + "the whole opening, or fill the opening with full blocks and glass without steps."));
      }
      out.addAll(floating(world, reader, solid, limit));
      return out;
   }

   private static Issue gapIssue(AutoConnector.VirtualLevelReader reader, GapRules.Finding finding) {
      BlockState lower = reader.getBlockState(finding.lower());
      BlockState upper = reader.getBlockState(finding.upper());
      String size = Math.round(finding.size() * 16) + "/16 block gap";
      String remedy = finding.fixable()
         ? " The slab at " + finding.fixPos().toShortString() + " can be made double (it was not part of this build: gap_fix=all, or place it)."
         : " Not changed automatically; adjust the design if it is not meant.";
      return finding.kind() == GapRules.Kind.HOVER
         ? issue("gap", finding.upper(), upper, "hovers: " + size + " above " + name(lower) + "." + remedy)
         : issue("gap", finding.lower(), lower, "ends short: " + size + " up to " + name(upper) + " above." + remedy);
   }

   private static boolean survives(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      try {
         return state.canSurvive(reader, pos);
      } catch (RuntimeException needsRealWorld) {
         // A few blocks ask for light or tick data a planned world does not have.
         return true;
      }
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
