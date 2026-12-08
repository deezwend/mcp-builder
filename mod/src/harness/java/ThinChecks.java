import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.SupportCheck;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.CrossCollisionBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.WallSide;

/**
 * Thin blocks that leave gaps: fences, walls, bars and panes along a curve, which the game never joins
 * diagonally, and thin blocks over or beside a door, which stand in the middle of the cell while the door
 * stands at its edge.
 */
final class ThinChecks {
   private ThinChecks() {
   }

   static void run() {
      System.out.println("thin: rings of fences, walls, bars and panes");
      rings();
      System.out.println("thin: what must not be closed");
      ringGuards();
      System.out.println("thin: circles for the fence tool");
      circles();
      System.out.println("thin: over and beside doors");
      transoms();
      System.out.println("thin: doorways that must stay");
      doorwayGuards();
      System.out.println("thin: found in a world someone else built");
      reports();
      System.out.println("thin: raw commands");
      rawCommands();
      System.out.println("thin: server without strict, hand written properties, undo");
      plainServer();
   }

   private static void plainServer() {
      List<String> bad = new ArrayList<>();
      for (String block : new String[]{"minecraft:oak_fence", "minecraft:stone_brick_wall", "minecraft:iron_bars"}) {
         FakeWorld world = new FakeWorld();
         disc(world, 9);
         Map<BlockPos, CommandPlanner.Target> ring = new LinkedHashMap<>();
         for (BlockPos p : circle(9, 0)) {
            put(ring, p, block);
         }
         world.build(ring, FakeWorld.options(false));
         if (broken(world, 0) != null) {
            bad.add(block + ": " + broken(world, 0));
         }
      }
      Harness.check("rings close on a server without strict", bad.isEmpty(), bad);

      FakeWorld door = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> wall = doorWall(Direction.EAST);
      put(wall, at(0, 2, 0), "minecraft:iron_bars");
      door.build(wall, FakeWorld.options(false));
      Harness.check("door rule works without strict", is(door, at(0, 2, 0), "minecraft:stone_bricks"), id(door, at(0, 2, 0)));

      FakeWorld hand = new FakeWorld();
      disc(hand, 6);
      Map<BlockPos, CommandPlanner.Target> ring = new LinkedHashMap<>();
      for (BlockPos p : circle(6, 0)) {
         put(ring, p, "minecraft:oak_fence");
      }
      put(ring, at(6, 0, 0), "minecraft:oak_fence[west=false,east=true]");
      CommandPlanner.Plan plan = hand.build(ring, FakeWorld.options(true));
      Harness.check("a hand written connection survives the corner filling",
         hand.get(at(6, 0, 0)).getValue(CrossCollisionBlock.EAST) && !hand.get(at(6, 0, 0)).getValue(CrossCollisionBlock.WEST),
         hand.get(at(6, 0, 0)));

      Harness.check("added corners are part of undo",
         !plan.cornerFixes().isEmpty() && plan.cornerFixes().stream().allMatch(f -> plan.previous().containsKey(f.pos())),
         plan.cornerFixes().size());

      FakeWorld off = new FakeWorld();
      CommandPlanner.Options keep = FakeWorld.options(true);
      keep.cornerFix = false;
      Map<BlockPos, CommandPlanner.Target> open = new LinkedHashMap<>();
      for (BlockPos p : circle(6, 0)) {
         put(open, p, "minecraft:oak_fence");
      }
      off.build(open, keep);
      Harness.check("corner_fix=off adds nothing", off.blocks.size() == open.size(), off.blocks.size());

      FakeWorld reserved = new FakeWorld();
      CommandPlanner.Options guarded = FakeWorld.options(true);
      guarded.reserved = p -> p.getX() > 0;
      reserved.build(open, guarded);
      Harness.check("protected cells get no corner",
         reserved.blocks.keySet().stream().filter(p -> p.getX() > 0).count() == open.keySet().stream().filter(p -> p.getX() > 0).count(),
         null);
   }

   private static void rawCommands() {
      String[] refused = {
         "setblock 1 2 3 iron_bars", "/setblock ~ ~1 ~ minecraft:oak_door[facing=north,half=lower]",
         "fill 0 0 0 5 0 0 minecraft:oak_fence replace air", "minecraft:setblock 1 2 3 glass_pane",
         "execute at @p run setblock ~ ~ ~ stone_brick_wall"
      };
      String[] allowed = {
         "setblock 1 2 3 stone", "fill 0 0 0 5 0 0 air replace oak_fence", "setblock 1 2 3 oak_sign{front_text:{}}",
         "time set day", "say setblock 1 2 3 iron_bars", "setblock 1 2 3 oak_stairs"
      };
      for (String command : refused) {
         Harness.check("raw command refused: " + command, com.mcpbuilder.world.RawCommands.refusal(command) != null, null);
      }
      for (String command : allowed) {
         Harness.check("raw command passes: " + command, com.mcpbuilder.world.RawCommands.refusal(command) == null,
            com.mcpbuilder.world.RawCommands.refusal(command));
      }
   }

   private static BlockPos at(int x, int y, int z) {
      return new BlockPos(x, y, z);
   }

   private static void put(Map<BlockPos, CommandPlanner.Target> map, BlockPos pos, String state) {
      map.put(pos, FakeWorld.target(state));
   }

   private static boolean is(FakeWorld world, BlockPos pos, String id) {
      return world.get(pos).typeHolder().getRegisteredName().equals(id);
   }

   private static String id(FakeWorld world, BlockPos pos) {
      return world.get(pos).typeHolder().getRegisteredName();
   }

   /** The thin ring a model computes with round(sqrt(...)): its cells often touch only at a corner. */
   private static Set<BlockPos> circle(int r, int y) {
      Set<BlockPos> out = new LinkedHashSet<>();
      int x = r;
      int z = 0;
      int err = 1 - r;
      while (x >= z) {
         for (int[] p : new int[][]{{x, z}, {z, x}, {-z, x}, {-x, z}, {-x, -z}, {-z, -x}, {z, -x}, {x, -z}}) {
            out.add(at(p[0], y, p[1]));
         }
         z++;
         if (err < 0) {
            err += 2 * z + 1;
         } else {
            x--;
            err += 2 * (z - x) + 1;
         }
      }
      return out;
   }

   private static void disc(FakeWorld world, int r) {
      for (int x = -r; x <= r; x++) {
         for (int z = -r; z <= r; z++) {
            if (x * x + z * z <= r * r + r) {
               world.blocks.put(at(x, -1, z), FakeWorld.target("minecraft:stone").state());
            }
         }
      }
   }

   private static boolean thin(BlockState state) {
      return state.getBlock() instanceof CrossCollisionBlock || state.getBlock() instanceof WallBlock;
   }

   private static boolean joined(BlockState state, Direction dir) {
      if (state.getBlock() instanceof WallBlock) {
         var side = switch (dir) {
            case NORTH -> WallBlock.NORTH;
            case SOUTH -> WallBlock.SOUTH;
            case EAST -> WallBlock.EAST;
            default -> WallBlock.WEST;
         };
         return state.getValue(side) != WallSide.NONE;
      }
      return state.getValue(switch (dir) {
         case NORTH -> CrossCollisionBlock.NORTH;
         case SOUTH -> CrossCollisionBlock.SOUTH;
         case EAST -> CrossCollisionBlock.EAST;
         default -> CrossCollisionBlock.WEST;
      });
   }

   /** Every thin block at this height can be reached from every other through real connections. */
   private static String broken(FakeWorld world, int y) {
      List<BlockPos> all = world.blocks.keySet().stream().filter(p -> p.getY() == y && thin(world.get(p))).toList();
      if (all.isEmpty()) {
         return "nothing there";
      }
      Set<BlockPos> seen = new LinkedHashSet<>();
      var open = new ArrayDeque<BlockPos>();
      open.add(all.get(0));
      seen.add(all.get(0));
      while (!open.isEmpty()) {
         BlockPos p = open.poll();
         for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockPos n = p.relative(dir);
            if (!seen.contains(n) && thin(world.get(n)) && joined(world.get(p), dir) && joined(world.get(n), dir.getOpposite())) {
               seen.add(n);
               open.add(n);
            }
         }
      }
      List<String> ends = new ArrayList<>();
      for (BlockPos p : all) {
         long arms = Direction.Plane.HORIZONTAL.stream().filter(d -> joined(world.get(p), d)).count();
         if (arms < 2) {
            ends.add(p.toShortString());
         }
      }
      if (seen.size() == all.size() && ends.isEmpty()) {
         return null;
      }
      return seen.size() + " of " + all.size() + " joined, " + ends.size() + " loose ends " + ends.stream().limit(4).toList();
   }

   private static void rings() {
      String[] blocks = {"minecraft:oak_fence", "minecraft:stone_brick_wall", "minecraft:iron_bars", "minecraft:glass_pane"};
      for (String block : blocks) {
         List<String> bad = new ArrayList<>();
         for (int r = 3; r <= 20; r++) {
            FakeWorld world = new FakeWorld();
            disc(world, r);
            Map<BlockPos, CommandPlanner.Target> ring = new LinkedHashMap<>();
            for (BlockPos p : circle(r, 0)) {
               put(ring, p, block);
            }
            world.build(ring, FakeWorld.options(true));
            String why = broken(world, 0);
            if (why != null) {
               bad.add("r=" + r + ": " + why);
            }
         }
         Harness.check(block + " ring is closed for every radius 3..20", bad.isEmpty(), bad.stream().limit(2).toList());
      }

      FakeWorld two = new FakeWorld();
      disc(two, 7);
      Map<BlockPos, CommandPlanner.Target> ring = new LinkedHashMap<>();
      for (int y = 0; y <= 1; y++) {
         for (BlockPos p : circle(7, y)) {
            put(ring, p, "minecraft:iron_bars");
         }
      }
      two.build(ring, FakeWorld.options(true));
      boolean stacked = two.blocks.keySet().stream().filter(p -> p.getY() == 0)
         .allMatch(p -> two.get(p.above()).getBlock() == two.get(p).getBlock());
      Harness.check("two high ring is closed on both layers with the corners above each other",
         broken(two, 0) == null && broken(two, 1) == null && stacked, broken(two, 0) + " | " + broken(two, 1));

      long onDisc = two.blocks.keySet().stream().filter(p -> p.getY() == 0 && two.get(p.below()).isAir()).count();
      Harness.check("corners are put where there is floor under them", onDisc == 0, onDisc + " hang over the edge");

      boolean symmetric = two.blocks.keySet().stream().filter(p -> p.getY() == 0).allMatch(
         p -> thin(two.get(at(-p.getX(), 0, p.getZ()))) && thin(two.get(at(p.getX(), 0, -p.getZ()))));
      Harness.check("closed ring stays mirror symmetric", symmetric, null);

      // One block per call, the way a model that places by hand does it.
      FakeWorld slow = new FakeWorld();
      disc(slow, 6);
      Set<BlockPos> mine = new LinkedHashSet<>();
      CommandPlanner.Options options = FakeWorld.options(true);
      options.ownedByUs = mine::contains;
      List<BlockPos> order = new ArrayList<>(circle(6, 0));
      order.sort(java.util.Comparator.comparingDouble(p -> Math.atan2(p.getZ(), p.getX())));
      for (BlockPos p : order) {
         Map<BlockPos, CommandPlanner.Target> one = new LinkedHashMap<>();
         put(one, p, "minecraft:oak_fence");
         mine.addAll(slow.build(one, options).toPlace().keySet());
      }
      Harness.check("ring placed one block per call is closed too", broken(slow, 0) == null, broken(slow, 0));
   }

   private static void ringGuards() {
      FakeWorld pair = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> two = new LinkedHashMap<>();
      put(two, at(0, 0, 0), "minecraft:oak_fence");
      put(two, at(1, 0, 1), "minecraft:oak_fence");
      pair.build(two, FakeWorld.options(true));
      Harness.check("two posts that only touch at a corner stay two posts",
         pair.get(at(1, 0, 0)).isAir() && pair.get(at(0, 0, 1)).isAir(), pair.blocks.keySet());

      FakeWorld mixed = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> kinds = new LinkedHashMap<>();
      put(kinds, at(0, 0, 0), "minecraft:oak_fence");
      put(kinds, at(1, 0, 1), "minecraft:iron_bars");
      put(kinds, at(2, 0, 2), "minecraft:oak_fence");
      mixed.build(kinds, FakeWorld.options(true));
      Harness.check("blocks that would not connect anyway are left alone", mixed.blocks.size() == 3, mixed.blocks.keySet());

      FakeWorld cornered = new FakeWorld();
      cornered.blocks.put(at(1, 0, 0), FakeWorld.target("minecraft:stone").state());
      Map<BlockPos, CommandPlanner.Target> line = new LinkedHashMap<>();
      put(line, at(0, 0, 0), "minecraft:oak_fence");
      put(line, at(1, 0, 1), "minecraft:oak_fence");
      put(line, at(1, 0, 2), "minecraft:oak_fence");
      cornered.build(line, FakeWorld.options(true));
      Harness.check("a full block in the corner already joins them", cornered.get(at(0, 0, 1)).isAir(), id(cornered, at(0, 0, 1)));

      FakeWorld filtered = new FakeWorld();
      disc(filtered, 5);
      for (BlockPos p : List.copyOf(filtered.blocks.keySet())) {
         filtered.blocks.put(p.above(), FakeWorld.target("minecraft:white_carpet").state());
      }
      circle(5, 0).forEach(filtered.blocks::remove);
      long carpets = filtered.blocks.values().stream().filter(s -> s.typeHolder().getRegisteredName().contains("carpet")).count();
      Map<BlockPos, CommandPlanner.Target> ring = new LinkedHashMap<>();
      for (BlockPos p : circle(5, 0)) {
         put(ring, p, "minecraft:oak_fence");
      }
      CommandPlanner.Options onlyAir = FakeWorld.options(true);
      onlyAir.replaceFilter = BlockState::isAir;
      filtered.build(ring, onlyAir);
      long after = filtered.blocks.values().stream().filter(s -> s.typeHolder().getRegisteredName().contains("carpet")).count();
      Harness.check("corner filling respects the replace filter", after == carpets, carpets + " carpets, now " + after);

      FakeWorld foreign = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> old = new LinkedHashMap<>();
      for (BlockPos p : circle(5, 0)) {
         put(old, p, "minecraft:oak_fence");
      }
      foreign.world(old);
      Map<BlockPos, CommandPlanner.Target> far = new LinkedHashMap<>();
      put(far, at(20, 0, 20), "minecraft:oak_fence");
      foreign.build(far, FakeWorld.options(true));
      Harness.check("a ring someone else built is not touched", foreign.blocks.size() == old.size() + 1, foreign.blocks.size());

      // A new block beside somebody's broken line changes its shape, but does not make the line ours.
      FakeWorld beside = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> diagonal = new LinkedHashMap<>();
      for (int i = 0; i <= 2; i++) {
         put(diagonal, at(i, 0, i), "minecraft:oak_fence");
      }
      beside.world(diagonal);
      Map<BlockPos, CommandPlanner.Target> stone = new LinkedHashMap<>();
      put(stone, at(-1, 0, 0), "minecraft:stone");
      beside.build(stone, FakeWorld.options(true));
      Harness.check("building next to a foreign line does not close it", beside.blocks.size() == 4, beside.blocks.keySet());
   }

   private static void circles() {
      List<String> bad = new ArrayList<>();
      for (int r = 2; r <= 64; r++) {
         var cells = com.mcpbuilder.world.Rings.ring(r);
         Set<BlockPos> set = new LinkedHashSet<>();
         cells.forEach(c -> set.add(at(c.x(), 0, c.z())));
         for (int i = 0; i < cells.size(); i++) {
            var a = cells.get(i);
            var b = cells.get((i + 1) % cells.size());
            if (Math.abs(a.x() - b.x()) + Math.abs(a.z() - b.z()) != 1) {
               bad.add("r=" + r + " step " + a.x() + "," + a.z() + " -> " + b.x() + "," + b.z());
               break;
            }
         }
         if (!set.stream().allMatch(p -> set.contains(at(-p.getX(), 0, p.getZ())) && set.contains(at(p.getZ(), 0, p.getX())))) {
            bad.add("r=" + r + " not symmetric");
         }
      }
      Harness.check("every circle 2..64 is one symmetric loop of side by side cells", bad.isEmpty(), bad.stream().limit(3).toList());

      var quarter = com.mcpbuilder.world.Rings.arc(9, 270, 90);
      Harness.check("an arc from west to east runs over north only",
         quarter.stream().allMatch(c -> c.z() <= 0) && quarter.get(0).x() == -9 && quarter.get(quarter.size() - 1).x() == 9,
         quarter.stream().limit(3).toList());

      var ring = com.mcpbuilder.world.Rings.ring(7);
      Harness.check("a circle has straight pieces for gates at the compass points",
         com.mcpbuilder.world.Rings.straight(ring, 0, -7) == 'X' && com.mcpbuilder.world.Rings.straight(ring, 7, 0) == 'Z',
         null);
   }

   /** A brick wall seven wide and four high through the origin, with a door in the middle. */
   private static Map<BlockPos, CommandPlanner.Target> doorWall(Direction facing) {
      Direction along = facing.getClockWise();
      Map<BlockPos, CommandPlanner.Target> wall = new LinkedHashMap<>();
      for (int u = -3; u <= 3; u++) {
         for (int y = 0; y <= 3; y++) {
            put(wall, at(0, y, 0).relative(along, u), "minecraft:stone_bricks");
         }
      }
      put(wall, at(0, 0, 0), "minecraft:oak_door[facing=" + facing.getSerializedName() + ",half=lower]");
      wall.remove(at(0, 1, 0));
      return wall;
   }

   private static void transoms() {
      String[][] cases = {
         {"minecraft:iron_bars", "minecraft:stone_bricks"},
         {"minecraft:glass_pane", "minecraft:glass"},
         {"minecraft:red_stained_glass_pane", "minecraft:red_stained_glass"},
         {"minecraft:oak_fence", "minecraft:stone_bricks"},
         {"minecraft:cobblestone_wall", "minecraft:stone_bricks"}
      };
      for (String[] c : cases) {
         List<String> bad = new ArrayList<>();
         for (Direction facing : Direction.Plane.HORIZONTAL) {
            FakeWorld world = new FakeWorld();
            Map<BlockPos, CommandPlanner.Target> wall = doorWall(facing);
            put(wall, at(0, 2, 0), c[0]);
            world.build(wall, FakeWorld.options(true));
            if (!is(world, at(0, 2, 0), c[1])) {
               bad.add(facing.getSerializedName() + ": " + id(world, at(0, 2, 0)));
            }
         }
         Harness.check(c[0] + " over a door becomes " + c[1], bad.isEmpty(), bad);
      }

      FakeWorld both = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> wide = doorWall(Direction.NORTH);
      put(wide, at(1, 0, 0), "minecraft:oak_door[facing=north,half=lower]");
      wide.remove(at(1, 1, 0));
      put(wide, at(0, 2, 0), "minecraft:iron_bars");
      put(wide, at(1, 2, 0), "minecraft:iron_bars");
      both.build(wide, FakeWorld.options(true));
      Harness.check("bars over a double door are both replaced",
         is(both, at(0, 2, 0), "minecraft:stone_bricks") && is(both, at(1, 2, 0), "minecraft:stone_bricks"),
         id(both, at(0, 2, 0)) + " " + id(both, at(1, 2, 0)));

      FakeWorld later = new FakeWorld();
      later.build(doorWall(Direction.NORTH), FakeWorld.options(true));
      Map<BlockPos, CommandPlanner.Target> top = new LinkedHashMap<>();
      put(top, at(0, 2, 0), "minecraft:iron_bars");
      later.build(top, FakeWorld.options(true));
      Harness.check("bars added later over a door are replaced", is(later, at(0, 2, 0), "minecraft:stone_bricks"),
         id(later, at(0, 2, 0)));

      FakeWorld beside = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> side = doorWall(Direction.NORTH);
      put(side, at(1, 0, 0), "minecraft:iron_bars");
      put(side, at(1, 1, 0), "minecraft:iron_bars");
      beside.build(side, FakeWorld.options(true));
      Harness.check("bars on one side of a door in a wall are replaced",
         is(beside, at(1, 0, 0), "minecraft:stone_bricks") && is(beside, at(1, 1, 0), "minecraft:stone_bricks"),
         id(beside, at(1, 0, 0)) + " " + id(beside, at(1, 1, 0)));

      FakeWorld window = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> tall = doorWall(Direction.NORTH);
      for (int x = -1; x <= 1; x++) {
         put(tall, at(x, 2, 0), "minecraft:glass_pane");
      }
      window.build(tall, FakeWorld.options(true));
      Harness.check("a whole pane window over a door turns into one kind of glass",
         is(window, at(-1, 2, 0), "minecraft:glass") && is(window, at(0, 2, 0), "minecraft:glass")
            && is(window, at(1, 2, 0), "minecraft:glass"),
         id(window, at(-1, 2, 0)) + " " + id(window, at(0, 2, 0)) + " " + id(window, at(1, 2, 0)));
   }

   private static void doorwayGuards() {
      FakeWorld cage = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> bars = new LinkedHashMap<>();
      for (int x = -3; x <= 3; x++) {
         for (int y = 0; y <= 2; y++) {
            put(bars, at(x, y, 0), "minecraft:iron_bars");
         }
      }
      put(bars, at(0, 0, 0), "minecraft:iron_door[facing=north,half=lower]");
      bars.remove(at(0, 1, 0));
      cage.build(bars, FakeWorld.options(true));
      Harness.check("a door in a cage keeps its bars",
         is(cage, at(0, 2, 0), "minecraft:iron_bars") && is(cage, at(1, 0, 0), "minecraft:iron_bars"),
         id(cage, at(0, 2, 0)) + " " + id(cage, at(1, 0, 0)));

      FakeWorld railing = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> low = doorWall(Direction.NORTH);
      for (int x = -3; x <= 3; x++) {
         put(low, at(x, 2, 0), "minecraft:oak_fence");
         low.remove(at(x, 3, 0));
      }
      railing.build(low, FakeWorld.options(true));
      Harness.check("a railing along the top of a wall stays a railing", is(railing, at(0, 2, 0), "minecraft:oak_fence"),
         id(railing, at(0, 2, 0)));

      FakeWorld open = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> gate = new LinkedHashMap<>();
      for (int x = -3; x <= 3; x++) {
         put(gate, at(x, 0, 0), "minecraft:oak_fence");
      }
      put(gate, at(0, 0, 0), "minecraft:oak_door[facing=north,half=lower]");
      open.build(gate, FakeWorld.options(true));
      Harness.check("a door in a fence line keeps its fences", is(open, at(1, 0, 0), "minecraft:oak_fence"), id(open, at(1, 0, 0)));

      FakeWorld exact = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> wall = doorWall(Direction.NORTH);
      put(wall, at(0, 2, 0), "minecraft:iron_bars");
      CommandPlanner.Options off = FakeWorld.options(true);
      off.autoConnect = false;
      exact.build(wall, off);
      Harness.check("auto_connect=false changes nothing over a door", is(exact, at(0, 2, 0), "minecraft:iron_bars"),
         id(exact, at(0, 2, 0)));
   }

   private static void reports() {
      FakeWorld door = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> wall = doorWall(Direction.NORTH);
      put(wall, at(0, 1, 0), "minecraft:oak_door[facing=north,half=upper]");
      put(wall, at(0, 2, 0), "minecraft:iron_bars[east=true,west=true]");
      door.world(wall);
      var doorway = SupportCheck.check(door, Map.of(), wall.keySet(), 20);
      Harness.check("check reports bars over an existing door as 'doorway'",
         doorway.stream().anyMatch(i -> i.kind().equals("doorway") && i.pos().equals(at(0, 2, 0))), doorway);

      FakeWorld ring = new FakeWorld();
      Map<BlockPos, CommandPlanner.Target> fences = new LinkedHashMap<>();
      for (BlockPos p : circle(6, 0)) {
         put(fences, p, "minecraft:oak_fence");
      }
      ring.world(fences);
      var gaps = SupportCheck.check(ring, Map.of(), fences.keySet(), 20);
      Harness.check("check reports an existing ring that is not joined as 'disconnected'",
         gaps.stream().anyMatch(i -> i.kind().equals("disconnected")), gaps.stream().limit(3).toList());

      FakeWorld clean = new FakeWorld();
      disc(clean, 6);
      clean.build(fences, FakeWorld.options(true));
      var none = SupportCheck.check(clean, Map.of(), clean.blocks.keySet(), 20).stream()
         .filter(i -> i.kind().equals("disconnected") || i.kind().equals("doorway")).toList();
      Harness.check("a ring built by the mod raises no 'disconnected'", none.isEmpty(), none);
   }
}
