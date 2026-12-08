import com.mcpbuilder.walk.Walker;
import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.LightSurvey;
import com.mcpbuilder.world.SupportCheck;
import com.mcpbuilder.world.WalkWorld;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;

/** The faults the luxury restaurant test turned up: holes beside glass, walks past holes, light. */
final class RoundTwoChecks {
   static void run() {
      System.out.println("glazing: the restaurant entrance as it was built, and repaired");
      restaurantEntrance();
      System.out.println("glazing: ordinary windows and open designs");
      glazing();
      System.out.println("walking past holes");
      holes();
      System.out.println("light survey");
      light();
      System.out.println("double doors");
      doubleDoors();
      System.out.println("two part blocks: both halves arrive");
      twoParts();
      System.out.println("fence posts and version");
      fencePosts();
      version();
   }

   /** Judged by the real shapes: opened, the two leaves of a pair must leave the middle of the doorway free. */
   private static void doubleDoors() {
      for (net.minecraft.core.Direction facing : net.minecraft.core.Direction.Plane.HORIZONTAL) {
         for (String[] hinges : new String[][]{{"left", "right"}, {"right", "left"}, {"left", "left"}, {"right", "right"}}) {
            net.minecraft.core.Direction across = facing.getClockWise();
            BlockPos a = at(5, 0, 5);
            BlockPos b = a.relative(across);
            FakeWorld world = new FakeWorld();
            world.build(FakeWorld.wanted(
               a, "minecraft:spruce_door[facing=" + facing.getSerializedName() + ",half=lower,open=true,hinge=" + hinges[0] + "]",
               b, "minecraft:spruce_door[facing=" + facing.getSerializedName() + ",half=lower,open=true,hinge=" + hinges[1] + "]"
            ), FakeWorld.options(true));
            boolean clear = leafOnOuterEdge(world, a, across.getOpposite()) && leafOnOuterEdge(world, b, across)
               && leafOnOuterEdge(world, a.above(), across.getOpposite()) && leafOnOuterEdge(world, b.above(), across);
            Harness.check("pair facing " + facing.getSerializedName() + " written " + hinges[0] + "/" + hinges[1]
               + " opens against the frame", clear, world.get(a) + " | " + world.get(b));
         }
      }

      FakeWorld single = new FakeWorld();
      CommandPlanner.Plan one = single.build(FakeWorld.wanted(at(0, 0, 0), "minecraft:oak_door[hinge=right]"), FakeWorld.options(true));
      CommandPlanner.Plan three = new FakeWorld().build(FakeWorld.wanted(at(0, 0, 0), "minecraft:oak_door[hinge=right]",
         at(1, 0, 0), "minecraft:oak_door[hinge=right]", at(2, 0, 0), "minecraft:oak_door[hinge=right]"), FakeWorld.options(true));
      Harness.check("a single door and a row of three keep what was written",
         one.doorFixes().isEmpty() && three.doorFixes().isEmpty(), one.doorFixes() + " " + three.doorFixes());

      // The second leaf arrives in a later call, next to a door that is already there.
      FakeWorld later = new FakeWorld();
      later.build(FakeWorld.wanted(at(0, 0, 0), "minecraft:oak_door[facing=north,hinge=left]"), FakeWorld.options(true));
      later.build(FakeWorld.wanted(at(1, 0, 0), "minecraft:oak_door[facing=north]"), FakeWorld.options(true));
      Harness.check("a door added beside an existing one gets the matching hinge",
         later.get(at(1, 0, 0)).toString().contains("hinge=right"), later.get(at(1, 0, 0)));

      CommandPlanner.Options exact = FakeWorld.options(true);
      exact.autoConnect = false;
      CommandPlanner.Plan kept = CommandPlanner.plan(new FakeWorld(), FakeWorld.wanted(
         at(0, 0, 0), "minecraft:oak_door[facing=north,hinge=right]", at(1, 0, 0), "minecraft:oak_door[facing=north,hinge=left]"), exact);
      Harness.check("auto_connect=false changes no hinge", kept.doorFixes().isEmpty(), kept.doorFixes());

      Map<BlockPos, CommandPlanner.Target> swapped = FakeWorld.wanted(
         at(0, 0, 0), "minecraft:oak_door[facing=north,hinge=right]", at(1, 0, 0), "minecraft:oak_door[facing=north,hinge=left]");
      FakeWorld built = new FakeWorld();
      built.world(swapped);
      var found = SupportCheck.check(built, Map.of(), swapped.keySet(), 10).stream().filter(i -> i.kind().equals("door")).toList();
      Harness.check("a swapped pair standing in the world is reported", found.size() == 2, found);
   }

   /**
    * Blueprints write the cell above a lower door half as ' ' or as air. The air must not be taken for the
    * author's own upper half: the game keeps a lone lower half that a command put there.
    */
   private static void twoParts() {
      for (boolean strict : new boolean[]{true, false}) {
         FakeWorld world = new FakeWorld();
         world.build(FakeWorld.wanted(
            at(0, 0, 0), "minecraft:dark_oak_door[facing=north,half=lower]",
            at(1, 0, 0), "minecraft:dark_oak_door[facing=north,half=lower]",
            at(0, 1, 0), "minecraft:air", at(1, 1, 0), "minecraft:air"), FakeWorld.options(strict));
         Harness.check("a double door with air written above it gets both upper halves (strict=" + strict + ")",
            doorAt(world, at(0, 0, 0), "left") && doorAt(world, at(1, 0, 0), "right"),
            world.get(at(0, 0, 0)) + " / " + world.get(at(0, 1, 0)) + " | " + world.get(at(1, 0, 0)) + " / " + world.get(at(1, 1, 0)));
      }

      FakeWorld others = new FakeWorld();
      others.build(FakeWorld.wanted(at(0, 0, 0), "minecraft:sunflower[half=lower]", at(0, 1, 0), "minecraft:air",
         at(3, 0, 0), "minecraft:red_bed[facing=south,part=foot]", at(3, 0, 1), "minecraft:air"), FakeWorld.options(true));
      Harness.check("tall plants and beds with air written in their second cell are completed",
         others.get(at(0, 1, 0)).toString().contains("sunflower") && others.get(at(3, 0, 1)).toString().contains("part=head"),
         others.get(at(0, 1, 0)) + " | " + others.get(at(3, 0, 1)));

      CommandPlanner.Options alone = FakeWorld.options(true);
      alone.multipart = false;
      FakeWorld single = new FakeWorld();
      single.build(FakeWorld.wanted(at(0, 0, 0), "minecraft:oak_door", at(0, 1, 0), "minecraft:air"), alone);
      Harness.check("multipart=false still writes exactly what was asked", single.get(at(0, 1, 0)).isAir(), single.get(at(0, 1, 0)));

      // Something else is meant to stand in the upper cell: nothing is overwritten, but it is said.
      Map<BlockPos, CommandPlanner.Target> lintel = FakeWorld.wanted(
         at(0, 0, 0), "minecraft:oak_door", at(0, 1, 0), "minecraft:stone_bricks");
      FakeWorld clash = new FakeWorld();
      CommandPlanner.Plan plan = clash.build(lintel, FakeWorld.options(true));
      Harness.check("a block written into the second cell is kept and reported",
         clash.get(at(0, 1, 0)).toString().contains("stone_bricks") && plan.toJson().has("incomplete_parts"), plan.toJson());
      FakeWorld standing = new FakeWorld();
      standing.world(lintel);
      var broken = SupportCheck.check(standing, Map.of(), lintel.keySet(), 10).stream()
         .filter(i -> i.kind().equals("breaks") && i.message().contains("half")).toList();
      Harness.check("a lone door half standing in the world is reported", broken.size() == 1, broken);

      Map<BlockPos, CommandPlanner.Target> mixed = FakeWorld.wanted(
         at(0, 0, 0), "minecraft:oak_door[facing=north,half=lower,hinge=left]",
         at(0, 1, 0), "minecraft:oak_door[facing=north,half=upper,hinge=right]");
      FakeWorld torn = new FakeWorld();
      torn.world(mixed);
      var differing = SupportCheck.check(torn, Map.of(), mixed.keySet(), 10).stream()
         .filter(i -> i.kind().equals("door") && i.message().contains("halves")).toList();
      Harness.check("door halves that disagree are reported", differing.size() == 1, differing);

      // An orphan beside the new pair must not make the lower and the upper half choose different hinges.
      FakeWorld orphan = new FakeWorld();
      orphan.world(FakeWorld.wanted(at(2, 0, 0), "minecraft:oak_door[facing=north,half=lower]"));
      // Judged on the plan: the game would paper over a difference while it places the halves.
      CommandPlanner.Plan beside = CommandPlanner.plan(orphan, FakeWorld.wanted(at(0, 0, 0), "minecraft:oak_door[facing=north]",
         at(1, 0, 0), "minecraft:oak_door[facing=north]"), FakeWorld.options(true));
      boolean same = true;
      for (int x = 0; x <= 1; x++) {
         var low = beside.toPlace().get(at(x, 0, 0)).state();
         var high = beside.toPlace().get(at(x, 1, 0)).state();
         same &= high.getValue(net.minecraft.world.level.block.DoorBlock.HINGE)
            == low.getValue(net.minecraft.world.level.block.DoorBlock.HINGE);
      }
      Harness.check("the two halves of a door never get different hinges", same, beside.toPlace().values());
   }

   private static boolean doorAt(FakeWorld world, BlockPos pos, String hinge) {
      String low = world.get(pos).toString();
      String high = world.get(pos.above()).toString();
      return low.contains("half=lower") && high.contains("half=upper") && low.contains("hinge=" + hinge)
         && high.contains("hinge=" + hinge);
   }

   /** The open leaf lies along the side of its cell that faces away from the partner. */
   private static boolean leafOnOuterEdge(FakeWorld world, BlockPos pos, net.minecraft.core.Direction outer) {
      var state = world.get(pos);
      if (!(state.getBlock() instanceof net.minecraft.world.level.block.DoorBlock)) {
         return false;
      }
      var box = state.getShape(com.mcpbuilder.world.AutoConnector.reader(world, Map.of()), pos).bounds();
      boolean positive = outer.getAxisDirection() == net.minecraft.core.Direction.AxisDirection.POSITIVE;
      double edge = positive ? box.max(outer.getAxis()) : box.min(outer.getAxis());
      double thickness = box.max(outer.getAxis()) - box.min(outer.getAxis());
      return Math.abs(edge - (positive ? 1 : 0)) < 1.0E-6 && thickness < 0.2;
   }

   private static void fencePosts() {
      StringBuilder posts = new StringBuilder();
      // A side of 10 cells (indices 0..9) with a post every 4: corners are separate, 8 would touch the corner at 9.
      for (int k = 0; k < 10; k++) {
         if (k == 0 || k == 9 || com.mcpbuilder.tools.PostSpacing.isIntervalPost(k, 10, 4)) {
            posts.append(k).append(' ');
         }
      }
      Harness.check("interval posts never stand beside a corner post", posts.toString().equals("0 4 9 "), posts);
   }

   /** The version is written in three places; they have to agree. */
   private static void version() {
      java.nio.file.Path mod = java.nio.file.Path.of(System.getProperty("blockdata")).getParent().resolveSibling("mod");
      String gradle = found(mod.resolve("build.gradle"), "(?m)^version = '([^']+)'");
      String toml = found(mod.resolve("src/main/resources/META-INF/neoforge.mods.toml"), "(?m)^version=\"([^\"]+)\"");
      String server = found(mod.resolve("src/main/java/com/mcpbuilder/mcp/McpHttpServer.java"), "SERVER_VERSION = \"([^\"]+)\"");
      Harness.check("build file, mod metadata and server report the same version",
         gradle != null && gradle.equals(toml) && gradle.equals(server), gradle + " / " + toml + " / " + server);
   }

   private static String found(java.nio.file.Path file, String pattern) {
      try {
         var match = java.util.regex.Pattern.compile(pattern).matcher(java.nio.file.Files.readString(file));
         return match.find() ? match.group(1) : null;
      } catch (java.io.IOException e) {
         return null;
      }
   }

   private static BlockPos at(int x, int y, int z) {
      return new BlockPos(x, y, z);
   }

   private static void put(Map<BlockPos, CommandPlanner.Target> map, int x, int y, String state) {
      map.put(at(x, y, 0), FakeWorld.target("minecraft:" + state));
   }

   private static List<SupportCheck.Issue> holesIn(Map<BlockPos, CommandPlanner.Target> wanted) {
      FakeWorld world = new FakeWorld();
      for (int x = -6; x <= 14; x++) {
         for (int z = -4; z <= 4; z++) {
            world.blocks.put(at(x, -1, z), FakeWorld.target("minecraft:stone").state());
         }
      }
      CommandPlanner.Options opt = FakeWorld.options(true);
      opt.glazingFix = com.mcpbuilder.world.GlazingRules.Mode.OFF;
      world.build(wanted, opt);
      return SupportCheck.check(world, Map.of(), wanted.keySet(), 20).stream().filter(i -> i.kind().equals("see-through")).toList();
   }

   /** Read from the world while the restaurant was being built: doors, two panes, upside down stairs. */
   private static Map<BlockPos, CommandPlanner.Target> entrance(boolean repaired) {
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 9; x++) {
         for (int y = 0; y <= 4; y++) {
            put(wall, x, y, "calcite");
         }
      }
      for (int x = 4; x <= 5; x++) {
         String hinge = x == 4 ? "right" : "left";
         put(wall, x, 0, "dark_oak_door[facing=south,half=lower,hinge=" + hinge + "]");
         put(wall, x, 1, "dark_oak_door[facing=south,half=upper,hinge=" + hinge + "]");
         put(wall, x, 2, "orange_stained_glass_pane");
      }
      if (!repaired) {
         put(wall, 3, 2, "quartz_stairs[facing=west,half=top]");
         put(wall, 6, 2, "quartz_stairs[facing=east,half=top]");
         put(wall, 4, 3, "quartz_stairs[facing=west,half=top]");
         put(wall, 5, 3, "quartz_stairs[facing=east,half=top]");
      }
      return wall;
   }

   private static void restaurantEntrance() {
      var broken = holesIn(entrance(false));
      Harness.check("the entrance as built is reported", !broken.isEmpty(), broken);
      var fixed = holesIn(entrance(true));
      Harness.check("the repaired entrance is clean", fixed.isEmpty(), fixed);
   }

   private static Map<BlockPos, CommandPlanner.Target> wall(int width, int height) {
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x < width; x++) {
         for (int y = 0; y < height; y++) {
            put(wall, x, y, "stone_bricks");
         }
      }
      return wall;
   }

   private static void glazing() {
      Map<BlockPos, CommandPlanner.Target> window = wall(7, 5);
      for (int x = 2; x <= 4; x++) {
         put(window, x, 1, "glass_pane");
         put(window, x, 2, "glass_pane");
      }
      Harness.check("a framed window is clean", holesIn(window).isEmpty(), holesIn(window));

      Map<BlockPos, CommandPlanner.Target> sill = wall(7, 5);
      put(sill, 3, 3, "stone_brick_slab[type=top]");
      put(sill, 3, 2, "glass_pane");
      Harness.check("glass under a top slab lintel leaves a reported slit", !holesIn(sill).isEmpty(), holesIn(sill));

      Map<BlockPos, CommandPlanner.Target> block = wall(7, 5);
      put(block, 3, 2, "glass");
      put(block, 4, 2, "stone_brick_stairs[facing=east,half=top]");
      Harness.check("the empty corner of a stair beside full glass is reported", !holesIn(block).isEmpty(), holesIn(block));

      Map<BlockPos, CommandPlanner.Target> railing = new LinkedHashMap<>();
      for (int x = 0; x <= 6; x++) {
         put(railing, x, 0, "glass_pane");
      }
      Harness.check("a glass railing under open sky is left alone", holesIn(railing).isEmpty(), holesIn(railing));

      Map<BlockPos, CommandPlanner.Target> bars = wall(7, 5);
      for (int x = 1; x <= 5; x++) {
         for (int y = 0; y <= 3; y++) {
            put(bars, x, y, "iron_bars");
         }
      }
      Harness.check("a wall of bars is clean", holesIn(bars).isEmpty(), holesIn(bars));

      Map<BlockPos, CommandPlanner.Target> arch = wall(8, 6);
      for (int x = 2; x <= 5; x++) {
         for (int y = 0; y <= 2; y++) {
            put(arch, x, y, "air");
         }
      }
      put(arch, 2, 2, "stone_brick_stairs[facing=west,half=top]");
      put(arch, 5, 2, "stone_brick_stairs[facing=east,half=top]");
      Harness.check("an arch without glass is left alone", holesIn(arch).isEmpty(), holesIn(arch));

      // From the real restaurant: a straight window along z where one pane also reaches for a block beside it.
      Map<BlockPos, CommandPlanner.Target> side = new LinkedHashMap<>();
      for (int z = 0; z <= 4; z++) {
         for (int y = 0; y <= 4; y++) {
            side.put(at(0, y, z), FakeWorld.target(y >= 1 && y <= 3 && z >= 1 && z <= 3
               ? "minecraft:glass_pane" : "minecraft:calcite"));
         }
      }
      for (int y = 0; y <= 4; y++) {
         side.put(at(-1, y, 3), FakeWorld.target("minecraft:calcite"));
         side.put(at(1, y, 3), FakeWorld.target("minecraft:calcite"));
      }
      Harness.check("a straight window with a side arm is not a hole", holesIn(side).isEmpty(), holesIn(side));

      // Glazing one block behind an arch is the usual way to glaze a curve. The glass has to reach as high as
      // the arch does: the steps at y = 3 are part of the opening too.
      for (int behind : new int[]{1, -1}) {
         Map<BlockPos, CommandPlanner.Target> recessed = entrance(false);
         recessed.put(at(4, 2, 0), FakeWorld.target("minecraft:air"));
         recessed.put(at(5, 2, 0), FakeWorld.target("minecraft:air"));
         for (int x = 3; x <= 6; x++) {
            recessed.put(at(x, 2, behind), FakeWorld.target("minecraft:orange_stained_glass_pane"));
         }
         Harness.check("glass behind an arch that stops below its steps is reported (z=" + behind + ")",
            !holesIn(recessed).isEmpty(), holesIn(recessed));
         for (int x = 3; x <= 6; x++) {
            recessed.put(at(x, 3, behind), FakeWorld.target("minecraft:orange_stained_glass_pane"));
         }
         Harness.check("glass behind an arch that covers all of it is accepted (z=" + behind + ")",
            holesIn(recessed).isEmpty(), holesIn(recessed));
      }

      for (net.minecraft.core.Direction ahead : net.minecraft.core.Direction.Plane.HORIZONTAL) {
         arches(ahead);
      }
      bigGlass();
   }

   /** A glass tower is the worst case: open air in front of and behind every block. */
   private static void bigGlass() {
      FakeWorld world = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> tower = new LinkedHashMap<>();
      var glass = FakeWorld.target("minecraft:glass");
      for (int x = 0; x < 24; x++) {
         for (int y = 0; y < 30; y++) {
            for (int z : new int[]{0, 23}) {
               tower.put(at(x, y, z), glass);
               tower.put(at(z, y, x), glass);
            }
         }
      }
      world.world(tower);
      long start = System.nanoTime();
      var holes = com.mcpbuilder.world.GlazingCheck.find(com.mcpbuilder.world.AutoConnector.reader(world, Map.of()), tower.keySet(), 20);
      long millis = (System.nanoTime() - start) / 1_000_000;
      Harness.check("a glass tower of " + tower.size() + " blocks is checked in a few seconds (" + millis + " ms)",
         holes.isEmpty() && millis < 8000, millis + " ms, " + holes.size() + " holes");
   }

   /**
    * The station window, facing each way: a 3 wide opening in a wall, upside down stairs in its top corners.
    * d = 0 is the wall with the arch, d = 1 the layer behind it.
    */
   private static void arches(net.minecraft.core.Direction ahead) {
      String way = " (" + ahead.getSerializedName() + ")";
      Map<BlockPos, String> arch = new LinkedHashMap<>();
      for (int u = 0; u <= 6; u++) {
         for (int y = 0; y <= 5; y++) {
            boolean open = u >= 2 && u <= 4 && y >= 1 && y <= 3;
            arch.put(turned(ahead, u, y, 0), open ? "air" : "bricks");
         }
      }
      String left = ahead.getClockWise().getOpposite().getSerializedName();
      String right = ahead.getClockWise().getSerializedName();
      arch.put(turned(ahead, 2, 3, 0), "smooth_sandstone_stairs[facing=" + left + ",half=top]");
      arch.put(turned(ahead, 4, 3, 0), "smooth_sandstone_stairs[facing=" + right + ",half=top]");
      Harness.check("an unglazed arch is left alone" + way, turnedHoles(arch).isEmpty(), turnedHoles(arch));

      Map<BlockPos, String> flush = new LinkedHashMap<>(arch);
      for (int u = 2; u <= 4; u++) {
         for (int y = 1; y <= 3; y++) {
            if (y < 3 || u == 3) {
               flush.put(turned(ahead, u, y, 0), "light_gray_stained_glass_pane");
            }
         }
      }
      Harness.check("the station window, glass in the same layer as the arch, is reported" + way,
         !turnedHoles(flush).isEmpty(), turnedHoles(flush));

      Map<BlockPos, String> doubled = new LinkedHashMap<>(flush);
      glaze(doubled, ahead, 1, 3, 1);
      Harness.check("the same window with a full pane layer behind it is accepted" + way,
         turnedHoles(doubled).isEmpty(), turnedHoles(doubled));

      Map<BlockPos, String> low = new LinkedHashMap<>(arch);
      glaze(low, ahead, 1, 2, 1);
      var found = turnedHoles(low);
      Harness.check("glass set back that leaves the top of the arch open is reported once" + way,
         found.size() == 1 && found.get(0).message().contains("behind"), found);

      Map<BlockPos, String> full = new LinkedHashMap<>(arch);
      glaze(full, ahead, 1, 3, 1);
      Harness.check("glass set back over the whole arch is accepted" + way, turnedHoles(full).isEmpty(), turnedHoles(full));

      Map<BlockPos, String> cubes = new LinkedHashMap<>(arch);
      for (int u = 2; u <= 4; u++) {
         for (int y = 1; y <= 3; y++) {
            cubes.put(turned(ahead, u, y, 1), "glass");
         }
      }
      Harness.check("full glass set back over the whole arch is accepted" + way, turnedHoles(cubes).isEmpty(), turnedHoles(cubes));

      // An arcade with a one high glass balustrade just inside it.
      Map<BlockPos, String> arcade = new LinkedHashMap<>();
      for (int u = 0; u <= 6; u++) {
         for (int y = 0; y <= 6; y++) {
            boolean open = u >= 2 && u <= 4 && y >= 1 && y <= 4;
            arcade.put(turned(ahead, u, y, 0), open ? "air" : "bricks");
         }
      }
      arcade.put(turned(ahead, 2, 4, 0), "smooth_sandstone_stairs[facing=" + left + ",half=top]");
      arcade.put(turned(ahead, 4, 4, 0), "smooth_sandstone_stairs[facing=" + right + ",half=top]");
      glaze(arcade, ahead, 1, 1, 1);
      Harness.check("a balustrade inside an arcade is left alone" + way, turnedHoles(arcade).isEmpty(), turnedHoles(arcade));

      // A flat window in a wall two thick, the outer opening wider than the glass: the inner wall covers it.
      Map<BlockPos, String> thick = new LinkedHashMap<>();
      for (int u = 0; u <= 6; u++) {
         for (int y = 0; y <= 5; y++) {
            thick.put(turned(ahead, u, y, 0), u >= 1 && u <= 5 && y >= 1 && y <= 3 ? "air" : "bricks");
            thick.put(turned(ahead, u, y, 1), u >= 2 && u <= 4 && y >= 1 && y <= 3 ? "glass_pane" : "bricks");
         }
      }
      Harness.check("a flat window set back in a thick wall is left alone" + way, turnedHoles(thick).isEmpty(), turnedHoles(thick));
   }

   private static void glaze(Map<BlockPos, String> cells, net.minecraft.core.Direction ahead, int fromY, int toY, int d) {
      for (int y = fromY; y <= toY; y++) {
         for (int u = 2; u <= 4; u++) {
            cells.put(turned(ahead, u, y, d), "light_gray_stained_glass_pane");
         }
         // The panes run into a jamb at each side.
         cells.put(turned(ahead, 1, y, d), "bricks");
         cells.put(turned(ahead, 5, y, d), "bricks");
      }
   }

   private static BlockPos turned(net.minecraft.core.Direction ahead, int u, int y, int d) {
      return new BlockPos(0, y, 0).relative(ahead.getClockWise(), u).relative(ahead, d);
   }

   private static List<SupportCheck.Issue> turnedHoles(Map<BlockPos, String> cells) {
      Map<BlockPos, CommandPlanner.Target> wanted = new LinkedHashMap<>();
      cells.forEach((pos, state) -> wanted.put(pos, FakeWorld.target("minecraft:" + state)));
      FakeWorld world = new FakeWorld();
      for (int x = -9; x <= 9; x++) {
         for (int z = -9; z <= 9; z++) {
            world.blocks.put(at(x, -1, z), FakeWorld.target("minecraft:stone").state());
         }
      }
      CommandPlanner.Options opt = FakeWorld.options(true);
      opt.glazingFix = com.mcpbuilder.world.GlazingRules.Mode.OFF;
      world.build(wanted, opt);
      return SupportCheck.check(world, Map.of(), wanted.keySet(), 20).stream().filter(i -> i.kind().equals("see-through")).toList();
   }

   private static void holes() {
      // An upper floor with a 2 x 3 hole beside the route, and the room below.
      FakeWorld world = new FakeWorld();
      for (int x = -1; x <= 12; x++) {
         for (int z = -1; z <= 8; z++) {
            world.blocks.put(at(x, -1, z), FakeWorld.target("minecraft:stone").state());
            boolean hole = x >= 5 && x <= 6 && z >= 2 && z <= 4;
            if (!hole) {
               world.blocks.put(at(x, 3, z), FakeWorld.target("minecraft:oak_planks").state());
            }
            if (x == -1 || x == 12 || z == -1 || z == 8) {
               for (int y = 0; y <= 6; y++) {
                  world.blocks.put(at(x, y, z), FakeWorld.target("minecraft:stone_bricks").state());
               }
            }
         }
      }
      Walker.Bounds bounds = new Walker.Bounds(-1, -1, -1, 12, 7, 8);
      var grid = WalkWorld.capture(world, Map.of(), new Walker.Bounds(-2, -6, -2, 13, 10, 9));
      Walker.Settings settings = new Walker.Settings();
      Walker walker = new Walker(grid, bounds, settings);
      Harness.check("the default walk never falls 4 blocks", settings.maxFall == 1.0
         && !walker.find(new int[]{1, 4, 1}, new int[]{5, 0, 3}).reached(), null);
      var drops = walker.openDrops(new int[]{1, 4, 1}, 2.0, 12);
      Harness.check("the hole beside the route is reported with its depth",
         !drops.isEmpty() && drops.stream().allMatch(d -> d.depth() >= 3.9 && d.x() >= 4 && d.x() <= 7 && d.z() >= 1 && d.z() <= 5), drops);
      for (int x = 5; x <= 6; x++) {
         for (int z = 2; z <= 4; z++) {
            world.blocks.put(at(x, 3, z), FakeWorld.target("minecraft:oak_planks").state());
         }
      }
      var closed = new Walker(WalkWorld.capture(world, Map.of(), new Walker.Bounds(-2, -6, -2, 13, 10, 9)), bounds, settings)
         .openDrops(new int[]{1, 4, 1}, 2.0, 12);
      Harness.check("a closed floor reports no drop", closed.isEmpty(), closed);
   }

   private static void light() {
      FakeWorld world = new FakeWorld();
      for (int x = 0; x <= 9; x++) {
         world.blocks.put(at(x, 0, 0), FakeWorld.target("minecraft:stone").state());
      }
      world.blocks.put(at(2, 1, 0), FakeWorld.target("minecraft:lantern").state());
      world.blocks.put(at(7, 1, 0), FakeWorld.target("minecraft:oak_slab").state());
      world.blocks.put(at(8, 0, 0), FakeWorld.target("minecraft:oak_slab").state());
      // Made up light: dark from x = 6 on, roof over the first eight cells.
      var result = LightSurvey.survey(world, at(0, 1, 0), at(9, 1, 0), p -> p.getX() < 6 ? 7 : 0, p -> p.getX() < 8 ? 3 : 15);
      Harness.check("only cells a monster could stand on count, split by roof",
         result.darkRoofed().equals(List.of(at(6, 1, 0))) && result.darkOpen().equals(List.of(at(9, 1, 0)))
            && result.visibleLamps() == 1, result);
   }
}
