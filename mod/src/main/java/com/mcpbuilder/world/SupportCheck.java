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
 *   <li>disconnected: fences, walls, bars or panes that only touch at a corner, see CornerRules (error);</li>
 *   <li>doorway: a thin block over or beside a door, see DoorwayRules (error);</li>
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

            Direction through = state.getValue(DoorBlock.FACING);
            if (sideways(reader, pos, through)) {
               doors++;
               out.add(issue("door", pos, state, "this door stands sideways: there is wall in front of and behind it and the "
                  + "passage runs " + through.getClockWise().getSerializedName() + "-" + through.getCounterClockWise().getSerializedName()
                  + ". Closed it can be walked past, open it blocks the way. Turn both halves to facing="
                  + through.getClockWise().getSerializedName() + " or " + through.getCounterClockWise().getSerializedName() + "."));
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
         if (hole.kind() == GlazingCheck.Kind.MIXED_GLASS) {
            out.add(issue("glazing", hole.glass(), reader.getBlockState(hole.glass()),
               "a glass_pane and a full glass block are mixed in the same window plane at " + hole.glass().toShortString()
                  + ", causing a jagged depth step. Use one glass type consistently across the opening."));
            continue;
         }

         String size = "about " + Math.round(hole.area() * 100) / 100.0 + " block of holes in " + hole.cells().size() + " cell(s)";
         java.util.Comparator<BlockPos> order = java.util.Comparator.<BlockPos>comparingInt(BlockPos::getY)
            .thenComparingInt(BlockPos::getX).thenComparingInt(BlockPos::getZ);
         BlockPos first = hole.cells().stream().min(order).orElse(hole.glass());
         BlockPos last = hole.cells().stream().max(order).orElse(first);
         String span = first.equals(last) ? first.toShortString() : first.toShortString() + ".." + last.toShortString();

         String msg = switch (hole.kind()) {
            case GLAZING_BEHIND -> "the glass set behind this opening does not cover all of it (" + size + ", at " + span
               + "). Carry the glass layer at " + (hole.backingPlane() != null ? hole.backingPlane().toShortString() : "the backing plane")
               + " up and sideways until it covers those cells.";
            case GLAZING_SAME_LAYER -> isDoorSidelightPane(reader, hole)
               ? "glass_pane does not connect to doors (" + size + ", at " + span
                  + "). Use full glass blocks beside doors or separate them with a full block pillar."
               : "an enclosed opening beside this glass is not covered (" + size + ", at " + span
                  + "). Neither a glass_pane nor a full glass block in the same layer seals an adjacent stair/slab cutout. "
                  + "Use build_window (window), place a full glass layer 1 block behind the opening, or move the arch stairs 1 block outward as exterior trim.";
            case WALL_SLIT -> "a stair or slab embedded in a 1-block-thick wall leaves an enclosed through-hole (" + size
               + ", at " + span + "). Add a solid or glass backing layer 1 block behind it, move the decorative stairs 1 block outward as exterior trim, or replace with full blocks.";
            case MIXED_GLASS -> "";
         };
         out.add(issue("see-through", hole.glass(), reader.getBlockState(hole.glass()), msg));
      }
      for (CornerRules.Gap gap : CornerRules.find(reader, solid).stream().limit(limit).toList()) {
         String remedy = gap.corner() == null
            ? " Free one of the two cells beside both and put the same block there."
            : " Put the same block at " + gap.corner().toShortString() + ".";
         out.add(issue("disconnected", gap.a(), reader.getBlockState(gap.a()), "touches the block at " + gap.b().toShortString()
            + " only at a corner, and the game never connects diagonally." + remedy));
      }

      for (DoorwayRules.Finding finding : DoorwayRules.find(reader, solid).stream().limit(limit).toList()) {
         BlockState state = reader.getBlockState(finding.pos());
         out.add(finding.certain()
            ? issue("doorway", finding.pos(), state, "a thin block at a door stands in the middle of its cell while the door "
               + "stands at the edge, so there is a gap to see through. Use a full wall block or full glass here.")
            : issue("door", finding.pos(), state, "bars on both sides of a door: fine for a cage. In a wall use full blocks, "
               + "or a gap shows beside the door."));
      }

      out.addAll(floating(world, reader, solid, limit));
      return out;
   }

   /** Wall on both sides the door faces and none on the two sides it should be framed by. */
   private static boolean sideways(AutoConnector.VirtualLevelReader reader, BlockPos pos, Direction facing) {
      return wall(reader, pos.relative(facing)) && wall(reader, pos.relative(facing.getOpposite()))
         && !wall(reader, pos.relative(facing.getClockWise())) && !wall(reader, pos.relative(facing.getCounterClockWise()));
   }

   private static boolean wall(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      return !(state.getBlock() instanceof DoorBlock) && state.isCollisionShapeFullBlock(reader, pos);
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

   private static boolean isDoorSidelightPane(AutoConnector.VirtualLevelReader reader, GlazingCheck.Hole hole) {
      if (!GlazingCheck.isGlassPane(reader.getBlockState(hole.glass()))) {
         return false;
      }
      Direction posU = hole.across() == Direction.Axis.X ? Direction.EAST : Direction.SOUTH;
      for (BlockPos cell : hole.cells()) {
         BlockState cs = reader.getBlockState(cell);
         if (!GlazingCheck.isGlassPane(cs) && !GlazingCheck.isFullGlass(cs)) {
            return false;
         }
         if (reader.getBlockState(cell.relative(posU)).getBlock() instanceof DoorBlock
            || reader.getBlockState(cell.relative(posU.getOpposite())).getBlock() instanceof DoorBlock) {
            return true;
         }
      }
      return false;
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
