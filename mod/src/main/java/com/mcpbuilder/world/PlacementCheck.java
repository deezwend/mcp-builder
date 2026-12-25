package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.FluidState;

/** Compares the world with what a build meant to place. Sent commands are not placed blocks. */
public final class PlacementCheck {
   public static final int MAX_EXAMPLES = 12;

   private PlacementCheck() {
   }

   /**
    * @param wrong             cells where the planned block did not land
    * @param stateDifferences  landed cells whose block or non-fluid properties are not exactly the planned state.
    *                          Informational: the plan also carries properties nobody asked for, and the game moves some on.
    * @param liquidDifferences landed cells whose fluid is not the planned one: water in dug-out air, lost waterlogging,
    *                          another level. Informational. A cell can count in both.
    */
   public record Result(
      int checked, int wrong, int unloaded, List<String> examples,
      int stateDifferences, List<String> stateExamples, int liquidDifferences, List<String> liquidExamples
   ) {
      public Result(int checked, int wrong, int unloaded, List<String> examples) {
         this(checked, wrong, unloaded, examples, 0, List.of(), 0, List.of());
      }

      public JsonObject toJson() {
         JsonObject o = new JsonObject();
         o.addProperty("checked", this.checked);
         o.addProperty("wrong", this.wrong);
         o.addProperty("unloaded", this.unloaded);
         addExamples(o, "examples", this.examples);
         if (this.stateDifferences > 0) {
            o.addProperty("state_differences", this.stateDifferences);
            addExamples(o, "state_examples", this.stateExamples);
         }

         if (this.liquidDifferences > 0) {
            o.addProperty("liquid_differences", this.liquidDifferences);
            addExamples(o, "liquid_examples", this.liquidExamples);
         }

         return o;
      }

      private static void addExamples(JsonObject o, String key, List<String> examples) {
         if (!examples.isEmpty()) {
            JsonArray list = new JsonArray();
            examples.forEach(list::add);
            o.add(key, list);
         }
      }
   }

   public static Result compare(WorldView world, Map<BlockPos, BlockState> expected) {
      return compare(world, expected, null);
   }

   /** @param wrongCells receives every cell where the planned block did not land, with the planned state; may be null */
   public static Result compare(WorldView world, Map<BlockPos, BlockState> expected, Map<BlockPos, BlockState> wrongCells) {
      int checked = 0;
      int wrong = 0;
      int unloaded = 0;
      int states = 0;
      int liquids = 0;
      List<String> examples = new ArrayList<>();
      List<String> stateExamples = new ArrayList<>();
      List<String> liquidExamples = new ArrayList<>();

      for (Map.Entry<BlockPos, BlockState> e : expected.entrySet()) {
         BlockPos pos = e.getKey();
         if (!world.isLoaded(pos)) {
            unloaded++;
            continue;
         }

         checked++;
         BlockState planned = e.getValue();
         BlockState now = world.get(pos);
         if (!landed(now, planned)) {
            wrong++;
            if (wrongCells != null) {
               wrongCells.put(pos, planned);
            }

            if (examples.size() < MAX_EXAMPLES) {
               examples.add(at(pos) + "planned " + name(planned) + ", found " + name(now));
            }
         } else if (now != planned) {
            if (now.getFluidState() != planned.getFluidState()) {
               liquids++;
               if (liquidExamples.size() < MAX_EXAMPLES) {
                  liquidExamples.add(at(pos) + name(planned) + " planned with " + fluid(planned.getFluidState())
                     + ", found " + name(now) + " with " + fluid(now.getFluidState()));
               }
            }

            String difference = stateDifference(now, planned);
            if (difference != null) {
               states++;
               if (stateExamples.size() < MAX_EXAMPLES) {
                  stateExamples.add(at(pos) + difference);
               }
            }
         }
      }

      return new Result(checked, wrong, unloaded, examples, states, stateExamples, liquids, liquidExamples);
   }

   /** The planned block is there. Its state may have moved on (connections, an opened door), so only the block counts. */
   public static boolean landed(BlockState now, BlockState planned) {
      if (now.getBlock() == planned.getBlock()) {
         return true;
      }

      // Water running back into a hole that was just dug is not a failed command.
      if (planned.isAir()) {
         return now.isAir() || now.getBlock() instanceof LiquidBlock;
      }

      return UndoRules.sameMaterial(now.getBlock(), planned.getBlock());
   }

   /** How a landed block differs from the plan apart from its fluid, or null. */
   private static String stateDifference(BlockState now, BlockState planned) {
      if (now.getBlock() != planned.getBlock()) {
         // air for cave air is no difference, and liquid in planned air is a liquid difference
         return planned.isAir() ? null : "planned " + name(planned) + ", found " + name(now);
      }

      if (now.getBlock() instanceof LiquidBlock) {
         return null;
      }

      StringBuilder out = new StringBuilder();
      for (Property<?> p : planned.getProperties()) {
         if (p != BlockStateProperties.WATERLOGGED && !now.getValue(p).equals(planned.getValue(p))) {
            out.append(out.isEmpty() ? name(planned) + ": " : ", ")
               .append(p.getName()).append(" planned ").append(valueName(planned, p)).append(", found ").append(valueName(now, p));
         }
      }

      return out.isEmpty() ? null : out.toString();
   }

   private static <T extends Comparable<T>> String valueName(BlockState state, Property<T> property) {
      return property.getName(state.getValue(property));
   }

   private static String fluid(FluidState fluid) {
      if (fluid.isEmpty()) {
         return "no fluid";
      }

      String id = fluid.typeHolder().getRegisteredName().replace("minecraft:", "");
      return fluid.isSource() ? id + " source" : id + " amount " + fluid.getAmount();
   }

   private static String at(BlockPos pos) {
      return pos.getX() + " " + pos.getY() + " " + pos.getZ() + ": ";
   }

   private static String name(BlockState state) {
      return state.typeHolder().getRegisteredName().replace("minecraft:", "");
   }
}
