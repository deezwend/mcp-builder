import com.mcpbuilder.world.CommandPlanner;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;

/** Does the world after the commands equal what was planned? */
final class ConnectionChecks {
   private static final String FENCE = "minecraft:oak_fence";
   private static final String WALL = "minecraft:cobblestone_wall";

   static void run() {
      System.out.println("connections");
      fenceShapes();
      stairsAndGate();
      authoredValuesSurvive();
      filteredBuildUpdatesNeighbours();
      wallColumnCascades();
      randomScenes();
   }

   private static BlockPos at(int x, int y, int z) {
      return new BlockPos(x, y, z);
   }

   private static String show(FakeWorld world, BlockPos pos) {
      return BlockStateParser.serialize(world.get(pos));
   }

   private static void has(String name, FakeWorld world, BlockPos pos, String... parts) {
      String state = show(world, pos);
      boolean ok = true;
      for (String part : parts) {
         ok &= state.contains(part);
      }
      Harness.check(name, ok, state);
   }

   private static void fenceShapes() {
      FakeWorld world = new FakeWorld();
      world.build(FakeWorld.wanted(
         at(0, 0, 0), FENCE, at(1, 0, 0), FENCE, at(2, 0, 0), FENCE, at(2, 0, 1), FENCE, at(1, 0, 1), FENCE
      ), FakeWorld.options(true));
      has("fence line end connects one way", world, at(0, 0, 0), "east=true", "west=false", "south=false");
      has("fence T joins three ways", world, at(1, 0, 0), "east=true", "west=true", "south=true", "north=false");
      has("fence corner", world, at(2, 0, 0), "west=true", "south=true", "east=false");
   }

   private static void stairsAndGate() {
      FakeWorld world = new FakeWorld();
      world.build(FakeWorld.wanted(
         at(0, 0, 0), "minecraft:oak_stairs[facing=east]",
         at(1, 0, 0), "minecraft:oak_stairs[facing=south]",
         at(10, 0, 0), WALL,
         at(11, 0, 0), "minecraft:oak_fence_gate[facing=north]",
         at(12, 0, 0), WALL
      ), FakeWorld.options(true));
      String first = show(world, at(0, 0, 0));
      Harness.check("stair corner shape is computed", !first.contains("shape=straight"), first);
      has("gate between walls sits in the wall", world, at(11, 0, 0), "in_wall=true");
      has("wall connects to the gate", world, at(10, 0, 0), "east=low");
   }

   private static void authoredValuesSurvive() {
      for (boolean strict : new boolean[]{false, true}) {
         FakeWorld world = new FakeWorld();
         // The author wants this fence disconnected on its east side although another fence follows it.
         CommandPlanner.Plan plan = world.build(FakeWorld.wanted(
            at(0, 0, 0), FENCE + "[east=false]", at(1, 0, 0), FENCE, at(1, 1, 0), "minecraft:stone"
         ), FakeWorld.options(strict));
         String state = show(world, at(0, 0, 0));
         if (strict) {
            Harness.check("strict keeps an authored connection", state.contains("east=false"), state);
            int firstStrict = -1;
            int lastPlain = -1;
            for (int i = 0; i < plan.commands().size(); i++) {
               if (plan.commands().get(i).endsWith(" strict")) {
                  firstStrict = firstStrict < 0 ? i : firstStrict;
               } else {
                  lastPlain = i;
               }
            }
            Harness.check("strict commands are sent last", firstStrict > lastPlain, plan.commands());
         } else {
            System.out.println("        (without strict the authored value ends up as: "
               + (state.contains("east=false") ? "kept" : "overwritten") + ")");
         }
      }
   }

   private static void filteredBuildUpdatesNeighbours() {
      FakeWorld world = new FakeWorld();
      world.build(FakeWorld.wanted(at(0, 0, 0), FENCE), FakeWorld.options(true));
      CommandPlanner.Options options = FakeWorld.options(true);
      options.replaceFilter = BlockState::isAir;
      CommandPlanner.Plan plan = world.build(FakeWorld.wanted(at(1, 0, 0), FENCE), options);
      has("existing fence connects during a filtered build", world, at(0, 0, 0), "east=true");
      Harness.check("neighbour is reported and undoable",
         plan.neighbourUpdates().contains(at(0, 0, 0)) && plan.previous().containsKey(at(0, 0, 0)), plan.neighbourUpdates());
   }

   private static void wallColumnCascades() {
      FakeWorld world = new FakeWorld();
      world.build(FakeWorld.wanted(
         at(0, 0, 0), WALL, at(1, 0, 0), WALL, at(0, 1, 0), WALL, at(1, 1, 0), WALL
      ), FakeWorld.options(true));
      has("stacked wall below is tall", world, at(0, 0, 0), "east=tall");
      // Only the upper right wall is removed: the lower left one is not next to it.
      CommandPlanner.Plan plan = CommandPlanner.plan(world, FakeWorld.wanted(at(1, 1, 0), "minecraft:air"), FakeWorld.options(true));
      world.execute(plan);
      has("upper wall disconnects", world, at(0, 1, 0), "east=none");
      has("wall below it is recomputed too", world, at(0, 0, 0), "east=low");
      Harness.check("indirect neighbour is part of the plan", plan.toPlace().containsKey(at(0, 0, 0)), plan.toPlace().keySet());
   }

   private static final String[] PIECES = {
      "minecraft:air", "minecraft:stone", "minecraft:glass", "minecraft:oak_leaves", FENCE, "minecraft:nether_brick_fence", WALL,
      "minecraft:stone_brick_wall", "minecraft:iron_bars", "minecraft:glass_pane", "minecraft:oak_stairs[facing=north]",
      "minecraft:oak_stairs[facing=south]", "minecraft:oak_stairs[facing=east]", "minecraft:oak_stairs[facing=west]",
      "minecraft:oak_stairs[facing=east,half=top]", "minecraft:oak_stairs[facing=north,half=top]",
      "minecraft:oak_fence_gate[facing=north]", "minecraft:oak_fence_gate[facing=east]", "minecraft:stone_slab",
      "minecraft:oak_trapdoor[facing=north,open=true]", "minecraft:torch", "minecraft:lantern",
      "minecraft:stone_slab[type=top]", "minecraft:oak_slab[type=bottom]", "minecraft:stone_slab[type=top]",
      "minecraft:lantern[hanging=true]", "minecraft:iron_chain", "minecraft:chest",
   };

   /** Random existing worlds with random builds on top; the executed world must match the plan exactly. */
   private static void randomScenes() {
      int scenes = Integer.getInteger("scenes", 20000);
      int wrongStrict = 0;
      int wrongUndo = 0;
      String undoExample = null;
      String example = null;
      Random random = new Random(20261129);

      for (int n = 0; n < scenes; n++) {
         FakeWorld world = new FakeWorld();
         world.build(scene(random, 18), FakeWorld.options(true));
         Map<BlockPos, BlockState> before = new HashMap<>(world.blocks);

         CommandPlanner.Options options = FakeWorld.options(true);
         if (n % 3 == 0) {
            options.replaceFilter = BlockState::isAir;
         }
         CommandPlanner.Plan plan = CommandPlanner.plan(world, scene(random, 14), options);
         world.execute(plan);

         Map<BlockPos, BlockState> expected = new HashMap<>(before);
         plan.toPlace().forEach((pos, target) -> {
            if (target.state().isAir()) {
               expected.remove(pos);
            } else {
               expected.put(pos, target.state());
            }
         });
         List<String> differences = differences(expected, world.blocks);
         if (!differences.isEmpty()) {
            wrongStrict++;
            example = example == null ? "scene " + n + ": " + differences : example;
         }

         FakeWorld restored = world;
         restored.run(CommandPlanner.restoreCommands(plan.previous(), true));
         List<String> left = differences(before, restored.blocks);
         if (!left.isEmpty()) {
            wrongUndo++;
            undoExample = undoExample == null ? "scene " + n + " (expected vs got): " + left : undoExample;
         }
      }

      Harness.check(scenes + " random builds end up exactly as planned", wrongStrict == 0, wrongStrict + " differ; " + example);
      Harness.check(scenes + " random builds undo exactly", wrongUndo == 0, wrongUndo + " differ; " + undoExample);
   }

   private static Map<BlockPos, CommandPlanner.Target> scene(Random random, int count) {
      Map<BlockPos, CommandPlanner.Target> map = new LinkedHashMap<>();
      for (int i = 0; i < count; i++) {
         BlockPos pos = new BlockPos(random.nextInt(5), random.nextInt(3), random.nextInt(5));
         map.put(pos, FakeWorld.target(PIECES[random.nextInt(PIECES.length)]));
      }
      return map;
   }

   private static List<String> differences(Map<BlockPos, BlockState> expected, Map<BlockPos, BlockState> actual) {
      List<String> out = new ArrayList<>();
      java.util.Set<BlockPos> all = new java.util.HashSet<>(expected.keySet());
      all.addAll(actual.keySet());
      for (BlockPos pos : all) {
         if (expected.get(pos) != actual.get(pos) && out.size() < 3) {
            out.add(pos.toShortString() + " planned=" + expected.get(pos) + " got=" + actual.get(pos));
         }
      }
      return out;
   }
}
