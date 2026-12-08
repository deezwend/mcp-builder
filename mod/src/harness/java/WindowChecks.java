import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.GlazingRules;
import com.mcpbuilder.world.SupportCheck;
import com.mcpbuilder.world.Windows;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Tests for the four gap patterns from screenshots (door transom, mixed/arched windows, non-glass stair
 * rosette), safe GlazingRules auto-sealing, and the semantic Windows.plan builder.
 */
final class WindowChecks {
   private WindowChecks() {
   }

   static void run() {
      System.out.println("windows: door transom (screenshot 1)");
      doorTransom();
      System.out.println("windows: mixed pane + full glass arch (screenshots 2 & 3)");
      mixedArchedWindow();
      System.out.println("windows: non-glass stair rosette (screenshot 4)");
      rosetteWallSlit();
      System.out.println("windows: negative and false-positive guards");
      negativeGuards();
      System.out.println("windows: build_window matrix");
      windowBuilderMatrix();
      System.out.println("windows: live-build cornice & door-sidelight regressions");
      entranceWithCorniceAndDoorSidelights();
      archedWindowWithExteriorCornice();
      multicolorRoseWindowWithGableOverhang();
      doorSidelightPaneAlone();
   }

   private static BlockPos at(int x, int y, int z) {
      return new BlockPos(x, y, z);
   }

   private static FakeWorld roomShell(int x0, int x1, int z0, int z1, int height, boolean withRoof) {
      FakeWorld world = new FakeWorld();
      for (int x = x0 - 2; x <= x1 + 2; x++) {
         for (int z = z0 - 2; z <= z1 + 2; z++) {
            world.blocks.put(at(x, -1, z), FakeWorld.target("minecraft:stone").state());
            if (withRoof && x >= x0 && x <= x1 && z >= z0 && z <= z1) {
               world.blocks.put(at(x, height, z), FakeWorld.target("minecraft:oak_planks").state());
            }
         }
      }
      return world;
   }

   private static void doorTransom() {
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 7; x++) {
         for (int y = 0; y <= 4; y++) {
            wall.put(at(x, y, 0), FakeWorld.target("minecraft:bricks"));
         }
      }
      wall.put(at(3, 0, 0), FakeWorld.target("minecraft:dark_oak_door[facing=south,half=lower,hinge=right]"));
      wall.put(at(4, 0, 0), FakeWorld.target("minecraft:dark_oak_door[facing=south,half=lower,hinge=left]"));
      wall.put(at(2, 2, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      wall.put(at(5, 2, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));
      wall.put(at(3, 2, 0), FakeWorld.target("minecraft:glass"));
      wall.put(at(4, 2, 0), FakeWorld.target("minecraft:glass"));

      FakeWorld unfixed = roomShell(0, 7, 0, 6, 5, true);
      CommandPlanner.Options off = FakeWorld.options(true);
      off.glazingFix = GlazingRules.Mode.OFF;
      unfixed.build(wall, off);
      var holesOff = SupportCheck.check(unfixed, Map.of(), wall.keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through")).toList();
      Harness.check("door transom with glazing_fix=off reports see-through", !holesOff.isEmpty(), holesOff);

      FakeWorld fixed = roomShell(0, 7, 0, 6, 5, true);
      CommandPlanner.Plan plan = fixed.build(wall, FakeWorld.options(true));
      var checked = new LinkedHashMap<BlockPos, BlockState>();
      plan.toPlace().forEach((p, t) -> checked.put(p, t.state()));
      var holesAuto = SupportCheck.check(fixed, Map.of(), checked.keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through")).toList();
      Harness.check("door transom with glazing_fix=auto seals inward",
         !plan.glazingFixes().isEmpty() && holesAuto.isEmpty(), plan.glazingFixes() + " | " + holesAuto);
   }

   private static void mixedArchedWindow() {
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 6; x++) {
         for (int y = 0; y <= 5; y++) {
            wall.put(at(x, y, 0), FakeWorld.target("minecraft:bricks"));
         }
      }
      for (int x = 2; x <= 4; x++) {
         wall.put(at(x, 1, 0), FakeWorld.target("minecraft:glass_pane"));
         wall.put(at(x, 2, 0), FakeWorld.target("minecraft:glass_pane"));
      }
      wall.put(at(2, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      wall.put(at(3, 3, 0), FakeWorld.target("minecraft:glass"));
      wall.put(at(4, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));

      FakeWorld unfixed = roomShell(0, 6, 0, 6, 5, true);
      CommandPlanner.Options off = FakeWorld.options(true);
      off.glazingFix = GlazingRules.Mode.OFF;
      unfixed.build(wall, off);
      var issuesOff = SupportCheck.check(unfixed, Map.of(), wall.keySet(), 20);
      boolean hasHole = issuesOff.stream().anyMatch(i -> i.kind().equals("see-through"));
      boolean hasMixed = issuesOff.stream().anyMatch(i -> i.kind().equals("glazing"));
      Harness.check("mixed pane+full glass arch reports both see-through and glazing", hasHole && hasMixed, issuesOff);

      FakeWorld fixed = roomShell(0, 6, 0, 6, 5, true);
      CommandPlanner.Plan plan = fixed.build(wall, FakeWorld.options(true));
      var holesAuto = SupportCheck.check(fixed, Map.of(), plan.toPlace().keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through") || i.kind().equals("glazing")).toList();
      Harness.check("mixed arch with glazing_fix=auto seals cleanly with uniform full glass",
         !plan.glazingFixes().isEmpty() && holesAuto.isEmpty(), plan.glazingFixes() + " | " + holesAuto);
   }

   private static void rosetteWallSlit() {
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 6; x++) {
         for (int y = 0; y <= 5; y++) {
            wall.put(at(x, y, 0), FakeWorld.target("minecraft:bricks"));
         }
      }
      wall.put(at(2, 1, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=bottom]"));
      wall.put(at(3, 1, 0), FakeWorld.target("minecraft:sandstone_slab[type=top]"));
      wall.put(at(4, 1, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=bottom]"));
      wall.put(at(2, 2, 0), FakeWorld.target("minecraft:sandstone_slab[type=bottom]"));
      wall.put(at(3, 2, 0), FakeWorld.target("minecraft:ochre_froglight"));
      wall.put(at(4, 2, 0), FakeWorld.target("minecraft:sandstone_slab[type=bottom]"));
      wall.put(at(2, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      wall.put(at(3, 3, 0), FakeWorld.target("minecraft:sandstone_slab[type=bottom]"));
      wall.put(at(4, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));

      FakeWorld world = roomShell(0, 6, 0, 6, 5, true);
      CommandPlanner.Plan plan = world.build(wall, FakeWorld.options(true));
      var holes = SupportCheck.check(world, Map.of(), wall.keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through")).toList();
      Harness.check("non-glass stair/slab rosette reports see-through wall slits and is not auto-altered",
         plan.glazingFixes().isEmpty() && !holes.isEmpty(), holes);

      for (int x = 2; x <= 4; x++) {
         for (int y = 1; y <= 3; y++) {
            wall.put(at(x, y, 1), FakeWorld.target("minecraft:bricks"));
         }
      }
      FakeWorld backed = roomShell(0, 6, 0, 6, 5, true);
      backed.build(wall, FakeWorld.options(true));
      var backedHoles = SupportCheck.check(backed, Map.of(), wall.keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through")).toList();
      Harness.check("non-glass rosette with 1-block backing is clean", backedHoles.isEmpty(), backedHoles);
   }

   private static void negativeGuards() {
      // Freestanding symmetric wall (no roof, no door): glazing_fix must not guess a side.
      Map<BlockPos, CommandPlanner.Target> free = new LinkedHashMap<>();
      for (int x = 0; x <= 6; x++) {
         for (int y = 0; y <= 4; y++) {
            free.put(at(x, y, 0), FakeWorld.target("minecraft:bricks"));
         }
      }
      free.put(at(2, 2, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      free.put(at(3, 2, 0), FakeWorld.target("minecraft:glass_pane"));
      free.put(at(4, 2, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));
      FakeWorld sym = roomShell(0, 6, 0, 0, 5, false);
      CommandPlanner.Plan symPlan = sym.build(free, FakeWorld.options(true));
      var symHoles = SupportCheck.check(sym, Map.of(), free.keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through")).toList();
      Harness.check("freestanding symmetric arch is not auto-moved", symPlan.glazingFixes().isEmpty() && !symHoles.isEmpty(), symHoles);

      // Furniture behind window blocks auto-sealing.
      FakeWorld blocked = roomShell(0, 6, 0, 6, 5, true);
      blocked.blocks.put(at(3, 2, 1), FakeWorld.target("minecraft:chest").state());
      CommandPlanner.Plan blockedPlan = blocked.build(free, FakeWorld.options(true));
      Harness.check("furniture behind arch blocks auto-sealing",
         blockedPlan.glazingFixes().isEmpty() && blocked.get(at(3, 2, 1)).toString().contains("chest"), blocked.get(at(3, 2, 1)));

      // Plinth along a wall and eaves on a roof never trigger WALL_SLIT.
      Map<BlockPos, CommandPlanner.Target> trim = new LinkedHashMap<>();
      for (int x = 0; x <= 4; x++) {
         for (int y = 0; y <= 3; y++) {
            trim.put(at(x, y, 0), FakeWorld.target("minecraft:bricks"));
         }
         trim.put(at(x, 0, -1), FakeWorld.target("minecraft:stone_brick_stairs[facing=south,half=bottom]"));
         trim.put(at(x, 3, -1), FakeWorld.target("minecraft:stone_brick_stairs[facing=south,half=top]"));
      }
      FakeWorld trimWorld = roomShell(0, 4, 0, 4, 4, true);
      trimWorld.build(trim, FakeWorld.options(true));
      var trimIssues = SupportCheck.check(trimWorld, Map.of(), trim.keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through") || i.kind().equals("glazing")).toList();
      Harness.check("plinth and eaves along a wall produce zero see-through issues", trimIssues.isEmpty(), trimIssues);
   }

   private static void windowBuilderMatrix() {
      BlockState glass = FakeWorld.target("minecraft:light_gray_stained_glass_pane").state();
      BlockState stair = Blocks.SMOOTH_SANDSTONE_STAIRS.defaultBlockState();
      BlockState full = Blocks.SMOOTH_SANDSTONE.defaultBlockState();
      BlockState sill = Blocks.SPRUCE_SLAB.defaultBlockState();
      BlockState shutter = Blocks.SPRUCE_TRAPDOOR.defaultBlockState();

      for (Direction outward : Direction.Plane.HORIZONTAL) {
         Direction right = outward.getClockWise();
         for (String style : Windows.STYLES) {
            for (String depth : Windows.DEPTH_MODES) {
               if (style.equals("flat") && depth.equals("protruding")) {
                  continue;
               }
               FakeWorld world = new FakeWorld();
               Map<BlockPos, CommandPlanner.Target> scene = new LinkedHashMap<>();
               for (int u = -1; u <= 3; u++) {
                  for (int v = -1; v <= 4; v++) {
                     scene.put(new BlockPos(0, v, 0).relative(right, u), FakeWorld.target("minecraft:bricks"));
                  }
               }
               BlockPos from = new BlockPos(0, 1, 0);
               BlockPos to = new BlockPos(0, 3, 0).relative(right, 2);
               scene.putAll(Windows.plan(style, depth, from, to, outward, glass, stair, full, sill, shutter));
               world.build(scene, FakeWorld.options(true));
               var bad = SupportCheck.check(world, Map.of(), scene.keySet(), 20).stream()
                  .filter(i -> i.kind().equals("see-through") || i.kind().equals("glazing") || i.kind().equals("breaks"))
                  .toList();
               Harness.check("window " + style + "/" + depth + " facing " + outward.getSerializedName() + " has zero issues",
                  bad.isEmpty(), bad);
            }
         }
      }
   }

   private static void entranceWithCorniceAndDoorSidelights() {
      FakeWorld world = roomShell(0, 5, -6, 0, 5, true);
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 5; x++) {
         for (int y = 0; y <= 4; y++) {
            wall.put(at(x, y, 0), FakeWorld.target("minecraft:smooth_sandstone"));
         }
         wall.put(at(x, 5, 1), FakeWorld.target("minecraft:sandstone_slab[type=top]")); // exterior 1-block cornice
      }
      wall.put(at(1, 0, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(4, 0, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(2, 0, 0), FakeWorld.target("minecraft:dark_oak_door[facing=north,half=lower,hinge=left]"));
      wall.put(at(3, 0, 0), FakeWorld.target("minecraft:dark_oak_door[facing=north,half=lower,hinge=right]"));
      wall.put(at(2, 1, 0), FakeWorld.target("minecraft:air"));
      wall.put(at(3, 1, 0), FakeWorld.target("minecraft:air"));
      wall.put(at(1, 1, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(4, 1, 0), FakeWorld.target("minecraft:glass_pane"));
      for (int x = 1; x <= 4; x++) {
         wall.put(at(x, 2, 0), FakeWorld.target("minecraft:glass_pane"));
      }
      wall.put(at(1, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      wall.put(at(2, 3, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(3, 3, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(4, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));
      wall.put(at(2, 4, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      wall.put(at(3, 4, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));

      CommandPlanner.Plan plan = world.build(wall, FakeWorld.options(true));
      var issues = SupportCheck.check(world, Map.of(), plan.toPlace().keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through") || i.kind().equals("glazing")).toList();
      boolean sidelightsInPlace = world.get(at(1, 0, 0)).toString().contains("minecraft:glass")
         && world.get(at(4, 0, 0)).toString().contains("minecraft:glass")
         && world.get(at(1, 1, 0)).toString().contains("minecraft:glass")
         && world.get(at(4, 1, 0)).toString().contains("minecraft:glass");
      boolean inwardArchSealed = world.get(at(2, 4, -1)).toString().contains("minecraft:glass")
         && world.get(at(3, 4, -1)).toString().contains("minecraft:glass");
      Harness.check("entrance with exterior cornice & door sidelights seals all holes and keeps door sidelights in-place",
         !plan.glazingFixes().isEmpty() && issues.isEmpty() && sidelightsInPlace && inwardArchSealed,
         issues + " | sidelights=" + sidelightsInPlace + " arch=" + inwardArchSealed
            + " d0=" + world.get(at(2, 0, 0)) + " s1=" + world.get(at(1, 0, 0)) + " s4=" + world.get(at(4, 0, 0)));
   }

   private static void archedWindowWithExteriorCornice() {
      FakeWorld world = roomShell(0, 4, -6, 0, 5, true);
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 4; x++) {
         for (int y = 0; y <= 4; y++) {
            wall.put(at(x, y, 0), FakeWorld.target("minecraft:bricks"));
         }
         wall.put(at(x, 5, 1), FakeWorld.target("minecraft:sandstone_slab[type=top]")); // exterior 1-block cornice
      }
      for (int x = 1; x <= 3; x++) {
         wall.put(at(x, 1, 0), FakeWorld.target("minecraft:glass_pane"));
         wall.put(at(x, 2, 0), FakeWorld.target("minecraft:glass_pane"));
      }
      wall.put(at(1, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      wall.put(at(2, 3, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(3, 3, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));

      CommandPlanner.Plan plan = world.build(wall, FakeWorld.options(true));
      var issues = SupportCheck.check(world, Map.of(), plan.toPlace().keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through") || i.kind().equals("glazing")).toList();
      Harness.check("arched window with exterior 1-block cornice seals inward cleanly",
         !plan.glazingFixes().isEmpty() && issues.isEmpty(), issues);
   }

   private static void multicolorRoseWindowWithGableOverhang() {
      FakeWorld world = roomShell(0, 5, -6, 0, 6, true);
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 5; x++) {
         for (int y = 0; y <= 5; y++) {
            wall.put(at(x, y, 0), FakeWorld.target("minecraft:smooth_sandstone"));
         }
         wall.put(at(x, 6, 1), FakeWorld.target("minecraft:sandstone_stairs[facing=north,half=bottom]")); // exterior gable overhang
      }
      wall.put(at(1, 1, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=bottom]"));
      wall.put(at(2, 1, 0), FakeWorld.target("minecraft:yellow_stained_glass_pane"));
      wall.put(at(3, 1, 0), FakeWorld.target("minecraft:yellow_stained_glass_pane"));
      wall.put(at(4, 1, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=bottom]"));
      for (int y = 2; y <= 3; y++) {
         wall.put(at(1, y, 0), FakeWorld.target("minecraft:yellow_stained_glass_pane"));
         wall.put(at(2, y, 0), FakeWorld.target("minecraft:orange_stained_glass_pane"));
         wall.put(at(3, y, 0), FakeWorld.target("minecraft:orange_stained_glass_pane"));
         wall.put(at(4, y, 0), FakeWorld.target("minecraft:yellow_stained_glass_pane"));
      }
      wall.put(at(1, 4, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=west,half=top]"));
      wall.put(at(2, 4, 0), FakeWorld.target("minecraft:yellow_stained_glass_pane"));
      wall.put(at(3, 4, 0), FakeWorld.target("minecraft:yellow_stained_glass_pane"));
      wall.put(at(4, 4, 0), FakeWorld.target("minecraft:sandstone_stairs[facing=east,half=top]"));

      CommandPlanner.Plan plan = world.build(wall, FakeWorld.options(true));
      var issues = SupportCheck.check(world, Map.of(), plan.toPlace().keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through") || i.kind().equals("glazing")).toList();
      boolean preservedYellow = world.get(at(2, 1, -1)).toString().contains("yellow_stained_glass");
      boolean preservedOrange = world.get(at(2, 2, -1)).toString().contains("orange_stained_glass");
      Harness.check("multicolor rose window with gable overhang seals inward and preserves yellow+orange colors",
         !plan.glazingFixes().isEmpty() && issues.isEmpty() && preservedYellow && preservedOrange,
         issues + " | yellow=" + preservedYellow + " orange=" + preservedOrange);
   }

   private static void doorSidelightPaneAlone() {
      FakeWorld world = roomShell(0, 4, -4, 0, 4, false);
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int x = 0; x <= 4; x++) {
         for (int y = 0; y <= 3; y++) {
            wall.put(at(x, y, 0), FakeWorld.target("minecraft:bricks"));
         }
      }
      wall.put(at(1, 0, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(1, 1, 0), FakeWorld.target("minecraft:glass_pane"));
      wall.put(at(2, 0, 0), FakeWorld.target("minecraft:dark_oak_door[facing=north,half=lower]"));
      wall.put(at(2, 1, 0), FakeWorld.target("minecraft:air"));

      CommandPlanner.Plan plan = world.build(wall, FakeWorld.options(true));
      var issues = SupportCheck.check(world, Map.of(), plan.toPlace().keySet(), 20).stream()
         .filter(i -> i.kind().equals("see-through") || i.kind().equals("glazing")).toList();
      Harness.check("flat glass_pane beside door upgrades in-place to full glass",
         !plan.glazingFixes().isEmpty() && issues.isEmpty() && world.get(at(1, 0, 0)).toString().contains("minecraft:glass"),
         issues + " | s1=" + world.get(at(1, 0, 0)) + " d0=" + world.get(at(2, 0, 0)) + " d1=" + world.get(at(2, 1, 0)));
   }
}
