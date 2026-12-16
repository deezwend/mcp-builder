package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.state.BlockState;

/** Compares the world with what a build meant to place. Sent commands are not placed blocks. */
public final class PlacementCheck {
   public static final int MAX_EXAMPLES = 12;

   private PlacementCheck() {
   }

   public record Result(int checked, int wrong, int unloaded, List<String> examples) {
      public JsonObject toJson() {
         JsonObject o = new JsonObject();
         o.addProperty("checked", this.checked);
         o.addProperty("wrong", this.wrong);
         o.addProperty("unloaded", this.unloaded);
         if (!this.examples.isEmpty()) {
            JsonArray list = new JsonArray();
            this.examples.forEach(list::add);
            o.add("examples", list);
         }

         return o;
      }
   }

   public static Result compare(WorldView world, Map<BlockPos, BlockState> expected) {
      int checked = 0;
      int wrong = 0;
      int unloaded = 0;
      List<String> examples = new ArrayList<>();

      for (Map.Entry<BlockPos, BlockState> e : expected.entrySet()) {
         BlockPos pos = e.getKey();
         if (!world.isLoaded(pos)) {
            unloaded++;
            continue;
         }

         checked++;
         BlockState now = world.get(pos);
         if (!landed(now, e.getValue())) {
            wrong++;
            if (examples.size() < MAX_EXAMPLES) {
               examples.add(pos.getX() + " " + pos.getY() + " " + pos.getZ() + ": planned " + name(e.getValue()) + ", found " + name(now));
            }
         }
      }

      return new Result(checked, wrong, unloaded, examples);
   }

   /** The planned block is there. Its state may have moved on (connections, an opened door), so only the block counts. */
   static boolean landed(BlockState now, BlockState planned) {
      if (now.getBlock() == planned.getBlock()) {
         return true;
      }

      // Water running back into a hole that was just dug is not a failed command.
      if (planned.isAir()) {
         return now.isAir() || now.getBlock() instanceof LiquidBlock;
      }

      return UndoRules.sameMaterial(now.getBlock(), planned.getBlock());
   }

   private static String name(BlockState state) {
      return state.typeHolder().getRegisteredName().replace("minecraft:", "");
   }
}
