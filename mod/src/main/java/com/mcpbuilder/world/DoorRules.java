package com.mcpbuilder.world;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoorHingeSide;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;

/**
 * Hinges of double doors. Two doors side by side facing the same way must have their hinges on the
 * outside, so that they swing against the frame. With swapped hinges both leaves swing into the middle and
 * stand there like a post. The game picks this when a player places the second door; commands do not.
 */
public final class DoorRules {
   public record Fix(BlockPos pos, DoorHingeSide to) {
   }

   private DoorRules() {
   }

   /**
    * The hinge the door at pos needs as half of a pair, or null when it is not one: a single door, a run of
    * three or more, or neighbours facing another way are left as written.
    */
   public static DoorHingeSide pairHinge(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      BlockState door = reader.getBlockState(pos);
      if (!(door.getBlock() instanceof DoorBlock)) {
         return null;
      }

      // The lower half decides for both, so that a broken neighbour cannot give them different hinges.
      if (door.getValue(DoorBlock.HALF) == DoubleBlockHalf.UPPER && Parts.matches(door, reader.getBlockState(pos.below()))) {
         return pairHinge(reader, pos.below());
      }

      Direction facing = door.getValue(DoorBlock.FACING);
      Direction left = facing.getCounterClockWise();
      boolean partnerLeft = partner(reader, pos.relative(left), door);
      boolean partnerRight = partner(reader, pos.relative(left.getOpposite()), door);
      if (partnerLeft == partnerRight) {
         return null;
      }

      Direction toward = partnerLeft ? left : left.getOpposite();
      if (partner(reader, pos.relative(toward, 2), door)) {
         return null;
      }

      // The game's own rule: a door with a door on its left hinges on the right, and the other way round.
      return partnerLeft ? DoorHingeSide.RIGHT : DoorHingeSide.LEFT;
   }

   private static boolean partner(AutoConnector.VirtualLevelReader reader, BlockPos pos, BlockState door) {
      BlockState other = reader.getBlockState(pos);
      return other.getBlock() instanceof DoorBlock
         && other.getValue(DoorBlock.FACING) == door.getValue(DoorBlock.FACING)
         && other.getValue(DoorBlock.HALF) == door.getValue(DoorBlock.HALF);
   }

   /** Corrects the hinges of planned doors; doors already in the world are not changed. */
   public static List<Fix> apply(WorldView world, Map<BlockPos, CommandPlanner.Target> filtered) {
      Map<BlockPos, BlockState> overlay = new HashMap<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         overlay.put(e.getKey(), e.getValue().state());
      }

      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, overlay);
      List<Fix> fixes = new ArrayList<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         DoorHingeSide wanted = pairHinge(reader, e.getKey());
         if (wanted == null) {
            continue;
         }

         CommandPlanner.Target target = e.getValue();
         BlockState state = target.state();
         if (state.getValue(DoorBlock.HINGE) != wanted) {
            fixes.add(new Fix(e.getKey(), wanted));
         }

         // The hinge has to be written into the command even when it is the default.
         e.setValue(new CommandPlanner.Target(state.setValue(DoorBlock.HINGE, wanted), target.explicit())
            .withProperty(DoorBlock.HINGE.getName()));
      }

      return fixes;
   }
}
