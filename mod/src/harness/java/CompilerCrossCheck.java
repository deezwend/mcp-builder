import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonParser;
import com.mcpbuilder.world.CommandPlanner;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.BlockState;

/**
 * The shape compiler predicts the corner shape of every stair. This builds its sample scene through the
 * mod's planner and the game's stair code and compares. Run tools/test_shapes.py first.
 */
final class CompilerCrossCheck {
   /** The example hall on flat ground: built, checked for support and walked in every direction. */
   private static void pavilion() throws IOException {
      System.out.println("example hall");
      Path file = Path.of(System.getProperty("blockdata")).resolveSibling("scene_pavilion.json");
      if (!Files.isRegularFile(file)) {
         Harness.check("scene_pavilion.json exists", false, "run: python tools/test_shapes.py");
         return;
      }

      var scene = JsonParser.parseString(Files.readString(file, StandardCharsets.UTF_8)).getAsJsonObject();
      Map<BlockPos, CommandPlanner.Target> wanted = new LinkedHashMap<>();
      for (JsonElement element : scene.getAsJsonArray("blocks")) {
         JsonArray row = element.getAsJsonArray();
         wanted.put(new BlockPos(row.get(0).getAsInt(), row.get(1).getAsInt(), row.get(2).getAsInt()),
            FakeWorld.target(row.get(3).getAsString()));
      }

      FakeWorld world = new FakeWorld();
      for (int x = -10; x <= 32; x++) {
         for (int z = -10; z <= 32; z++) {
            world.blocks.put(new BlockPos(x, -1, z), FakeWorld.target("minecraft:grass_block").state());
         }
      }

      CommandPlanner.Plan plan = world.build(wanted, FakeWorld.options(true));
      var issues = com.mcpbuilder.world.SupportCheck.check(world, Map.of(), wanted.keySet(), 10);
      Harness.check("nothing in the hall breaks, hovers or floats", issues.isEmpty(), issues);
      System.out.println("        (" + plan.blocks() + " blocks, " + plan.commands().size() + " commands)");

      List<String> failures = walk(world, scene.getAsJsonObject("walk"));
      Harness.check("hall and all four streets are reachable on foot, both ways", failures.isEmpty(), failures);

      // Negative control. With one door shut the player rightly goes round to another one,
      // so all four doorways get a block at head height.
      for (int i = 10; i <= 12; i++) {
         for (BlockPos pos : new BlockPos[]{new BlockPos(i, 2, 3), new BlockPos(i, 2, 19), new BlockPos(3, 2, i), new BlockPos(19, 2, i)}) {
            world.blocks.put(pos, FakeWorld.target("minecraft:stone").state());
         }
      }
      List<String> blocked = walk(world, scene.getAsJsonObject("walk"));
      Harness.check("blocks added in the doorways are reported", !blocked.isEmpty(), "walk still passed");
   }

   private static List<String> walk(FakeWorld world, com.google.gson.JsonObject request) {
      var area = new com.mcpbuilder.walk.Walker.Bounds(-9, -6, -9, 31, 30, 31);
      var bounds = new com.mcpbuilder.walk.Walker.Bounds(-5, -1, -5, 27, 12, 27);
      var walker = new com.mcpbuilder.walk.Walker(
         com.mcpbuilder.world.WalkWorld.capture(world, Map.of(), area), bounds, new com.mcpbuilder.walk.Walker.Settings());
      int[] start = ints(request.getAsJsonArray("start"));
      List<String> failures = new ArrayList<>();
      for (JsonElement element : request.getAsJsonArray("targets")) {
         var target = element.getAsJsonObject();
         int[] at = ints(target.getAsJsonArray("pos"));
         for (boolean back : new boolean[]{false, true}) {
            var result = walker.find(back ? at : start, back ? start : at);
            if (!result.reached()) {
               failures.add(target.get("name").getAsString() + (back ? " (back)" : "") + ": " + result.problem() + " "
                  + result.blockers().stream().limit(2).toList());
            }
         }
      }
      return failures;
   }

   private static int[] ints(JsonArray a) {
      return new int[]{a.get(0).getAsInt(), a.get(1).getAsInt(), a.get(2).getAsInt()};
   }

   static void run() throws IOException {
      pavilion();
      System.out.println("shape compiler against the game");
      Path file = Path.of(System.getProperty("blockdata")).resolveSibling("crosscheck.json");
      if (!Files.isRegularFile(file)) {
         Harness.check("crosscheck.json exists", false, "run: python tools/test_shapes.py");
         return;
      }

      Map<BlockPos, CommandPlanner.Target> wanted = new LinkedHashMap<>();
      Map<BlockPos, String> predicted = new LinkedHashMap<>();
      for (JsonElement element : JsonParser.parseString(Files.readString(file, StandardCharsets.UTF_8)).getAsJsonArray()) {
         JsonArray row = element.getAsJsonArray();
         BlockPos pos = new BlockPos(row.get(0).getAsInt(), row.get(1).getAsInt(), row.get(2).getAsInt());
         wanted.put(pos, FakeWorld.target(row.get(3).getAsString()));
         if (!row.get(4).getAsString().isEmpty()) {
            predicted.put(pos, row.get(4).getAsString());
         }
      }

      FakeWorld world = new FakeWorld();
      world.build(wanted, FakeWorld.options(true));
      List<String> wrong = new ArrayList<>();
      int count = 0;
      for (var e : predicted.entrySet()) {
         BlockState state = world.get(e.getKey());
         String actual = state.getBlock() instanceof StairBlock ? state.getValue(StairBlock.SHAPE).getSerializedName() : "missing";
         if (!actual.equals(e.getValue())) {
            count++;
            if (wrong.size() < 5) {
               wrong.add(e.getKey().toShortString() + " predicted " + e.getValue() + ", game " + actual);
            }
         }
      }
      Harness.check(predicted.size() + " compiled stairs take the predicted shape in the game", count == 0, count + " differ: " + wrong);
      Harness.check("every compiled block was placed", wanted.keySet().stream().noneMatch(p -> world.get(p).isAir()), null);
   }
}
