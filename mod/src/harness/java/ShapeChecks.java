import com.mcpbuilder.world.AutoConnector;
import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.Details;
import com.mcpbuilder.world.SupportCheck;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/** Trapdoor decorations in all four directions, and support problems judged by real shapes. */
final class ShapeChecks {
   static void run() {
      System.out.println("trapdoor decorations");
      decorations();
      System.out.println("camera angles");
      cameraAngles();
      System.out.println("support");
      support();
   }

   private static void cameraAngles() {
      var eye = new net.minecraft.world.phys.Vec3(0, 10, 0);
      Object[][] cases = {{0, 10, 5, 0.0, 0.0}, {-5, 10, 0, 90.0, 0.0}, {5, 10, 0, -90.0, 0.0}, {0, 5, 5, 0.0, 45.0}};
      for (Object[] c : cases) {
         float[] a = com.mcpbuilder.client.FreeCamera.lookAt(eye,
            new net.minecraft.world.phys.Vec3((Integer)c[0], (Integer)c[1], (Integer)c[2]));
         Harness.check("camera looking at " + c[0] + "," + c[1] + "," + c[2] + " has yaw " + c[3] + " pitch " + c[4],
            Math.abs(a[0] - (Double)c[3]) < 0.01 && Math.abs(a[1] - (Double)c[4]) < 0.01, a[0] + " " + a[1]);
      }
   }

   private static AABB box(BlockState state, BlockPos pos) {
      return state.getShape(AutoConnector.reader(new FakeWorld(), Map.of()), pos).bounds().move(pos);
   }

   private static boolean near(double a, double b) {
      return Math.abs(a - b) < 1.0E-6;
   }

   /** Does the panel touch the shared face between its own cell and the neighbour in that direction? */
   private static boolean touches(AABB b, BlockPos cell, Direction toward) {
      int step = toward.getAxisDirection().getStep();
      double face = cell.get(toward.getAxis()) + (step > 0 ? 1 : 0);
      double edge = step > 0 ? b.max(toward.getAxis()) : b.min(toward.getAxis());
      double thickness = b.max(toward.getAxis()) - b.min(toward.getAxis());
      return near(face, edge) && thickness < 0.2;
   }

   private static void decorations() {
      BlockState wood = FakeWorld.target("minecraft:spruce_trapdoor").state();
      for (Direction outward : Direction.Plane.HORIZONTAL) {
         Direction along = outward.getClockWise();
         // A window 2 wide and 2 high in a wall whose outside faces 'outward'.
         BlockPos a = new BlockPos(10, 5, 10);
         BlockPos b = a.relative(along).above();

         Map<BlockPos, CommandPlanner.Target> shutters = Details.plan("window_shutters", a, b, outward, wood);
         List<String> wrong = new ArrayList<>();
         shutters.forEach((pos, t) -> {
            BlockPos wall = pos.relative(outward.getOpposite());
            if (!touches(box(t.state(), pos), pos, outward.getOpposite())) {
               wrong.add("not flat on the wall: " + pos.toShortString());
            }
            if (wall.equals(a) || wall.equals(b) || wall.equals(a.above()) || wall.equals(b.below())) {
               wrong.add("covers the window: " + pos.toShortString());
            }
         });
         Harness.check("shutters facing " + outward.getName() + " flank the window, flat on the wall",
            shutters.size() == 4 && wrong.isEmpty(), shutters.size() + " " + wrong);

         Map<BlockPos, CommandPlanner.Target> apron = Details.plan("apron", a, b, outward, wood);
         Harness.check("apron facing " + outward.getName() + " lies against the wall", apron.entrySet().stream()
            .allMatch(e -> touches(box(e.getValue().state(), e.getKey()), e.getKey(), outward.getOpposite())), null);

         Map<BlockPos, CommandPlanner.Target> sill = Details.plan("window_sill", a, b, outward, wood);
         Harness.check("sill facing " + outward.getName() + " is a ledge right under the window", sill.size() == 2
            && sill.entrySet().stream().allMatch(e -> {
               AABB shape = box(e.getValue().state(), e.getKey());
               return e.getKey().getY() == a.getY() - 1 && near(shape.maxY, a.getY()) && shape.maxY - shape.minY < 0.2;
            }), sill.keySet());
      }

      BlockPos bed = new BlockPos(0, 0, 0);
      Map<BlockPos, CommandPlanner.Target> edge = Details.plan("planter_edge", bed, bed.offset(2, 0, 1), null, wood);
      Harness.check("planter edge rings the bed", edge.size() == 10, edge.size());
      Harness.check("every planter panel lies against the soil", edge.entrySet().stream().allMatch(e -> {
         for (Direction dir : Direction.Plane.HORIZONTAL) {
            BlockPos soil = e.getKey().relative(dir);
            if (soil.getX() >= 0 && soil.getX() <= 2 && soil.getZ() >= 0 && soil.getZ() <= 1) {
               return touches(box(e.getValue().state(), e.getKey()), e.getKey(), dir);
            }
         }
         return false;
      }), null);

      Map<BlockPos, CommandPlanner.Target> table = Details.plan("tabletop", bed, bed.offset(1, 0, 0), null, wood);
      Harness.check("tabletop is a thin surface at the top of the cell", table.entrySet().stream().allMatch(e -> {
         AABB shape = box(e.getValue().state(), e.getKey());
         return near(shape.maxY, 1.0) && shape.maxY - shape.minY < 0.2;
      }), null);

      try {
         Details.plan("cornice", bed, bed.offset(2, 0, 2), Direction.NORTH, wood);
         Harness.check("a run that is not flat in the wall is refused", false, null);
      } catch (RuntimeException expected) {
         Harness.check("a run that is not flat in the wall is refused", true, null);
      }
   }

   private static List<SupportCheck.Issue> issues(FakeWorld world, Object... posAndState) {
      Map<BlockPos, CommandPlanner.Target> wanted = FakeWorld.wanted(posAndState);
      CommandPlanner.Options options = FakeWorld.options(true);
      options.gapFix = com.mcpbuilder.world.GapRules.Mode.OFF;
      CommandPlanner.Plan plan = CommandPlanner.plan(world, wanted, options);
      Map<BlockPos, BlockState> overlay = new java.util.HashMap<>();
      plan.toPlace().forEach((pos, t) -> overlay.put(pos, t.state()));
      return SupportCheck.check(world, overlay, wanted.keySet(), 20);
   }

   private static boolean has(List<SupportCheck.Issue> issues, String kind, int x, int y, int z) {
      return issues.stream().anyMatch(i -> i.kind().equals(kind) && i.pos().equals(new BlockPos(x, y, z)));
   }

   private static FakeWorld ground() {
      FakeWorld world = new FakeWorld();
      for (int x = -3; x <= 6; x++) {
         for (int z = -3; z <= 3; z++) {
            world.blocks.put(new BlockPos(x, -1, z), FakeWorld.target("minecraft:stone").state());
         }
      }
      return world;
   }

   private static void support() {
      BlockPos at = new BlockPos(0, 0, 0);
      List<SupportCheck.Issue> onSlab = issues(ground(), at, "minecraft:stone_slab", at.above(), "minecraft:oak_fence");
      Harness.check("a fence on a bottom slab hovers", has(onSlab, "gap", 0, 1, 0), onSlab);
      List<SupportCheck.Issue> onTop = issues(ground(), at, "minecraft:stone_slab[type=top]", at.above(), "minecraft:oak_fence");
      Harness.check("a fence on a top slab does not", onTop.isEmpty(), onTop);
      List<SupportCheck.Issue> torch = issues(ground(), at.above(3), "minecraft:torch");
      Harness.check("a torch in mid air would break", has(torch, "breaks", 0, 3, 0), torch);
      List<SupportCheck.Issue> cloud = issues(ground(), at.above(5), "minecraft:stone", at.offset(1, 5, 0), "minecraft:stone");
      Harness.check("a loose group is reported once as floating",
         cloud.size() == 1 && cloud.get(0).kind().equals("floating"), cloud);
      List<SupportCheck.Issue> tower = issues(ground(), at, "minecraft:stone", at.above(), "minecraft:stone", at.above(2), "minecraft:torch");
      Harness.check("a grounded column with a torch is clean", tower.isEmpty(), tower);
      List<SupportCheck.Issue> lantern = issues(ground(), at.above(3), "minecraft:stone", at.above(2), "minecraft:lantern[hanging=true]", at, "minecraft:stone", at.above(), "minecraft:stone", at.offset(1, 1, 0), "minecraft:stone");
      Harness.check("a hanging lantern under a block is fine", !has(lantern, "breaks", 0, 2, 0), lantern);
   }
}
