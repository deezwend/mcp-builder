import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.SupportCheck;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.StairBlock;

/**
 * Stairs that face the wrong way: a step between two floors, a chair with its back to the table, a short flight
 * written backwards. Every scene is built facing all four ways. Furniture, roofs and trim must stay silent.
 *
 * <p>Scenes are written looking north: u runs sideways, y up, d away from the viewer. "ahead" is d = +1.
 */
final class StairChecks {
   static void run() {
      System.out.println("stairs: a step between two floors");
      steps();
      System.out.println("stairs: flights written backwards");
      flights();
      roofs();
      System.out.println("stairs: chairs at a table");
      tables();
      System.out.println("stairs: furniture, roofs and trim stay silent");
      silent();
      System.out.println("stairs: seats say where the sitter looks");
      seats();
   }

   /** A scene turned so that "ahead" is the given direction. */
   private static final class Scene {
      final Direction ahead;
      final Map<BlockPos, String> cells = new LinkedHashMap<>();

      Scene(Direction ahead) {
         this.ahead = ahead;
      }

      BlockPos at(int u, int y, int d) {
         return new BlockPos(0, y, 0).relative(this.ahead, d).relative(this.ahead.getClockWise(), u);
      }

      Scene put(int u, int y, int d, String state) {
         this.cells.put(this.at(u, y, d), "minecraft:" + state);
         return this;
      }

      /** A stair whose facing is given relative to the scene. */
      Scene stair(int u, int y, int d, String way) {
         return this.put(u, y, d, "spruce_stairs[facing=" + this.dir(way).getSerializedName() + ",half=bottom]");
      }

      Direction dir(String way) {
         return switch (way) {
            case "ahead" -> this.ahead;
            case "back" -> this.ahead.getOpposite();
            case "right" -> this.ahead.getClockWise();
            default -> this.ahead.getCounterClockWise();
         };
      }

      /** A world that already holds a floor one below y = 0 under the whole scene. */
      FakeWorld ground() {
         FakeWorld world = new FakeWorld();
         for (int u = -6; u <= 8; u++) {
            for (int d = -8; d <= 10; d++) {
               world.blocks.put(this.at(u, -1, d), FakeWorld.target("minecraft:stone").state());
            }
         }
         return world;
      }

      Map<BlockPos, CommandPlanner.Target> wanted() {
         Map<BlockPos, CommandPlanner.Target> out = new LinkedHashMap<>();
         this.cells.forEach((pos, state) -> out.put(pos, FakeWorld.target(state)));
         return out;
      }

      Result build(boolean fix) {
         FakeWorld world = this.ground();
         CommandPlanner.Options options = FakeWorld.options(true);
         if (!fix) {
            options.stairFix = false;
         }
         Map<BlockPos, CommandPlanner.Target> wanted = this.wanted();
         CommandPlanner.Plan plan = world.build(wanted, options);
         return new Result(world, plan, stairIssues(world, wanted));
      }

      /** The scene as somebody else left it: nothing repaired. */
      List<SupportCheck.Issue> asBuilt() {
         FakeWorld world = this.ground();
         world.world(this.wanted());
         return stairIssues(world, this.wanted());
      }

      String facing(FakeWorld world, int u, int y, int d) {
         var state = world.get(this.at(u, y, d));
         return state.getBlock() instanceof StairBlock ? state.getValue(StairBlock.FACING).getSerializedName() : state.toString();
      }
   }

   private record Result(FakeWorld world, CommandPlanner.Plan plan, List<SupportCheck.Issue> issues) {
   }

   private static List<SupportCheck.Issue> stairIssues(FakeWorld world, Map<BlockPos, CommandPlanner.Target> wanted) {
      return SupportCheck.check(world, Map.of(), wanted.keySet(), 20).stream().filter(i -> i.kind().equals("stair")).toList();
   }

   /** Runs one expectation facing all four ways and reports it once. */
   private static void everyWay(String name, java.util.function.Function<Direction, String> failure) {
      List<String> failures = new ArrayList<>();
      for (Direction ahead : Direction.Plane.HORIZONTAL) {
         String problem = failure.apply(ahead);
         if (problem != null) {
            failures.add(ahead.getSerializedName() + ": " + problem);
         }
      }
      Harness.check(name + " (four directions)", failures.isEmpty(), failures);
   }

   /** A raised floor of the given depth ahead of a row of stairs at d = 0. */
   private static Scene step(Direction ahead, int width, int depth, String facing, String top) {
      Scene s = new Scene(ahead);
      for (int u = 0; u < width; u++) {
         s.stair(u, 0, 0, facing);
         for (int d = 1; d <= depth; d++) {
            s.put(u, 0, d, top);
         }
      }
      return s;
   }

   private static void steps() {
      for (int width : new int[]{1, 2, 3}) {
         everyWay("a backwards step onto a raised floor is turned round, " + width + " wide", ahead -> {
            Scene s = step(ahead, width, 4, "back", "stone_bricks");
            Result r = s.build(true);
            for (int u = 0; u < width; u++) {
               if (!s.facing(r.world, u, 0, 0).equals(ahead.getSerializedName())) {
                  return "still " + s.facing(r.world, u, 0, 0);
               }
            }
            return r.plan.stairFixes().size() == width && r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
         });
         everyWay("a correct step is left alone, " + width + " wide", ahead -> {
            Scene s = step(ahead, width, 4, "ahead", "stone_bricks");
            Result r = s.build(true);
            return r.plan.stairFixes().isEmpty() && r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
         });
         everyWay("a backwards step standing in the world is reported, " + width + " wide", ahead -> {
            var issues = step(ahead, width, 4, "back", "stone_bricks").asBuilt();
            return issues.size() == 1 && issues.get(0).message().contains("facing=" + ahead.getSerializedName())
               ? null : issues.toString();
         });
      }

      everyWay("stair_fix off changes nothing and still warns", ahead -> {
         Scene s = step(ahead, 2, 4, "back", "stone_bricks");
         Result r = s.build(false);
         return s.facing(r.world, 0, 0, 0).equals(ahead.getOpposite().getSerializedName())
            && r.plan.stairFixes().isEmpty() && r.issues.size() == 1 ? null : r.plan.stairFixes() + " " + r.issues;
      });
      everyWay("a short landing is only reported, never turned", ahead -> {
         Scene s = step(ahead, 2, 2, "back", "stone_bricks");
         Result r = s.build(true);
         return s.facing(r.world, 0, 0, 0).equals(ahead.getOpposite().getSerializedName())
            && r.plan.stairFixes().isEmpty() && r.issues.size() == 1 ? null : r.plan.stairFixes() + " " + r.issues;
      });
      everyWay("a landing that continues through a door counts as a floor", ahead -> {
         Scene s = step(ahead, 1, 4, "back", "stone_bricks");
         s.put(0, 1, 2, "oak_door[facing=" + ahead.getSerializedName() + ",half=lower]");
         s.put(0, 2, 2, "oak_door[facing=" + ahead.getSerializedName() + ",half=upper]");
         Result r = s.build(true);
         return r.plan.stairFixes().size() == 1 ? null : r.plan.stairFixes() + " " + r.issues;
      });
      everyWay("a stair only partly usable as a step is reported, not turned", ahead -> {
         // One of the three has no raised floor behind it.
         Scene s = step(ahead, 3, 4, "back", "stone_bricks");
         for (int d = 1; d <= 4; d++) {
            s.cells.remove(s.at(2, 0, d));
         }
         Result r = s.build(true);
         return r.plan.stairFixes().isEmpty() && !r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
      });
   }

   private static Scene flight(Direction ahead, int length, String facing) {
      Scene s = new Scene(ahead);
      for (int k = 0; k < length; k++) {
         s.stair(0, k, k, facing);
         for (int y = 0; y < k; y++) {
            s.put(0, y, k, "stone_bricks");
         }
      }
      // The landing the flight leads to.
      for (int d = length; d <= length + 1; d++) {
         for (int y = 0; y < length; y++) {
            s.put(0, y, d, "stone_bricks");
         }
      }
      return s;
   }

   private static void flights() {
      for (int length : new int[]{2, 3, 6}) {
         everyWay("every step of a backwards flight is turned, top one included, length " + length, ahead -> {
            Scene s = flight(ahead, length, "back");
            Result r = s.build(true);
            for (int k = 0; k < length; k++) {
               if (!s.facing(r.world, 0, k, k).equals(ahead.getSerializedName())) {
                  return "step " + k + " still " + s.facing(r.world, 0, k, k) + " " + r.plan.stairFixes();
               }
            }
            return r.issues.isEmpty() ? null : r.issues.toString();
         });
         everyWay("a correct flight is left alone, length " + length, ahead -> {
            Result r = flight(ahead, length, "ahead").build(true);
            return r.plan.stairFixes().isEmpty() && r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
         });
         everyWay("a backwards flight in the world is reported, length " + length, ahead -> {
            var issues = flight(ahead, length, "back").asBuilt();
            return !issues.isEmpty() ? null : "silent";
         });
      }
   }

   private static void roofs() {
      everyWay("a backwards slope that leads nowhere is only reported", ahead -> {
         Scene s = new Scene(ahead);
         for (int k = 0; k < 4; k++) {
            s.stair(0, 3 + k, k, "back");
         }
         Result r = s.build(true);
         return r.plan.stairFixes().isEmpty() && !r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
      });
   }

   private static void tables() {
      for (String top : new String[]{"spruce_pressure_plate", "red_carpet"}) {
         everyWay("chairs with their backs to a " + top + " table are turned round", ahead -> {
            Scene s = new Scene(ahead).put(0, 0, 0, "oak_fence").put(0, 1, 0, top);
            s.stair(0, 0, -1, "ahead").stair(0, 0, 1, "back");
            Result r = s.build(true);
            return s.facing(r.world, 0, 0, -1).equals(ahead.getOpposite().getSerializedName())
               && s.facing(r.world, 0, 0, 1).equals(ahead.getSerializedName())
               && r.plan.stairFixes().size() == 2 && r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
         });
      }
      everyWay("chairs with their backs to the room are left alone", ahead -> {
         Scene s = new Scene(ahead).put(0, 0, 0, "oak_fence").put(0, 1, 0, "spruce_pressure_plate");
         s.stair(0, 0, -1, "back").stair(0, 0, 1, "ahead");
         Result r = s.build(true);
         return r.plan.stairFixes().isEmpty() && r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
      });
      everyWay("a bench against a railing is left alone", ahead -> {
         Scene s = new Scene(ahead);
         for (int u = 0; u < 4; u++) {
            s.put(u, 0, 1, "oak_fence");
            s.stair(u, 0, 0, "ahead");
         }
         Result r = s.build(true);
         return r.plan.stairFixes().isEmpty() && r.issues.isEmpty() ? null : r.plan.stairFixes() + " " + r.issues;
      });
      everyWay("two chairs backing onto a slab table are reported, not turned", ahead -> {
         Scene s = new Scene(ahead).put(0, 0, 0, "spruce_slab[type=top]");
         s.stair(0, 0, -1, "ahead").stair(0, 0, 1, "back");
         Result r = s.build(true);
         return r.plan.stairFixes().isEmpty() && r.issues.size() == 2 ? null : r.plan.stairFixes() + " " + r.issues;
      });
      everyWay("auto_connect off changes no chair", ahead -> {
         Scene s = new Scene(ahead).put(0, 0, 0, "oak_fence").put(0, 1, 0, "spruce_pressure_plate");
         s.stair(0, 0, -1, "ahead");
         FakeWorld world = s.ground();
         CommandPlanner.Options exact = FakeWorld.options(true);
         exact.autoConnect = false;
         CommandPlanner.Plan plan = world.build(s.wanted(), exact);
         return plan.stairFixes().isEmpty() ? null : plan.stairFixes().toString();
      });
   }

   private static void quiet(String name, java.util.function.Function<Direction, Scene> scene) {
      everyWay(name, ahead -> {
         Result r = scene.apply(ahead).build(true);
         var built = scene.apply(ahead).asBuilt();
         return r.plan.stairFixes().isEmpty() && r.issues.isEmpty() && built.isEmpty() ? null
            : r.plan.stairFixes() + " " + r.issues + " " + built;
      });
   }

   private static void silent() {
      quiet("a chair in front of a one block deep counter", ahead -> step(ahead, 3, 1, "back", "dark_oak_planks"));
      quiet("a desk against a wall", ahead -> {
         Scene s = step(ahead, 1, 1, "back", "oak_planks");
         for (int y = 0; y <= 3; y++) {
            s.put(0, y, 2, "stone_bricks");
         }
         return s;
      });
      quiet("a long table of top slabs", ahead -> step(ahead, 2, 4, "back", "spruce_slab[type=top]"));
      quiet("a long table of crafting tables", ahead -> step(ahead, 1, 4, "back", "crafting_table"));
      quiet("a table with chairs on both sides", ahead -> step(ahead, 2, 2, "back", "oak_planks").stair(0, 0, 3, "ahead")
         .stair(1, 0, 3, "ahead"));
      quiet("a big table with chairs on both sides", ahead -> step(ahead, 2, 3, "back", "oak_planks").stair(0, 0, 4, "ahead")
         .stair(1, 0, 4, "ahead"));
      quiet("a bench with trapdoor armrests before a stage", ahead -> step(ahead, 3, 4, "back", "oak_planks")
         .put(-1, 0, 0, "spruce_trapdoor[facing=" + ahead.getCounterClockWise().getSerializedName() + ",half=bottom,open=true]")
         .put(3, 0, 0, "spruce_trapdoor[facing=" + ahead.getClockWise().getSerializedName() + ",half=bottom,open=true]"));
      quiet("rows of seats before a stage", ahead -> {
         Scene s = step(ahead, 3, 4, "back", "oak_planks");
         for (int u = 0; u < 3; u++) {
            s.stair(u, 0, -2, "back");
         }
         return s;
      });
      quiet("a free standing bench on a flat floor", ahead -> new Scene(ahead).stair(0, 0, 0, "ahead").stair(1, 0, 0, "ahead"));
      quiet("a flower bed edged with stairs", ahead -> {
         Scene s = step(ahead, 3, 4, "back", "dirt");
         for (int u = 0; u < 3; u++) {
            for (int d = 1; d <= 4; d++) {
               s.put(u, 1, d, "poppy");
            }
         }
         return s;
      });
      quiet("a gable roof", ahead -> {
         Scene s = new Scene(ahead);
         for (int u = 0; u < 4; u++) {
            for (int k = 0; k < 3; k++) {
               s.stair(u, 3 + k, k, "ahead").stair(u, 3 + k, 6 - k, "back");
            }
            s.put(u, 5, 3, "spruce_planks");
         }
         return s;
      });
      quiet("eaves round a flat roof high above the ground", ahead -> {
         Scene s = new Scene(ahead);
         for (int u = 0; u < 4; u++) {
            for (int d = 1; d <= 4; d++) {
               s.put(u, 4, d, "spruce_planks");
            }
            s.stair(u, 4, 0, "back");
         }
         return s;
      });
      quiet("a plinth of stairs along a wall", ahead -> {
         Scene s = new Scene(ahead);
         for (int u = 0; u < 4; u++) {
            s.stair(u, 0, 0, "ahead");
            for (int y = 0; y <= 3; y++) {
               s.put(u, y, 1, "stone_bricks");
            }
         }
         return s;
      });
      quiet("merlons of stairs on a flat roof", ahead -> {
         Scene s = new Scene(ahead);
         for (int u = 0; u < 4; u++) {
            for (int d = -4; d <= 1; d++) {
               s.put(u, 4, d, "stone_bricks");
            }
            s.stair(u, 5, 0, "ahead");
            s.put(u, 5, 1, "stone_bricks");
         }
         return s;
      });
   }

   private static void seats() {
      everyWay("a bench on a flat floor is listed with the way its sitter looks", ahead -> {
         Scene s = new Scene(ahead).stair(0, 0, 0, "ahead").stair(1, 0, 0, "ahead").stair(2, 0, 0, "ahead");
         Result r = s.build(true);
         List<String> seats = r.plan.seats();
         return seats.size() == 1 && seats.get(0).contains("3 seat")
            && seats.get(0).contains("sitter looks " + ahead.getOpposite().getSerializedName()) ? null : seats.toString();
      });
      everyWay("steps and roofs are not listed as seats", ahead -> {
         Result a = step(ahead, 2, 4, "ahead", "stone_bricks").build(true);
         Result b = flight(ahead, 4, "ahead").build(true);
         return a.plan.seats().isEmpty() && b.plan.seats().isEmpty() ? null : a.plan.seats() + " " + b.plan.seats();
      });
   }
}
