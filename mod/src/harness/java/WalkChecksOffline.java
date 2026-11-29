import com.mcpbuilder.walk.Passage;
import com.mcpbuilder.walk.ProtectedAreas;
import com.mcpbuilder.walk.Walker;
import com.mcpbuilder.world.AutoConnector;
import com.mcpbuilder.world.WalkWorld;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;

/** The virtual player against real collision shapes: good layouts pass, broken ones are caught. */
final class WalkChecksOffline {
   static void run() {
      System.out.println("walking");
      staircase();
      doorsAndCorridors();
      stepsFencesLadders();
      passageRules();
   }

   private static void put(FakeWorld world, int x, int y, int z, String state) {
      world.place(new BlockPos(x, y, z), FakeWorld.target(state), true);
   }

   private static void floor(FakeWorld world, int x0, int x1, int z0, int z1, int y) {
      for (int x = x0; x <= x1; x++) {
         for (int z = z0; z <= z1; z++) {
            put(world, x, y, z, "minecraft:stone");
         }
      }
   }

   private static Walker.Result walk(FakeWorld world, int[] from, int[] to, boolean jump) {
      Walker.Bounds bounds = new Walker.Bounds(-4, -3, -3, 14, 14, 5);
      Walker.Settings settings = new Walker.Settings();
      settings.allowJump = jump;
      Walker.Bounds area = new Walker.Bounds(-6, -9, -5, 16, 18, 7);
      return new Walker(WalkWorld.capture(world, Map.of(), area), bounds, settings).find(from, to);
   }

   /** Five steps climbing east inside a one wide shaft, ending on an upper floor. Feet: (-2,0,0) to (8,5,0). */
   private static FakeWorld stairHall() {
      FakeWorld world = new FakeWorld();
      floor(world, -3, 9, 0, 0, -1);
      for (int i = 0; i < 5; i++) {
         put(world, i, i, 0, "minecraft:oak_stairs[facing=east]");
         for (int y = 0; y < i; y++) {
            put(world, i, y, 0, "minecraft:stone");
         }
      }
      floor(world, 5, 9, 0, 0, 4);
      for (int x = -3; x <= 9; x++) {
         for (int y = -1; y <= 12; y++) {
            put(world, x, y, -1, "minecraft:stone_bricks");
            put(world, x, y, 1, "minecraft:stone_bricks");
         }
      }
      return world;
   }

   private static void stairCase(String name, int ceilingCell, String block, boolean expectPass) {
      FakeWorld world = stairHall();
      if (block != null) {
         // Above the third step, the given number of cells up.
         put(world, 2, 2 + ceilingCell, 0, block);
      }
      int[] bottom = {-2, 0, 0};
      int[] top = {8, 5, 0};
      Walker.Result up = walk(world, bottom, top, false);
      Walker.Result down = walk(world, top, bottom, false);
      Harness.check("stairs " + name + (expectPass ? " can be climbed" : " are reported blocked"),
         up.reached() == expectPass, up.reached() ? "path found" : up.problem() + " " + up.blockers());
      if (expectPass) {
         Harness.check("stairs " + name + " can be descended", down.reached(), down.problem() + " " + down.blockers());
      } else {
         Harness.check("stairs " + name + " report the blocking block",
            up.blockers().stream().anyMatch(b -> b.x() == 2 && b.y() == 2 + ceilingCell), up.blockers());
      }
   }

   private static void staircase() {
      stairCase("with open sky", 0, null, true);
      stairCase("with a full block 4 above a step", 4, "minecraft:stone", true);
      stairCase("with a full block 3 above a step", 3, "minecraft:stone", false);
      stairCase("with a bottom slab 3 above a step", 3, "minecraft:stone_slab[type=bottom]", false);
      stairCase("with a top slab 3 above a step", 3, "minecraft:stone_slab[type=top]", false);
      stairCase("with a closed top trapdoor 3 above a step", 3, "minecraft:oak_trapdoor[half=top]", true);
   }

   /** A 1 wide corridor along x with a 2 high ceiling. */
   private static FakeWorld corridor() {
      FakeWorld world = new FakeWorld();
      floor(world, -3, 9, 0, 0, -1);
      floor(world, -3, 9, 0, 0, 2);
      for (int x = -3; x <= 9; x++) {
         for (int y = 0; y <= 1; y++) {
            put(world, x, y, -1, "minecraft:stone_bricks");
            put(world, x, y, 1, "minecraft:stone_bricks");
         }
      }
      return world;
   }

   private static boolean through(FakeWorld world) {
      return walk(world, new int[]{-2, 0, 0}, new int[]{8, 0, 0}, false).reached();
   }

   private static void doorsAndCorridors() {
      Harness.check("2 high corridor is walkable", through(corridor()), null);

      FakeWorld door = corridor();
      put(door, 3, 0, 0, "minecraft:oak_door[facing=east,half=lower]");
      put(door, 3, 1, 0, "minecraft:oak_door[facing=east,half=upper]");
      Harness.check("a closed wooden door can be walked through", through(door), null);

      FakeWorld iron = corridor();
      put(iron, 3, 0, 0, "minecraft:iron_door[facing=east,half=lower]");
      put(iron, 3, 1, 0, "minecraft:iron_door[facing=east,half=upper]");
      Harness.check("a closed iron door blocks", !through(iron), null);

      FakeWorld stray = corridor();
      put(stray, 4, 1, 0, "minecraft:stone");
      Walker.Result result = walk(stray, new int[]{-2, 0, 0}, new int[]{8, 0, 0}, false);
      Harness.check("a stray block at head height is found",
         !result.reached() && result.blockers().stream().anyMatch(b -> b.x() == 4 && b.y() == 1), result.blockers());

      FakeWorld carpet = corridor();
      put(carpet, 4, 0, 0, "minecraft:red_carpet");
      Harness.check("carpet does not block", through(carpet), null);

      FakeWorld topSlab = corridor();
      put(topSlab, 4, 1, 0, "minecraft:stone_slab[type=top]");
      Harness.check("a top slab in the head cell blocks (1.5 high)", !through(topSlab), null);

      FakeWorld hatch = corridor();
      put(hatch, 4, 0, 0, "minecraft:oak_trapdoor[facing=west,open=true]");
      Harness.check("an open trapdoor across the corridor blocks", !through(hatch), null);

      FakeWorld magma = corridor();
      put(magma, 4, -1, 0, "minecraft:magma_block");
      Harness.check("a magma floor is not a route", !through(magma), null);
   }

   private static void stepsFencesLadders() {
      FakeWorld step = new FakeWorld();
      floor(step, -3, 9, 0, 0, -1);
      floor(step, 3, 9, 0, 0, 0);
      Harness.check("a full block step needs a jump",
         !walk(step, new int[]{-2, 0, 0}, new int[]{8, 1, 0}, false).reached(), null);
      Walker.Result jumped = walk(step, new int[]{-2, 0, 0}, new int[]{8, 1, 0}, true);
      Harness.check("and passes when jumping is allowed", jumped.reached() && jumped.jumps() > 0, jumped.problem());

      FakeWorld slab = new FakeWorld();
      floor(slab, -3, 9, 0, 0, -1);
      for (int x = 3; x <= 9; x++) {
         put(slab, x, 0, 0, "minecraft:stone_slab[type=bottom]");
      }
      Harness.check("a slab step needs no jump",
         walk(slab, new int[]{-2, 0, 0}, new int[]{8, 0, 0}, false).reached(), null);

      FakeWorld fence = corridor();
      for (int x = -3; x <= 9; x++) {
         fence.blocks.remove(new BlockPos(x, 2, 0));
      }
      put(fence, 3, 0, 0, "minecraft:oak_fence[north=true,south=true]");
      Harness.check("a fence cannot be jumped",
         !walk(fence, new int[]{-2, 0, 0}, new int[]{8, 0, 0}, true).reached(), null);

      FakeWorld gate = corridor();
      put(gate, 3, 0, 0, "minecraft:oak_fence_gate[facing=east]");
      Harness.check("a fence gate can be passed", through(gate), null);

      FakeWorld ladder = new FakeWorld();
      floor(ladder, -3, 3, 0, 0, -1);
      floor(ladder, 4, 9, 0, 0, 4);
      for (int y = 0; y <= 5; y++) {
         put(ladder, 4, y, 0, "minecraft:stone");
         if (y <= 4) {
            put(ladder, 3, y, 0, "minecraft:ladder[facing=west]");
         }
      }
      ladder.blocks.remove(new BlockPos(4, 5, 0));
      Walker.Result climbed = walk(ladder, new int[]{-2, 0, 0}, new int[]{8, 5, 0}, false);
      Harness.check("a ladder can be climbed onto a ledge", climbed.reached(), climbed.problem() + " " + climbed.blockers());
   }

   private static double[][] boxesOf(String state) {
      FakeWorld world = new FakeWorld();
      return WalkWorld.boxes(FakeWorld.target(state).state(), AutoConnector.reader(world, Map.of()), BlockPos.ZERO);
   }

   private static void passageRules() {
      System.out.println("protected passages");
      Harness.check("air is allowed in a kept cell", Passage.allows(boxesOf("minecraft:air"), 1.0), null);
      Harness.check("a torch is allowed", Passage.allows(boxesOf("minecraft:torch"), 1.0), null);
      Harness.check("a wooden door is allowed", Passage.allows(boxesOf("minecraft:oak_door"), 1.0), null);
      Harness.check("stone is refused", !Passage.allows(boxesOf("minecraft:stone"), 1.0), null);
      Harness.check("a top trapdoor is fine in a third stair cell",
         Passage.allows(boxesOf("minecraft:oak_trapdoor[half=top]"), 0.8), null);
      Harness.check("a top slab is not", !Passage.allows(boxesOf("minecraft:stone_slab[type=top]"), 0.8), null);

      try {
         Path file = Files.createTempDirectory("areas").resolve("areas.json");
         ProtectedAreas areas = new ProtectedAreas(file);
         areas.add("w", ProtectedAreas.Zone.box("hall", new int[]{2, 1, 2}, new int[]{0, 0, 0}));
         List<int[]> cells = new ArrayList<>();
         cells.add(new int[]{10, 5, 10, 80});
         areas.add("w", ProtectedAreas.Zone.cells("stairs", cells));
         ProtectedAreas.Lookup lookup = new ProtectedAreas(file).lookup("w");
         Harness.check("zones survive a restart",
            lookup.at(1, 1, 1) != null && lookup.at(10, 5, 10) != null && lookup.at(10, 5, 10).clear() == 0.8
               && lookup.at(5, 5, 5) == null, null);
         areas.remove("w", "hall");
         Harness.check("a removed zone is gone", new ProtectedAreas(file).lookup("w").at(1, 1, 1) == null, null);
      } catch (java.io.IOException e) {
         Harness.check("protected area file", false, e);
      }
   }
}
