import com.mcpbuilder.world.AutoConnector;
import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.GapRules;
import com.mcpbuilder.world.SupportCheck;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.ChainBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;

/** Half block slits: closed where nobody wants them, left alone where they are the design. */
final class GapChecks {
   private static final String BOTTOM = "minecraft:stone_slab[type=bottom]";
   private static final String TOP = "minecraft:stone_slab[type=top]";

   static void run() {
      System.out.println("half block gaps: the cafe entrance");
      cafeEntrance();
      System.out.println("half block gaps: things on a bottom slab, posts under a top slab");
      mistakes();
      System.out.println("half block gaps: designs that must stay as written");
      intended();
      System.out.println("half block gaps: separate calls and blocks already in the world");
      ownership();
      System.out.println("half block gaps: every block in the game");
      everySlab();
      everyBlockOnABottomSlab();
   }

   private static BlockPos at(int x, int y, int z) {
      return new BlockPos(x, y, z);
   }

   private static FakeWorld ground() {
      FakeWorld world = new FakeWorld();
      for (int x = -4; x <= 24; x++) {
         for (int z = -5; z <= 5; z++) {
            world.blocks.put(at(x, -1, z), FakeWorld.target("minecraft:stone").state());
         }
      }
      return world;
   }

   private static String type(FakeWorld world, BlockPos pos) {
      BlockState s = world.get(pos);
      return s.getBlock() instanceof SlabBlock ? s.getValue(SlabBlock.TYPE).getSerializedName() : s.getBlock().toString();
   }

   private static List<SupportCheck.Issue> issues(FakeWorld world, Iterable<BlockPos> positions) {
      List<BlockPos> list = new ArrayList<>();
      positions.forEach(list::add);
      return SupportCheck.check(world, Map.of(), list, 100);
   }

   private static void cafeEntrance() {
      FakeWorld world = ground();
      for (int x = 11; x <= 19; x++) {
         for (int z = -2; z <= 0; z++) {
            world.blocks.put(at(x, -1, z), FakeWorld.target("minecraft:stone").state());
         }
         for (int y = 0; y <= 4; y++) {
            world.blocks.put(at(x, y, 0), FakeWorld.target("minecraft:black_concrete").state());
         }
      }
      // Exactly netcafe_gen.py: wall pillars, a top slab canopy and two hanging soul lanterns.
      Map<BlockPos, CommandPlanner.Target> wanted = new LinkedHashMap<>();
      for (int x = 12; x <= 18; x++) {
         for (int z = -2; z <= -1; z++) {
            wanted.put(at(x, 3, z), FakeWorld.target("minecraft:polished_blackstone_slab[type=top]"));
         }
      }
      for (int x : new int[]{12, 18}) {
         for (int y = 0; y <= 2; y++) {
            wanted.put(at(x, y, -2), FakeWorld.target("minecraft:polished_blackstone_wall"));
         }
      }
      for (int x : new int[]{13, 17}) {
         wanted.put(at(x, 2, -1), FakeWorld.target("minecraft:soul_lantern[hanging=true]"));
      }
      CommandPlanner.Plan plan = world.build(wanted, FakeWorld.options(true));

      Harness.check("both pillars meet the canopy",
         type(world, at(12, 3, -2)).equals("double") && type(world, at(18, 3, -2)).equals("double"),
         type(world, at(12, 3, -2)) + " " + type(world, at(18, 3, -2)));
      Harness.check("both lanterns get something to hang from",
         type(world, at(13, 3, -1)).equals("double") && type(world, at(17, 3, -1)).equals("double"), null);
      long unchanged = wanted.keySet().stream().filter(p -> p.getY() == 3 && type(world, p).equals("top")).count();
      Harness.check("the other 10 canopy slabs stay top slabs", unchanged == 10 && plan.gapFixes().size() == 4,
         unchanged + " unchanged, " + plan.gapFixes().size() + " fixes");
      var left = issues(world, wanted.keySet());
      Harness.check("no gap, falling lantern or floating part is left", left.isEmpty(), left);

      CommandPlanner.Options off = FakeWorld.options(true);
      off.gapFix = GapRules.Mode.OFF;
      FakeWorld raw = ground();
      CommandPlanner.Plan unfixed = CommandPlanner.plan(raw, wanted, off);
      raw.execute(unfixed);
      var found = issues(raw, wanted.keySet());
      Harness.check("with gap_fix=off nothing changes and the pillar gaps are reported",
         unfixed.gapFixes().isEmpty() && found.stream().filter(i -> i.kind().equals("gap")).count() >= 2, found);
   }

   /** Builds the given column on stone and returns the slab types at the asked position afterwards. */
   private static void expectDouble(String name, BlockPos slab, Object... column) {
      FakeWorld world = ground();
      world.build(FakeWorld.wanted(column), FakeWorld.options(true));
      List<BlockPos> positions = new ArrayList<>();
      for (int i = 0; i < column.length; i += 2) {
         positions.add((BlockPos)column[i]);
      }
      boolean gap = issues(world, positions).stream().anyMatch(i -> i.kind().equals("gap"));
      Harness.check(name + " -> slab becomes double", type(world, slab).equals("double") && !gap,
         type(world, slab) + " " + issues(world, positions));
   }

   private static void mistakes() {
      BlockPos a = at(0, 0, 0);
      for (String item : new String[]{"oak_fence", "cobblestone_wall", "oak_fence_gate", "chest", "barrel", "crafting_table",
         "furnace", "campfire", "flower_pot", "red_carpet", "lectern", "cauldron", "anvil", "enchanting_table",
         "brewing_stand", "decorated_pot", "skeleton_skull", "rail", "torch", "lantern", "candle", "glass_pane",
         "iron_bars", "iron_chain", "end_rod[facing=up]", "oak_door", "red_bed[facing=east]", "snow", "bell",
         "smoker", "blast_furnace", "jukebox", "bookshelf", "cartography_table", "smithing_table", "loom", "composter",
         "beehive", "chiseled_bookshelf", "oak_sign", "armor_stand_is_an_entity", "hopper", "stonecutter", "grindstone[face=floor]",
         "daylight_detector", "scaffolding", "potted_cactus", "turtle_egg", "sea_pickle"}) {
         if (item.endsWith("_is_an_entity")) {
            continue;
         }
         expectDouble(item + " on a bottom slab", a, a, BOTTOM, a.above(), "minecraft:" + item);
      }

      for (String post : new String[]{"cobblestone_wall", "oak_fence", "iron_bars", "glass_pane", "iron_chain",
         "end_rod[facing=up]", "lightning_rod[facing=up]"}) {
         expectDouble("2 high " + post + " under a top slab", at(0, 2, 0),
            a, "minecraft:" + post, at(0, 1, 0), "minecraft:" + post, at(0, 2, 0), TOP);
      }
      expectDouble("a single chain under a top slab", at(0, 1, 0), a, "minecraft:iron_chain", at(0, 1, 0), TOP);
      expectDouble("a hanging lantern under a top slab", at(0, 1, 0), a, "minecraft:lantern[hanging=true]", at(0, 1, 0), TOP);
      expectDouble("a hanging sign under a top slab", at(0, 1, 0), a, "minecraft:oak_hanging_sign", at(0, 1, 0), TOP);
      expectDouble("a free standing log pillar under a top slab", at(0, 2, 0),
         a, "minecraft:oak_log", at(0, 1, 0), "minecraft:oak_log", at(0, 2, 0), TOP);
      expectDouble("a free standing stone pillar on a bottom slab", a,
         a, BOTTOM, at(0, 1, 0), "minecraft:stone_bricks", at(0, 2, 0), "minecraft:stone_bricks");
      expectDouble("a fence post on a full column under a top slab", at(0, 3, 0),
         a, "minecraft:stone", at(0, 1, 0), "minecraft:stone", at(0, 2, 0), "minecraft:oak_fence", at(0, 3, 0), TOP);
      expectDouble("a door under a top slab lintel", at(0, 2, 0),
         a, "minecraft:oak_door[half=lower]", at(0, 1, 0), "minecraft:oak_door[half=upper]", at(0, 2, 0), TOP);
      expectDouble("a waterlogged bottom slab under a fence", a,
         a, "minecraft:stone_slab[type=bottom,waterlogged=true]", a.above(), "minecraft:oak_fence");

      // A pillar built by place calls in either order gives the same result.
      expectDouble("the slab listed after the post", at(0, 2, 0),
         at(0, 2, 0), TOP, at(0, 1, 0), "minecraft:oak_fence", a, "minecraft:oak_fence");
   }

   private static void expectUntouched(String name, boolean expectWarning, Object... blocks) {
      FakeWorld world = ground();
      Map<BlockPos, CommandPlanner.Target> wanted = FakeWorld.wanted(blocks);
      CommandPlanner.Plan plan = world.build(wanted, FakeWorld.options(true));
      boolean warned = issues(world, wanted.keySet()).stream().anyMatch(i -> i.kind().equals("gap"));
      Harness.check(name + " -> untouched, " + (expectWarning ? "reported" : "not reported"),
         plan.gapFixes().isEmpty() && warned == expectWarning, plan.gapFixes() + " " + issues(world, wanted.keySet()));
   }

   private static void intended() {
      BlockPos a = at(0, 0, 0);
      // The desks of the same cafe: a top slab over the floor.
      Map<Object, Object> desk = new LinkedHashMap<>();
      for (int x = 0; x <= 2; x++) {
         for (int z = 0; z <= 2; z++) {
            desk.put(at(x, 0, z), "minecraft:polished_deepslate");
         }
      }
      desk.put(at(1, 1, 1), TOP);
      expectUntouched("a top slab desk above the floor", false, flat(desk));
      expectUntouched("stacked bottom slabs used as shelves", false, a, BOTTOM, a.above(), BOTTOM);
      expectUntouched("two top slabs above each other", false, a, TOP, a.above(), TOP);
      expectUntouched("stairs resting on a bottom slab", false, a, BOTTOM, a.above(), "minecraft:oak_stairs");
      expectUntouched("a chest under a top slab ceiling", false, a, "minecraft:chest", a.above(), TOP);
      expectUntouched("a standing lantern under a top slab ceiling", false, a, "minecraft:lantern", a.above(), TOP);
      expectUntouched("a fence on a top slab", false, a, TOP, a.above(), "minecraft:oak_fence");
      expectUntouched("a fence under a bottom slab", false,
         a, "minecraft:oak_fence", a.above(), "minecraft:oak_fence", at(0, 2, 0), BOTTOM);
      expectUntouched("a lantern hanging under a bottom slab", false, a, "minecraft:lantern[hanging=true]", a.above(), BOTTOM);
      expectUntouched("a ladder above a bottom slab", false,
         a, BOTTOM, a.above(), "minecraft:ladder[facing=east]", at(-1, 1, 0), "minecraft:stone");
      expectUntouched("a wall torch above a bottom slab", false,
         a, BOTTOM, a.above(), "minecraft:wall_torch[facing=east]", at(-1, 1, 0), "minecraft:stone");
      expectUntouched("a chest on a full block", false, a, "minecraft:stone", a.above(), "minecraft:chest");
      expectUntouched("a torch on a chest", false, a, "minecraft:chest", a.above(), "minecraft:lantern");
      expectUntouched("a hopper on a full block", false, a, "minecraft:stone", a.above(), "minecraft:hopper");
      expectUntouched("a post meeting an upside down stair", false,
         a, "minecraft:oak_fence", a.above(), "minecraft:oak_fence", at(0, 2, 0), "minecraft:oak_stairs[half=top]");
      // Unclear cases are reported and left to the designer.
      expectUntouched("a one block railing under a top slab", true, a, "minecraft:oak_fence", a.above(), TOP);
      expectUntouched("a lone full block on a bottom slab", true, a, BOTTOM, a.above(), "minecraft:stone");
      expectUntouched("a post under a top trapdoor", true,
         a, "minecraft:cobblestone_wall", a.above(), "minecraft:cobblestone_wall", at(0, 2, 0), "minecraft:oak_trapdoor[half=top]");
   }

   private static Object[] flat(Map<Object, Object> map) {
      List<Object> out = new ArrayList<>();
      map.forEach((k, v) -> {
         out.add(k);
         out.add(v);
      });
      return out.toArray();
   }

   private static void ownership() {
      BlockPos a = at(0, 0, 0);

      FakeWorld foreign = ground();
      foreign.blocks.put(a, FakeWorld.target(BOTTOM).state());
      CommandPlanner.Plan plan = foreign.build(FakeWorld.wanted(a.above(), "minecraft:chest"), FakeWorld.options(true));
      var reported = issues(foreign, List.of(a.above()));
      Harness.check("a slab that was already there is not changed, but reported",
         type(foreign, a).equals("bottom") && plan.gapFixes().isEmpty()
            && reported.stream().anyMatch(i -> i.message().contains("gap_fix=all")), reported);

      FakeWorld allowed = ground();
      allowed.blocks.put(a, FakeWorld.target(BOTTOM).state());
      CommandPlanner.Options all = FakeWorld.options(true);
      all.gapFix = GapRules.Mode.ALL;
      CommandPlanner.Plan changed = allowed.build(FakeWorld.wanted(a.above(), "minecraft:chest"), all);
      Harness.check("gap_fix=all changes it and records it for undo",
         type(allowed, a).equals("double") && changed.previous().containsKey(a), type(allowed, a));
      allowed.run(CommandPlanner.restoreCommands(changed.previous(), true));
      Harness.check("undo brings the bottom slab back", type(allowed, a).equals("bottom") && allowed.get(a.above()).isAir(), null);

      // A big build arrives layer by layer: the canopy call comes after the pillar call, and the other way round.
      FakeWorld layers = ground();
      layers.build(FakeWorld.wanted(a, "minecraft:cobblestone_wall", at(0, 1, 0), "minecraft:cobblestone_wall"), FakeWorld.options(true));
      layers.build(FakeWorld.wanted(at(0, 2, 0), TOP), FakeWorld.options(true));
      Harness.check("canopy sent after the pillar: fixed", type(layers, at(0, 2, 0)).equals("double"), type(layers, at(0, 2, 0)));

      FakeWorld later = ground();
      later.build(FakeWorld.wanted(a, BOTTOM), FakeWorld.options(true));
      CommandPlanner.Options owned = FakeWorld.options(true);
      owned.ownedByUs = a::equals;
      later.build(FakeWorld.wanted(a.above(), "minecraft:oak_fence"), owned);
      Harness.check("item sent after our own slab: fixed", type(later, a).equals("double"), type(later, a));

      FakeWorld filtered = ground();
      filtered.blocks.put(a, FakeWorld.target(BOTTOM).state());
      CommandPlanner.Options keep = FakeWorld.options(true);
      keep.gapFix = GapRules.Mode.ALL;
      keep.replaceFilter = BlockState::isAir;
      filtered.build(FakeWorld.wanted(a.above(), "minecraft:chest"), keep);
      Harness.check("a replace filter still protects the old slab", type(filtered, a).equals("bottom"), type(filtered, a));
   }

   private static void everySlab() {
      List<String> failed = new ArrayList<>();
      int slabs = 0;
      List<String> posts = new ArrayList<>();
      for (Block block : BuiltInRegistries.BLOCK) {
         String id = BuiltInRegistries.BLOCK.getKey(block).toString();
         if (block instanceof SlabBlock) {
            slabs++;
            FakeWorld world = ground();
            world.build(FakeWorld.wanted(at(0, 0, 0), "minecraft:cobblestone_wall", at(0, 1, 0), "minecraft:cobblestone_wall",
               at(0, 2, 0), id + "[type=top]", at(4, 0, 0), id + "[type=bottom]", at(4, 1, 0), "minecraft:chest"), FakeWorld.options(true));
            if (!type(world, at(0, 2, 0)).equals("double") || !type(world, at(4, 0, 0)).equals("double")) {
               failed.add(id);
            }
         } else if (block instanceof WallBlock || block instanceof FenceBlock || block instanceof IronBarsBlock || block instanceof ChainBlock) {
            posts.add(id);
         }
      }
      Harness.check("all " + slabs + " slab kinds close both kinds of gap", failed.isEmpty(), failed);

      List<String> short_ = new ArrayList<>();
      for (String post : posts) {
         FakeWorld world = ground();
         world.build(FakeWorld.wanted(at(0, 0, 0), post, at(0, 1, 0), post, at(0, 2, 0), TOP), FakeWorld.options(true));
         if (!type(world, at(0, 2, 0)).equals("double")) {
            short_.add(post);
         }
      }
      Harness.check("all " + posts.size() + " walls, fences, panes, bars and chains reach the slab above", short_.isEmpty(), short_);
   }

   /** Anything standing on a bottom slab with a visible slit must be closed, reported, or belong to a known exception. */
   private static void everyBlockOnABottomSlab() {
      int tried = 0;
      int closed = 0;
      int reported = 0;
      Map<String, List<String>> silent = new TreeMap<>();
      // Only reported, never changed: should be building material and trapdoors, not things.
      List<String> objectsOnlyReported = new ArrayList<>();
      var empty = AutoConnector.reader(new FakeWorld(), Map.of());

      for (Block block : BuiltInRegistries.BLOCK) {
         BlockState state = block.defaultBlockState();
         if (state.isAir() || !state.getFluidState().isEmpty()) {
            continue;
         }
         var outline = state.getShape(empty, BlockPos.ZERO);
         if (outline.isEmpty() || outline.bounds().minY > 1.0E-4) {
            continue; // nothing to see, or it does not rest on its floor
         }
         tried++;
         String id = BuiltInRegistries.BLOCK.getKey(block).getPath();
         FakeWorld world = new FakeWorld();
         world.blocks.put(at(0, -1, 0), FakeWorld.target("minecraft:stone").state());
         world.blocks.put(at(0, 0, 0), FakeWorld.target(BOTTOM).state());
         Map<BlockPos, CommandPlanner.Target> wanted = new LinkedHashMap<>();
         wanted.put(at(0, 0, 0), FakeWorld.target(BOTTOM));
         wanted.put(at(0, 1, 0), new CommandPlanner.Target(state, java.util.Set.of()));
         CommandPlanner.Options options = FakeWorld.options(true);
         options.multipart = false;
         CommandPlanner.Plan plan = CommandPlanner.plan(world, wanted, options);

         if (!plan.gapFixes().isEmpty()) {
            closed++;
            continue;
         }
         Map<BlockPos, BlockState> overlay = new java.util.HashMap<>();
         plan.toPlace().forEach((p, t) -> overlay.put(p, t.state()));
         var finding = GapRules.between(AutoConnector.reader(world, overlay), at(0, 0, 0));
         if (finding != null) {
            reported++;
            if (!(block instanceof net.minecraft.world.level.block.TrapDoorBlock)
               && !state.isCollisionShapeFullBlock(AutoConnector.reader(world, overlay), at(0, 1, 0))) {
               objectsOnlyReported.add(id);
            }
            continue;
         }
         silent.computeIfAbsent(group(block, id), k -> new ArrayList<>()).add(id);
      }

      System.out.println("        " + tried + " blocks rest on their floor: " + closed + " closed, " + reported + " reported");
      silent.forEach((group, ids) -> System.out.println("        silent, " + group + ": " + ids.size()
         + (group.equals("OTHER") || ids.size() <= 6 ? " " + ids : " e.g. " + ids.subList(0, 4))));
      Harness.check("only full cubes and trapdoors are left for the designer", objectsOnlyReported.isEmpty(), objectsOnlyReported);
      Harness.check("no block is silently left floating on a bottom slab outside the known exceptions",
         !silent.containsKey("OTHER"), silent.get("OTHER"));
   }

   private static String group(Block block, String id) {
      if (block instanceof SlabBlock || block instanceof net.minecraft.world.level.block.StairBlock) {
         return "slabs and stairs (layered on purpose)";
      }
      if (block instanceof net.minecraft.world.level.block.VineBlock || block instanceof net.minecraft.world.level.block.MultifaceBlock
         || block instanceof net.minecraft.world.level.block.LadderBlock || id.contains("wall_") && !id.endsWith("_wall")) {
         return "held by a wall";
      }
      if (block instanceof net.minecraft.world.level.block.CeilingHangingSignBlock) {
         return "hanging from above";
      }
      if (block instanceof net.minecraft.world.level.block.BaseFireBlock) {
         return "fire";
      }
      return "OTHER";
   }
}
