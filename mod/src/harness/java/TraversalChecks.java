import com.mcpbuilder.walk.StraightWalk;
import com.mcpbuilder.walk.StraightWalk.Cell;
import com.mcpbuilder.walk.StraightWalk.Risk;
import com.mcpbuilder.walk.TraversalRun;
import com.mcpbuilder.world.TraversalGrid;
import com.mcpbuilder.world.UndoHistory;
import com.mcpbuilder.world.UndoInspector;
import com.mcpbuilder.world.UndoInspector.ContainerFate;
import com.mcpbuilder.world.UndoInspector.Kind;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;

/** The traversal probe and stop rules on made-up floors, and the read-only undo classifier on real block states. */
final class TraversalChecks {
   private static final Cell STONE = box(1, Risk.NONE, "stone");

   static void run() {
      probe();
      realBlocks();
      controller();
      bounds();
      undoKinds();
      containers();
   }

   /** A stone floor at y=63 from x=-5 to x=40, so feet stand at 64. */
   private static final class Floor implements StraightWalk.Grid {
      final Map<BlockPos, Cell> cells = new HashMap<>();

      Floor() {
         for (int x = -5; x <= 40; x++) {
            for (int z = -5; z <= 8; z++) {
               this.cells.put(new BlockPos(x, 63, z), STONE);
            }
         }
      }

      Floor put(int x, int y, int z, Cell cell) {
         for (int zz = -5; zz <= 8; zz++) {
            this.cells.put(new BlockPos(x, y, z + zz), cell);
         }
         return this;
      }

      Floor clear(int x, int y) {
         for (int z = -5; z <= 8; z++) {
            this.cells.remove(new BlockPos(x, y, z));
         }
         return this;
      }

      @Override
      public Cell cell(int x, int y, int z) {
         return this.cells.getOrDefault(new BlockPos(x, y, z), Cell.AIR);
      }
   }

   private static Cell box(double height, Risk risk, String name) {
      return new Cell(new double[][]{{0, 0, 0, 1, height, 1}}, risk, name);
   }

   private static Cell thin(Risk risk, String name) {
      return new Cell(new double[0][], risk, name);
   }

   private static StraightWalk.Probe walk(Floor floor, boolean jump, double drop) {
      return StraightWalk.probe(floor, 0.5, 64, 0.5, 10.5, 0.5, 10, drop, jump);
   }

   private static String reason(StraightWalk.Probe p) {
      return p.problem() == null ? "ok" : p.problem().reason();
   }

   private static void probe() {
      System.out.println("traversal probe");
      check("flat ground is walkable", reason(walk(new Floor(), false, 1)).equals("ok"));
      StraightWalk.Probe wall = walk(new Floor().put(5, 64, 0, STONE).put(5, 65, 0, STONE), false, 1);
      check("a two block wall blocks and is named", reason(wall).equals("blocked") && wall.problem().x() == 5);
      check("jumping does not get over two blocks", reason(walk(new Floor().put(5, 64, 0, STONE).put(5, 65, 0, STONE), true, 1)).equals("blocked"));
      Floor ledge = new Floor();
      for (int x = 5; x <= 40; x++) {
         ledge.put(x, 64, 0, STONE);
      }
      check("a full block up needs a jump", reason(walk(ledge, false, 1)).equals("needs_jump"));
      StraightWalk.Probe jumped = walk(ledge, true, 1);
      check("with jumps allowed it is one jump", jumped.problem() == null && jumped.jumps() == 1 && jumped.endY() == 65);
      check("the jump is located before the ledge", jumped.jumpAt() > 3.5 && jumped.jumpAt() < 5);
      Floor slabs = new Floor();
      for (int x = 5; x <= 40; x++) {
         slabs.put(x, 64, 0, box(0.5, Risk.NONE, "slab"));
      }
      StraightWalk.Probe slab = walk(slabs, false, 1);
      check("a slab is stepped up", slab.problem() == null && slab.endY() == 64.5 && slab.jumps() == 0);
      check("a fence (1.5 high) blocks even with jumps", reason(walk(new Floor().put(5, 64, 0, box(1.5, Risk.NONE, "fence")), true, 1)).equals("blocked"));
      check("a ceiling at head height blocks", reason(walk(new Floor().put(5, 65, 0, STONE), false, 1)).equals("blocked"));

      Floor pit = new Floor();
      for (int x = 5; x <= 40; x++) {
         pit.clear(x, 63).put(x, 59, 0, STONE);
      }
      StraightWalk.Probe fall = walk(pit, false, 1);
      check("a four block drop is refused with its depth", reason(fall).equals("drop") && fall.problem().block().equals("drop of 4.0 blocks"));
      check("the drop is seen before the body is over it", fall.problem().distance() <= 4.7);
      Floor down = new Floor();
      for (int x = 5; x <= 40; x++) {
         down.clear(x, 63).put(x, 62, 0, STONE);
      }
      StraightWalk.Probe one = walk(down, false, 1);
      check("one block down is allowed by default", one.problem() == null && one.endY() == 63);
      check("and refused with max_drop 0", reason(walk(down, false, 0)).equals("drop"));
      check("a one block hole in the floor is a drop", reason(walk(new Floor().clear(5, 63), false, 1)).equals("drop"));

      check("lava in the floor", reason(walk(new Floor().put(5, 63, 0, thin(Risk.HAZARD, "lava")), false, 1)).equals("hazard"));
      Floor beside = new Floor();
      beside.cells.put(new BlockPos(5, 64, 1), box(1, Risk.HAZARD, "cactus"));
      check("a cactus just beside the line", StraightWalk.probe(beside, 0.5, 64, 0.62, 10.5, 0.62, 10, 1, false).problem() != null);
      check("but not one two blocks away", StraightWalk.probe(beside, 0.5, 64, -1.5, 10.5, -1.5, 10, 1, false).problem() == null);
      check("water to wade into", reason(walk(new Floor().put(5, 64, 0, thin(Risk.FLUID, "water")), false, 1)).equals("fluid"));
      check("water under the floor is nobody's problem", reason(walk(new Floor().put(5, 62, 0, thin(Risk.FLUID, "water")), false, 1)).equals("ok"));
      check("a pressure plate", reason(walk(new Floor().put(5, 64, 0, thin(Risk.TRIGGER, "plate")), false, 1)).equals("trigger"));
      check("ice underfoot", reason(walk(new Floor().put(5, 63, 0, box(1, Risk.SLIPPERY, "ice")), false, 1)).equals("slippery"));
      check("an unloaded chunk", reason(walk(new Floor().put(5, 64, 0, Cell.UNLOADED), false, 1)).equals("unloaded"));
      check("nothing beyond maxDistance is looked at",
         StraightWalk.probe(new Floor().put(5, 64, 0, STONE).put(5, 65, 0, STONE), 0.5, 64, 0.5, 10.5, 0.5, 0.9, 1, false).problem() == null);
   }

   private static BlockState state(String s) {
      return FakeWorld.target(s).state();
   }

   private static void realBlocks() {
      System.out.println("traversal on real blocks");
      FakeWorld world = new FakeWorld();
      for (int x = -2; x <= 12; x++) {
         for (int z = -2; z <= 3; z++) {
            world.blocks.put(new BlockPos(x, 63, z), state("minecraft:stone"));
         }
      }
      TraversalGrid grid = new TraversalGrid(world);
      List<int[]> goal = List.of(new int[]{8, 64, 0});
      TraversalRun.Limits limits = new TraversalRun.Limits(1, false, 400, 40);
      check("open floor plans clean", TraversalRun.plan(grid, 0.5, 64, 0.5, goal, limits).get(0).problem() == null);
      for (int z = -2; z <= 3; z++) {
         if (z != 0) {
            world.blocks.put(new BlockPos(4, 64, z), state("minecraft:stone"));
            world.blocks.put(new BlockPos(4, 65, z), state("minecraft:stone"));
         }
      }
      world.blocks.put(new BlockPos(4, 64, 0), state("minecraft:oak_door[facing=east,half=lower,open=false]"));
      world.blocks.put(new BlockPos(4, 65, 0), state("minecraft:oak_door[facing=east,half=upper,open=false]"));
      StraightWalk.Problem door = TraversalRun.plan(grid, 0.5, 64, 0.5, goal, limits).get(0).problem();
      check("a closed door is not walked through", door != null && door.reason().equals("blocked") && door.block().equals("minecraft:oak_door"));

      check("lava is a hazard", TraversalGrid.risk(state("minecraft:lava")) == Risk.HAZARD);
      check("fire is a hazard", TraversalGrid.risk(state("minecraft:fire")) == Risk.HAZARD);
      check("an unlit campfire is not", TraversalGrid.risk(state("minecraft:campfire[lit=false]")) == Risk.NONE);
      check("water is a fluid", TraversalGrid.risk(state("minecraft:water")) == Risk.FLUID);
      check("a waterlogged slab is a fluid", TraversalGrid.risk(state("minecraft:oak_slab[waterlogged=true]")) == Risk.FLUID);
      check("pressure plates trigger", TraversalGrid.risk(state("minecraft:oak_pressure_plate")) == Risk.TRIGGER);
      check("weighted plates trigger", TraversalGrid.risk(state("minecraft:heavy_weighted_pressure_plate")) == Risk.TRIGGER);
      check("tripwire triggers", TraversalGrid.risk(state("minecraft:tripwire")) == Risk.TRIGGER);
      check("a nether portal triggers", TraversalGrid.risk(state("minecraft:nether_portal")) == Risk.TRIGGER);
      check("a shrieker triggers", TraversalGrid.risk(state("minecraft:sculk_shrieker")) == Risk.TRIGGER);
      check("ice is slippery", TraversalGrid.risk(state("minecraft:blue_ice")) == Risk.SLIPPERY);
      check("planks are neither", TraversalGrid.risk(state("minecraft:oak_planks")) == Risk.NONE);
   }

   /** Moves a point the way the controller says, 0.2 blocks a tick, on flat ground. */
   private static final class Body {
      double x = 0.5;
      double z = 0.5;
      TraversalRun.Step last;

      TraversalRun.Outcome walk(TraversalRun run, StraightWalk.Grid grid, int ticks) {
         for (int i = 0; i < ticks; i++) {
            this.last = run.tick(new TraversalRun.Obs(this.x, 64, this.z, true, 20), grid);
            if (this.last.done()) {
               break;
            }
            this.x += -Math.sin(Math.toRadians(this.last.yaw())) * 0.2;
            this.z += Math.cos(Math.toRadians(this.last.yaw())) * 0.2;
         }
         return run.outcome();
      }
   }

   private static TraversalRun newRun(int timeout, int[]... points) {
      return new TraversalRun(List.of(points), new TraversalRun.Limits(1, false, timeout, 40), 0.5, 64, 0.5, 20);
   }

   private static TraversalRun.Obs at(double x, double y, double z, boolean ground) {
      return new TraversalRun.Obs(x, y, z, ground, 20);
   }

   private static boolean ended(TraversalRun run, String reason, String inDetail) {
      TraversalRun.Outcome o = run.outcome();
      return o != null && !o.completed() && o.reason().equals(reason) && o.detail().contains(inDetail);
   }

   private static void controller() {
      System.out.println("traversal controller");
      Floor flat = new Floor();
      TraversalRun run = newRun(400, new int[]{6, 64, 0}, new int[]{6, 64, 5});
      Body body = new Body();
      TraversalRun.Outcome done = body.walk(run, flat, 400);
      check("two legs with a corner are completed", done != null && done.completed() && run.waypointsReached() == 2);
      check("it ends at the last waypoint", Math.hypot(body.x - 6.5, body.z - 5.5) < 0.35);

      run = newRun(400, new int[]{6, 64, 0});
      check("east is yaw -90", Math.abs(run.tick(at(0.5, 64, 0.5, true), flat).yaw() + 90) < 0.01);

      run = newRun(400, new int[]{6, 64, 0});
      run.tick(at(0.5, 64, 0.5, true), flat);
      TraversalRun.Step step = run.tick(new TraversalRun.Obs(0.7, 64, 0.5, true, 20, "user_input", "a movement key was pressed"), flat);
      check("user input ends the run on that tick", step.done() && ended(run, "user_input", "movement key"));
      check("and it stays ended", run.tick(at(0.9, 64, 0.5, true), flat).done() && ended(run, "user_input", "movement key"));
      run.stop("timeout", "later");
      check("the first reason wins", ended(run, "user_input", "movement key"));

      run = newRun(400, new int[]{6, 64, 0});
      run.tick(new TraversalRun.Obs(0.5, 64, 0.5, true, 20, "world_changed", "dimension"), flat);
      check("a world change ends the run", ended(run, "world_changed", "dimension"));

      run = newRun(400, new int[]{6, 64, 0});
      run.tick(new TraversalRun.Obs(0.5, 64, 0.5, true, 19), flat);
      check("lost health ends the run", ended(run, "risk", "health"));

      run = newRun(400, new int[]{20, 64, 0});
      run.tick(at(0.5, 64, 0.5, true), flat);
      run.tick(at(4.5, 64, 0.5, true), flat);
      check("a teleport ends the run", ended(run, "risk", "position jumped"));

      run = newRun(400, new int[]{20, 64, 0});
      for (int i = 0; i < 12 && run.outcome() == null; i++) {
         run.tick(at(0.5, 64, 0.5 + i * 0.2, true), flat);
      }
      check("being pushed off the line ends the run", ended(run, "risk", "off the line"));

      run = newRun(400, new int[]{20, 64, 0});
      int ticks = 0;
      while (run.outcome() == null && ticks < 200) {
         run.tick(at(3.5, 64, 0.5, true), flat);
         ticks++;
         if (ticks == 1) {
            run = newRun(400, new int[]{20, 64, 0});
            run.tick(at(1.2, 64, 0.5, true), flat);
            for (double x = 1.2; x < 3.5; x += 0.5) {
               run.tick(at(x, 64, 0.5, true), flat);
            }
         }
      }
      check("standing still ends as stuck", ended(run, "stuck", "no progress"));
      check("the stuck position is kept", run.x() == 3.5 && run.y() == 64 && run.z() == 0.5);

      run = newRun(5, new int[]{20, 64, 0});
      new Body().walk(run, flat, 50);
      check("the tick limit ends the run", ended(run, "timeout", "5 ticks"));

      run = newRun(400, new int[]{20, 64, 0});
      run.tick(at(0.5, 64, 0.5, true), flat);
      run.tick(at(0.7, 63.2, 0.5, false), flat);
      run.tick(at(0.9, 62.2, 0.5, false), flat);
      check("falling below the allowed drop ends the run", ended(run, "risk", "falling"));

      Floor pit = new Floor();
      for (int x = 6; x <= 40; x++) {
         pit.clear(x, 63);
      }
      run = newRun(400, new int[]{20, 64, 0});
      body = new Body();
      body.walk(run, pit, 400);
      check("an edge ahead ends the run", ended(run, "risk", "drop"));
      check("with the player still on solid ground", body.x > 4 && body.x < 5.95);

      Floor wall = new Floor().put(6, 64, 0, STONE).put(6, 65, 0, STONE);
      run = newRun(400, new int[]{20, 64, 0});
      body = new Body();
      body.walk(run, wall, 400);
      check("a wall ahead ends as stuck with the block", ended(run, "stuck", "stone") && run.outcome().problem().x() == 6);
      check("before running into it", body.x < 5.75);

      Floor ledge = new Floor();
      for (int x = 6; x <= 40; x++) {
         ledge.put(x, 64, 0, STONE);
      }
      run = new TraversalRun(List.of(new int[]{20, 65, 0}), new TraversalRun.Limits(1, true, 400, 40), 0.5, 64, 0.5, 20);
      check("far from a ledge there is no jump", !run.tick(at(0.5, 64, 0.5, true), ledge).jump());
      run = new TraversalRun(List.of(new int[]{20, 65, 0}), new TraversalRun.Limits(1, true, 400, 40), 5.3, 64, 0.5, 20);
      check("close to it there is", run.tick(at(5.3, 64, 0.5, true), ledge).jump());

      run = newRun(400, new int[]{0, 70, 0});
      run.tick(at(0.5, 64, 0.5, true), flat);
      check("the right x/z at the wrong height is not arrival", ended(run, "wrong_level", "wanted 70"));

      List<TraversalRun.Leg> legs = TraversalRun.plan(wall, 0.5, 64, 0.5,
         List.of(new int[]{4, 64, 0}, new int[]{10, 64, 0}, new int[]{12, 64, 0}), new TraversalRun.Limits(1, false, 400, 40));
      check("a plan stops at the first leg that fails", legs.size() == 2 && legs.get(0).problem() == null && legs.get(1).problem().reason().equals("blocked"));
   }

   private static void bounds() {
      System.out.println("traversal bounds");
      check("no waypoints", TraversalRun.validate(0, 64, 0, List.of()) != null);
      check("a near waypoint", TraversalRun.validate(0, 64, 0, List.of(new int[]{5, 64, 5})) == null);
      check("a leg that is too long", TraversalRun.validate(0, 64, 0, List.of(new int[]{30, 64, 0})) != null);
      check("too far from the player", TraversalRun.validate(0, 64, 0,
         List.of(new int[]{23, 64, 0}, new int[]{46, 64, 0}, new int[]{69, 64, 0})) != null);
      check("too long in total", TraversalRun.validate(0, 64, 0, List.of(new int[]{20, 64, 0}, new int[]{0, 64, 0}, new int[]{20, 64, 0},
         new int[]{0, 64, 0}, new int[]{20, 64, 0}, new int[]{0, 64, 0}, new int[]{20, 64, 0})) != null);
      check("too many", TraversalRun.validate(0, 64, 0, java.util.Collections.nCopies(33, new int[]{0, 64, 0})) != null);
   }

   private static void undoKinds() {
      System.out.println("undo inspection");
      BlockState stone = state("minecraft:stone");
      BlockState shut = state("minecraft:oak_door[open=false]");
      BlockState open = state("minecraft:oak_door[open=true]");
      BlockState air = state("minecraft:air");
      check("unchanged", UndoInspector.classify(shut, shut, stone) == Kind.UNCHANGED);
      check("already restored", UndoInspector.classify(stone, shut, stone) == Kind.ALREADY_RESTORED);
      check("same block, other state", UndoInspector.classify(open, shut, stone) == Kind.SAME_BLOCK_STATE_CHANGED);
      check("old block, third state", UndoInspector.classify(open, stone, shut) == Kind.PREVIOUS_BLOCK_STATE_CHANGED);
      check("somebody's block", UndoInspector.classify(state("minecraft:diamond_block"), shut, stone) == Kind.FOREIGN);
      check("broken", UndoInspector.classify(air, shut, stone) == Kind.REMOVED_SINCE);
      check("water poured in", UndoInspector.classify(state("minecraft:water"), shut, stone) == Kind.REPLACEABLE_SINCE);
      check("dirt grown over", UndoInspector.classify(state("minecraft:grass_block"), state("minecraft:dirt"), stone) == Kind.SAME_MATERIAL);
      check("copper oxidized", UndoInspector.classify(state("minecraft:exposed_copper"), state("minecraft:copper_block"), stone) == Kind.SAME_MATERIAL);
      check("not loaded", UndoInspector.classify(null, shut, stone) == Kind.UNLOADED);
      check("no record of what was placed", UndoInspector.classify(open, null, stone) == Kind.UNKNOWN_PLACED);
      check("property changes are named", UndoInspector.propertyChanges(shut, open).equals(List.of("open: false -> true")));
      check("different blocks have no property diff", UndoInspector.propertyChanges(shut, stone).isEmpty());

      FakeWorld world = new FakeWorld();
      BlockPos a = new BlockPos(1, 64, 1);
      BlockPos b = new BlockPos(2, 64, 1);
      BlockState gold = state("minecraft:gold_block");
      BlockState planks = state("minecraft:oak_planks");
      UndoHistory history = new UndoHistory(() -> 5);
      history.push("older", "w", Map.of(a, stone), Map.of(a, planks), Map.of());
      history.push("newer", "w", Map.of(a, planks, b, stone), Map.of(a, gold, b, shut), Map.of());
      world.blocks.put(a, gold);
      world.blocks.put(b, state("minecraft:diamond_block"));
      Map<BlockPos, BlockState> before = new HashMap<>(world.blocks);
      List<UndoInspector.EntryReport> two = UndoInspector.inspect(history.peek(2), world, false);
      UndoInspector.Cell older = two.get(1).cells().get(0);
      check("an older entry is judged against what the newer one will leave", older.now() == planks && older.kind() == Kind.UNCHANGED && !older.firstTouch());
      UndoInspector.Cell foreign = two.get(0).cells().stream().filter(c -> c.pos().equals(b)).findFirst().orElseThrow();
      check("a foreign block is not restored", foreign.kind() == Kind.FOREIGN && !foreign.restored());
      check("unless overwriting", UndoInspector.inspect(history.peek(2), world, true).get(0).cells().stream().allMatch(UndoInspector.Cell::restored));
      check("inspecting leaves the world alone", world.blocks.equals(before));
      check("and the history", history.peek(5).size() == 2);
   }

   private static void containers() {
      System.out.println("undo container risk");
      BlockPos p = new BlockPos(0, 64, 0);
      BlockState chest = state("minecraft:chest[facing=north]");
      BlockState turned = state("minecraft:chest[facing=east]");
      BlockState stone = state("minecraft:stone");
      check("a chest put where stone was is checked by undo", fate(p, chest, chest, stone, Map.of(), Map.of()) == ContainerFate.GUARDED);
      check("a chest that was only turned keeps its items", fate(p, turned, turned, chest, Map.of(), Map.of()) == ContainerFate.NONE);
      check("turned, but undo has data to write, is checked", fate(p, turned, turned, chest, Map.of(p, "{}"), Map.of()) == ContainerFate.GUARDED);
      check("a chest the operation filled is checked", fate(p, chest, chest, chest, Map.of(), Map.of(p, "{}")) == ContainerFate.GUARDED);
      check("a chest as before, no data recorded, is left alone", fate(p, chest, stone, chest, Map.of(), Map.of()) == ContainerFate.NONE);
      check("a chest as before WITH data recorded is checked before clearing", fate(p, chest, stone, chest, Map.of(p, "{}"), Map.of()) == ContainerFate.GUARDED);
      UndoInspector.Cell later = new UndoInspector.Cell(p, Kind.UNCHANGED, chest, chest, stone, true, false);
      check("a later reset after a state-only undo still checks items",
         UndoInspector.containerFate(later, entry(p, chest, chest, stone, Map.of(), Map.of()), true) == ContainerFate.GUARDED);
      UndoInspector.Cell kept = new UndoInspector.Cell(p, Kind.FOREIGN, chest, stone, stone, false, true);
      check("a cell undo leaves alone loses nothing", UndoInspector.containerFate(kept, entry(p, chest, stone, stone, Map.of(), Map.of()), true) == ContainerFate.NONE);
      UndoInspector.Cell plain = new UndoInspector.Cell(p, Kind.UNCHANGED, stone, stone, chest, true, true);
      check("no container, no fate", UndoInspector.containerFate(plain, entry(p, stone, stone, chest, Map.of(), Map.of()), false) == ContainerFate.NONE);
   }

   private static UndoHistory.Entry entry(BlockPos p, BlockState now, BlockState placed, BlockState before,
                                          Map<BlockPos, String> data, Map<BlockPos, String> placedData) {
      return new UndoHistory.Entry(1, "t", "w", Map.of(p, before), Map.of(p, placed), data, placedData, List.of(), Map.of(), 0);
   }

   private static ContainerFate fate(BlockPos p, BlockState now, BlockState placed, BlockState before,
                                     Map<BlockPos, String> data, Map<BlockPos, String> placedData) {
      FakeWorld world = new FakeWorld();
      world.blocks.put(p, now);
      UndoHistory.Entry entry = entry(p, now, placed, before, data, placedData);
      UndoInspector.Cell cell = UndoInspector.inspect(List.of(entry), world, false).get(0).cells().get(0);
      return UndoInspector.containerFate(cell, entry, true);
   }

   private static void check(String name, boolean ok) {
      Harness.check(name, ok, null);
   }
}
