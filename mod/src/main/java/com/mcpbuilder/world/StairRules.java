package com.mcpbuilder.world;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.BasePressurePlateBlock;
import net.minecraft.world.level.block.BaseRailBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.CarpetBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.WallSignBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.SlabType;
import net.minecraft.world.level.block.state.properties.StairsShape;
import net.minecraft.world.phys.AABB;

/**
 * Stairs that face the wrong way, judged from what stands around them. facing is the direction a player
 * walks up, which is also the side of a chair's back rest; that double meaning is where mistakes come from.
 *
 * <ul>
 *   <li>a flight whose steps climb against their facing;</li>
 *   <li>a single step, or a short row of them, between a floor and a floor one block higher;</li>
 *   <li>a chair whose back rest is against the table.</li>
 * </ul>
 *
 * <p>The same blocks make chairs, counters, roofs and trim, so a finding is only CERTAIN when nothing else
 * fits: a flight that joins two floors, a step with a deep floor behind it and open floor before it, a back
 * rest against a post table. Only certain findings are turned round, and only on blocks of the current build.
 * Doubtful ones are reported. Anything that looks like furniture, a roof or decoration is silent.
 *
 * <p>Which way a bench on a flat floor should look cannot be told from blocks. {@link #seats} only states
 * where each one looks, so that the author can compare it with what they meant.
 */
public final class StairRules {
   /** How deep the raised floor has to be before a step is turned, and before it is mentioned. */
   private static final int CERTAIN_DEPTH = 3;
   private static final int WARN_DEPTH = 2;
   private static final int MAX_RUN = 48;

   /** One run of stairs with the same problem. wanted is the facing they should have. */
   public record Finding(List<BlockPos> stairs, Direction wanted, boolean certain, String why) {
   }

   public record Fix(BlockPos pos, Direction from, Direction to, String why) {
   }

   private StairRules() {
   }

   public static List<Finding> find(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions) {
      List<Finding> out = new ArrayList<>();
      Set<BlockPos> done = new HashSet<>();

      for (BlockPos pos : positions) {
         if (done.contains(pos) || !plain(reader, pos)) {
            continue;
         }

         if (backwardsInFlight(reader, pos)) {
            out.add(flight(reader, pos, done));
            continue;
         }

         Finding chair = chair(reader, pos);
         if (chair != null) {
            done.add(pos);
            out.add(chair);
            continue;
         }

         Finding step = step(reader, pos, done);
         if (step != null) {
            out.add(step);
         }
      }

      return out;
   }

   /** Turns the planned stairs of every certain finding. A run with a block that is not planned is left whole. */
   public static List<Fix> apply(WorldView world, Map<BlockPos, CommandPlanner.Target> filtered) {
      Map<BlockPos, BlockState> overlay = new HashMap<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         overlay.put(e.getKey(), e.getValue().state());
      }

      List<Fix> fixes = new ArrayList<>();

      for (Finding finding : find(AutoConnector.reader(world, overlay), filtered.keySet())) {
         if (!finding.certain() || !filtered.keySet().containsAll(finding.stairs())) {
            continue;
         }

         for (BlockPos pos : finding.stairs()) {
            CommandPlanner.Target target = filtered.get(pos);
            Direction from = target.state().getValue(StairBlock.FACING);
            fixes.add(new Fix(pos, from, finding.wanted(), finding.why()));
            filtered.put(pos, new CommandPlanner.Target(target.state().setValue(StairBlock.FACING, finding.wanted()), target.explicit())
               .withProperty(StairBlock.FACING.getName()));
         }
      }

      return fixes;
   }

   /** One line for every row of stairs that stands on a floor like a seat: where its sitter looks. */
   public static List<String> seats(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions) {
      List<String> out = new ArrayList<>();
      Set<BlockPos> done = new HashSet<>();

      for (BlockPos pos : positions) {
         if (done.contains(pos) || !seatLike(reader, pos)) {
            continue;
         }

         Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);
         List<BlockPos> row = new ArrayList<>(row(reader, pos));
         row.removeIf(p -> !seatLike(reader, p));
         done.addAll(row);
         BlockPos first = row.get(0);
         BlockPos last = row.get(row.size() - 1);
         out.add(row.size() + " seat(s) at " + brackets(first) + (row.size() > 1 ? " to " + brackets(last) : "")
            + ": sitter looks " + facing.getOpposite().getSerializedName() + ", back rest on the " + facing.getSerializedName()
            + " side");
      }

      return out;
   }

   // ----------------------------------------------------------------------------------------------- flights

   /** A neighbour one up behind, or one down ahead, with the same facing: the run climbs against it. */
   private static boolean backwardsInFlight(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);
      boolean against = same(reader, pos.relative(facing.getOpposite()).above(), facing)
         || same(reader, pos.relative(facing).below(), facing);
      boolean along = same(reader, pos.relative(facing).above(), facing)
         || same(reader, pos.relative(facing.getOpposite()).below(), facing);
      return against && !along;
   }

   private static Finding flight(AutoConnector.VirtualLevelReader reader, BlockPos start, Set<BlockPos> done) {
      Direction facing = reader.getBlockState(start).getValue(StairBlock.FACING);
      Direction climbs = facing.getOpposite();
      BlockPos bottom = start;

      for (int i = 0; i < MAX_RUN && same(reader, bottom.relative(facing).below(), facing); i++) {
         bottom = bottom.relative(facing).below();
      }

      List<BlockPos> run = new ArrayList<>();
      BlockPos at = bottom;
      boolean walkable = true;

      while (run.size() < MAX_RUN && same(reader, at, facing) && backwardsInFlight(reader, at)) {
         run.add(at);
         done.add(at);
         walkable &= headroom(reader, at);
         at = at.relative(climbs).above();
      }

      if (run.isEmpty()) {
         done.add(start);
         run.add(start);
         walkable = false;
      }

      BlockPos top = run.get(run.size() - 1);
      // It is a staircase, not a roof or an ornament, when a floor meets it at both ends.
      boolean joinsFloors = walkable && floorAt(reader, run.get(0).relative(facing)) && highAt(reader, top.relative(climbs));
      return new Finding(run, climbs, joinsFloors, "the run climbs toward " + climbs.getSerializedName()
         + " but its stairs face " + facing.getSerializedName());
   }

   // ----------------------------------------------------------------------------------------------- chairs

   private static Finding chair(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);
      if (!floorTop(reader, pos.below())) {
         return null;
      }

      BlockPos behind = pos.relative(facing);
      BlockPos before = pos.relative(facing.getOpposite());
      if (postTable(reader, behind) && !postTable(reader, before)) {
         return new Finding(List.of(pos), facing.getOpposite(), true,
            "a chair with its back rest against the table: the sitter looks away from it");
      }

      // A slab can be a shelf or a sill; two chairs backing onto the same one make it a table.
      if (topSlab(reader, behind)) {
         BlockPos other = behind.relative(facing);
         if (same(reader, other, facing.getOpposite())) {
            return new Finding(List.of(pos), facing.getOpposite(), false,
               "two chairs have their back rests against the same slab table");
         }
      }

      return null;
   }

   private static boolean postTable(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      Block top = reader.getBlockState(pos.above()).getBlock();
      return reader.getBlockState(pos).getBlock() instanceof FenceBlock
         && (top instanceof CarpetBlock || top instanceof BasePressurePlateBlock);
   }

   private static boolean topSlab(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      return state.getBlock() instanceof SlabBlock && state.getValue(SlabBlock.TYPE) == SlabType.TOP;
   }

   // ----------------------------------------------------------------------------------------------- steps

   /** How many cells of raised floor lie behind a stair that would be a step if it faced the other way. */
   private static int reversedDepth(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);
      if (!floorTop(reader, pos.below()) || !headroom(reader, pos) || !floorAt(reader, pos.relative(facing))) {
         return 0;
      }

      return depth(reader, pos, facing.getOpposite(), CERTAIN_DEPTH);
   }

   private static int depth(AutoConnector.VirtualLevelReader reader, BlockPos pos, Direction way, int max) {
      int depth = 0;

      while (depth < max && highAt(reader, pos.relative(way, depth + 1))) {
         depth++;
      }

      return depth;
   }

   /** Signs of seating: a chair on the other side of the raised surface, or more rows behind this one. */
   private static boolean furnitureAround(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);
      Direction climbs = facing.getOpposite();

      for (int k = 2; k <= 6; k++) {
         BlockPos far = pos.relative(climbs, k);
         if (same(reader, far, climbs)) {
            return true;
         }

         if (!highAt(reader, far)) {
            break;
         }
      }

      return same(reader, pos.relative(facing, 2), facing) || same(reader, pos.relative(facing, 3), facing);
   }

   /** A row is judged as one: side by side stairs are one step, bench or table side. */
   private static Finding step(AutoConnector.VirtualLevelReader reader, BlockPos pos, Set<BlockPos> done) {
      List<BlockPos> row = row(reader, pos);
      done.addAll(row);
      Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);
      Direction side = facing.getClockWise();
      if (armrest(reader, row.get(0).relative(side.getOpposite())) || armrest(reader, row.get(row.size() - 1).relative(side))) {
         return null;
      }

      List<BlockPos> wrong = new ArrayList<>();
      boolean certain = true;

      for (BlockPos at : row) {
         if (backwardsInFlight(reader, at)) {
            return null;
         }

         int depth = reversedDepth(reader, at);
         if (depth > 0 && furnitureAround(reader, at)) {
            return null;
         }

         if (depth >= WARN_DEPTH) {
            wrong.add(at);
         }

         certain &= depth >= CERTAIN_DEPTH && floorAt(reader, at.relative(facing, 2));
      }

      if (wrong.isEmpty()) {
         return null;
      }

      return new Finding(wrong, facing.getOpposite(), certain, "a step between a floor and a floor one block higher toward "
         + facing.getOpposite().getSerializedName() + ", facing away from the higher one");
   }

   /** The stairs side by side with this one that face the same way, from one end to the other. */
   private static List<BlockPos> row(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);
      Direction side = facing.getClockWise();
      BlockPos first = pos;

      for (int i = 0; i < MAX_RUN && same(reader, first.relative(side.getOpposite()), facing); i++) {
         first = first.relative(side.getOpposite());
      }

      List<BlockPos> out = new ArrayList<>();

      for (BlockPos at = first; out.size() < MAX_RUN && same(reader, at, facing); at = at.relative(side)) {
         out.add(at);
      }

      return out;
   }

   private static boolean armrest(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      return state.getBlock() instanceof WallSignBlock
         || state.getBlock() instanceof TrapDoorBlock && state.getValue(TrapDoorBlock.OPEN);
   }

   private static boolean seatLike(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      if (!plain(reader, pos) || !floorTop(reader, pos.below()) || !headroom(reader, pos)) {
         return false;
      }

      Direction facing = reader.getBlockState(pos).getValue(StairBlock.FACING);

      for (Direction way : new Direction[]{facing, facing.getOpposite()}) {
         // A floor above on either side makes it a step, a stair diagonally a flight or a roof.
         if (depth(reader, pos, way, WARN_DEPTH) >= WARN_DEPTH || stair(reader, pos.relative(way).above())
            || stair(reader, pos.relative(way).below())) {
            return false;
         }
      }

      BlockPos before = pos.relative(facing.getOpposite());
      return floorAt(reader, before) || postTable(reader, before);
   }

   // ----------------------------------------------------------------------------------------------- blocks

   private static boolean stair(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      return reader.getBlockState(pos).getBlock() instanceof StairBlock;
   }

   /** A right way up stair that is, and stays, straight. Corners belong to roofs and turning flights. */
   private static boolean plain(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      if (!(state.getBlock() instanceof StairBlock) || state.getValue(StairBlock.HALF) != Half.BOTTOM
         || state.getValue(StairBlock.SHAPE) != StairsShape.STRAIGHT) {
         return false;
      }

      Direction facing = state.getValue(StairBlock.FACING);

      for (Direction way : new Direction[]{facing, facing.getOpposite()}) {
         BlockState other = reader.getBlockState(pos.relative(way));
         if (other.getBlock() instanceof StairBlock && other.getValue(StairBlock.HALF) == Half.BOTTOM
            && other.getValue(StairBlock.FACING).getAxis() != facing.getAxis()) {
            return false;
         }
      }

      return true;
   }

   private static boolean same(AutoConnector.VirtualLevelReader reader, BlockPos pos, Direction facing) {
      BlockState state = reader.getBlockState(pos);
      return state.getBlock() instanceof StairBlock && state.getValue(StairBlock.HALF) == Half.BOTTOM
         && state.getValue(StairBlock.FACING) == facing;
   }

   private static boolean headroom(AutoConnector.VirtualLevelReader reader, BlockPos stair) {
      return clear(reader, stair.above()) && open(reader, stair.above(2));
   }

   /** A player can walk through this cell at foot height: nothing in it but what lies flat on a floor, or a door. */
   private static boolean clear(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      Block block = state.getBlock();
      return state.isAir() || block instanceof CarpetBlock || block instanceof BasePressurePlateBlock
         || block instanceof BaseRailBlock || opensByHand(block);
   }

   /** Nothing to bump into at head height. */
   private static boolean open(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      return opensByHand(state.getBlock()) || state.getCollisionShape(reader, pos).isEmpty();
   }

   private static boolean opensByHand(Block block) {
      return block instanceof FenceGateBlock || block instanceof DoorBlock door && door.type().canOpenByHand();
   }

   /** The top of this block can be walked on across the whole cell. */
   private static boolean floorTop(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      for (AABB box : reader.getBlockState(pos).getCollisionShape(reader, pos).toAabbs()) {
         if (wholeCell(box) && box.maxY >= 0.875 && box.maxY <= 1.0) {
            return true;
         }
      }

      return Block.isFaceFull(reader.getBlockState(pos).getCollisionShape(reader, pos), Direction.UP);
   }

   /** Solid from the bottom up like building material: not a thin table top, a hedge or a piece of furniture. */
   private static boolean ground(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState state = reader.getBlockState(pos);
      if (state.hasBlockEntity() || state.getBlock() instanceof LeavesBlock || GapRules.isFurniture(state)) {
         return false;
      }

      for (AABB box : state.getCollisionShape(reader, pos).toAabbs()) {
         if (wholeCell(box) && box.minY <= 1.0E-4 && box.maxY >= 0.875 && box.maxY <= 1.0) {
            return true;
         }
      }

      return false;
   }

   private static boolean wholeCell(AABB box) {
      return box.minX <= 1.0E-4 && box.minZ <= 1.0E-4 && box.maxX >= 0.9999 && box.maxZ >= 0.9999;
   }

   /** A player can stand at the level of this cell, on the block below. */
   private static boolean floorAt(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      return clear(reader, pos) && open(reader, pos.above()) && floorTop(reader, pos.below());
   }

   /** This cell is floor material and a player can stand on top of it. */
   private static boolean highAt(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      return ground(reader, pos) && clear(reader, pos.above()) && open(reader, pos.above(2));
   }

   private static String brackets(BlockPos pos) {
      return "[" + pos.getX() + ", " + pos.getY() + ", " + pos.getZ() + "]";
   }

   /** Rows of findings as one line each, for reports. */
   static Map<BlockPos, String> describe(List<Finding> findings) {
      Map<BlockPos, String> out = new LinkedHashMap<>();

      for (Finding finding : findings) {
         out.put(finding.stairs().get(0), finding.stairs().size() + " stair(s) look the wrong way: " + finding.why()
            + ". Use facing=" + finding.wanted().getSerializedName() + (finding.certain() ? "." : " if that is not meant."));
      }

      return out;
   }
}
