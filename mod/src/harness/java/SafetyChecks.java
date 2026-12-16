import com.mcpbuilder.walk.Walker;
import com.mcpbuilder.world.AutoConnector;
import com.mcpbuilder.world.BlockData;
import com.mcpbuilder.world.RawCommands;
import com.mcpbuilder.world.SummonCommand;
import com.mcpbuilder.world.SupportCheck;
import com.mcpbuilder.world.UndoHistory;
import com.mcpbuilder.world.UndoRules;
import com.mcpbuilder.world.WalkWorld;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.TagParser;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/** Undo safety, container detection, block data commands, summon tracking and doors on the way. */
final class SafetyChecks {
   static void run() throws Exception {
      history();
      changed();
      summons();
      rawBoxes();
      blockData();
      doors();
      entities();
   }

   private static BlockState state(String s) {
      return FakeWorld.target(s).state();
   }

   private static void history() {
      System.out.println("undo history");
      UndoHistory history = new UndoHistory(() -> 3);
      Map<BlockPos, BlockState> one = Map.of(BlockPos.ZERO, state("minecraft:stone"));
      int a = history.push("a", "srv|minecraft:overworld", one, one, Map.of());
      int b = history.push("b", "srv|minecraft:overworld", one, one, Map.of());
      List<UndoHistory.Entry> top = history.peek(1);
      Harness.check("looking at the newest entry does not remove it", history.peek(5).size() == 2 && top.get(0).id() == b, top);
      Harness.check("an entry knows its world", history.placed("srv|minecraft:overworld", BlockPos.ZERO)
         && !history.placed("srv|minecraft:the_nether", BlockPos.ZERO), null);
      UndoHistory.Entry newest = top.get(0);
      history.remove(newest);
      Harness.check("a removed entry is gone", history.peek(5).size() == 1 && history.peek(1).get(0).id() == a, null);
      int c = history.push("c", "srv|minecraft:overworld", one, one, Map.of());
      history.restore(newest);
      Harness.check("an entry whose undo was cut short returns to its old place",
         history.peek(5).stream().map(UndoHistory.Entry::id).toList().equals(List.of(c, b, a)), history.peek(5));

      UndoHistory summons = new UndoHistory(() -> 5);
      int build = summons.push("build", "w", one, one, Map.of());
      int first = summons.pushEntities("w", List.of(UUID.randomUUID()), 1000);
      int second = summons.pushEntities("w", List.of(UUID.randomUUID()), 5000);
      Harness.check("summons in a row are one undo step", first == second && summons.peek(1).get(0).entities().size() == 2, summons.peek(5));
      int later = summons.pushEntities("w", List.of(UUID.randomUUID()), 5000 + UndoHistory.SUMMON_MERGE_MILLIS);
      Harness.check("a summon long after is its own step", later != first, later);
      Harness.check("a summon in another world is its own step",
         summons.pushEntities("other", List.of(UUID.randomUUID()), 5001 + UndoHistory.SUMMON_MERGE_MILLIS) != later, null);
      Harness.check("summons do not push the build out", summons.peek(9).stream().anyMatch(e -> e.id() == build), summons.peek(9));
   }

   private static void changed(String name, String now, String placed, String before, boolean expected) {
      Harness.check(name, UndoRules.changedByOthers(state(now), state(placed), state(before)) == expected, now);
   }

   private static void changed() {
      System.out.println("undo after somebody else built");
      changed("another block in our place is theirs", "minecraft:gold_block", "minecraft:stone", "minecraft:air", true);
      changed("a chest where we cleared to air is theirs", "minecraft:chest", "minecraft:air", "minecraft:dirt", true);
      changed("our block untouched", "minecraft:stone", "minecraft:stone", "minecraft:air", false);
      changed("our door opened", "minecraft:oak_door[open=true]", "minecraft:oak_door", "minecraft:air", false);
      changed("our block broken", "minecraft:air", "minecraft:stone", "minecraft:dirt", false);
      changed("water ran into our hole", "minecraft:water", "minecraft:air", "minecraft:stone", false);
      changed("not placed yet", "minecraft:dirt", "minecraft:stone", "minecraft:dirt", false);
      changed("grass died under something", "minecraft:dirt", "minecraft:grass_block", "minecraft:air", false);
      changed("our copper oxidized", "minecraft:exposed_copper", "minecraft:copper_block", "minecraft:air", false);
      changed("our copper stairs were waxed", "minecraft:waxed_cut_copper_stairs", "minecraft:cut_copper_stairs", "minecraft:air", false);
   }

   private static void summons() {
      System.out.println("summon tracking");
      SummonCommand plain = SummonCommand.parse("summon minecraft:armor_stand 10.5 64 -3", 0, 0, 0);
      Harness.check("type and place are read", plain != null && plain.matches("minecraft:armor_stand", 10.5, 64, -3), plain);
      Harness.check("another type does not match", !plain.matches("minecraft:zombie", 10.5, 64, -3), null);
      Harness.check("the same type far away does not match", !plain.matches("minecraft:armor_stand", 40, 64, -3), null);
      SummonCommand relative = SummonCommand.parse("/summon block_display ~ ~2 ~-1", 100, 70, 200);
      Harness.check("~ is relative to the player", relative.matches("minecraft:block_display", 100, 72, 199), relative);
      SummonCommand bare = SummonCommand.parse("summon pig", 5, 6, 7);
      Harness.check("without coordinates it appears at the player", bare.matches("minecraft:pig", 5, 6, 7) && !bare.matches("minecraft:pig", 90, 6, 7), bare);
      SummonCommand chain = SummonCommand.parse("execute at @p run summon text_display ~ ~1 ~", 0, 0, 0);
      Harness.check("behind execute the place is unknown", chain != null && chain.pos() == null, chain);
      Harness.check("other commands are not summons", SummonCommand.parse("say summon pig", 0, 0, 0) == null, null);
   }

   private static void rawBoxes() {
      System.out.println("raw setblock and fill boxes");
      Harness.check("setblock is one cell", java.util.Arrays.equals(RawCommands.blockBox("setblock 1 2 3 stone"), new int[]{1, 2, 3, 1, 2, 3}), null);
      Harness.check("fill is its box", java.util.Arrays.equals(RawCommands.blockBox("/minecraft:fill 1 2 3 4 5 6 air"), new int[]{1, 2, 3, 4, 5, 6}), null);
      Harness.check("behind execute run", RawCommands.blockBox("execute as @p run setblock -1 2 3 air") != null, null);
      Harness.check("relative coordinates give no box", RawCommands.blockBox("setblock ~ ~ ~ air") == null, null);
      Harness.check("other commands give no box", RawCommands.blockBox("time set day") == null, null);
   }

   private static CompoundTag tag(String snbt) throws Exception {
      return TagParser.parseCompoundFully(snbt);
   }

   private static void blockData() throws Exception {
      System.out.println("block data");
      Harness.check("a chest with items has contents", BlockData.hasContents(tag("{Items:[{Slot:0b,id:\"minecraft:stone\",count:3}]}")), null);
      Harness.check("an empty chest has none", !BlockData.hasContents(tag("{Items:[]}")), null);
      Harness.check("an unopened loot chest counts", BlockData.hasContents(tag("{LootTable:\"minecraft:chests/simple_dungeon\"}")), null);
      Harness.check("a lectern with a book counts", BlockData.hasContents(tag("{Book:{id:\"minecraft:written_book\",count:1}}")), null);

      BlockPos at = new BlockPos(-7139551, 138, 28663351);
      BlockData.Commands small = BlockData.commands(at, tag("{is_waxed:1b}"));
      Harness.check("small data is one merge", small.commands().size() == 1 && small.commands().get(0).startsWith("data merge block -7139551 138 28663351 "), small);

      StringBuilder items = new StringBuilder("{Items:[");
      for (int i = 0; i < 27; i++) {
         items.append(i == 0 ? "" : ",").append("{Slot:" + i + "b,id:\"minecraft:oak_planks\",count:64}");
      }
      BlockData.Commands chest = BlockData.commands(at, tag(items + "]}"));
      Harness.check("a full chest is split per item", chest.commands().size() == 28 && chest.skipped().isEmpty(), chest);
      Harness.check("every command fits in chat", chest.commands().stream().allMatch(c -> c.length() <= 256), chest);
      Harness.check("the list is emptied first", chest.commands().get(0).endsWith("Items set value []"), chest.commands().get(0));

      String line = "\"" + "x".repeat(300) + "\"";
      BlockData.Commands sign = BlockData.commands(at, tag("{front_text:{messages:[\"Bir\"," + line + ",\"Uc\",\"Dort\"]}}"));
      Harness.check("a line that is too long is reported", sign.skipped().size() == 1 && sign.skipped().get(0).contains("messages[1]"), sign);
      Harness.check("and leaves an empty line in its place", sign.commands().stream().filter(c -> c.contains("append value")).count() == 4, sign);
      BlockData.Commands section = BlockData.commands(at, tag("{front_text:{messages:[\"\u00a7cRed\"]}}"));
      Harness.check("a section sign is never sent", section.commands().stream().noneMatch(c -> c.indexOf(0xA7) >= 0) && !section.skipped().isEmpty(), section);
      Harness.check("position keys are dropped", !BlockData.withoutPosition(tag("{id:\"minecraft:chest\",x:1,y:2,z:3}")).contains("x"), null);
   }

   private static FakeWorld corridor(String facing) {
      FakeWorld world = new FakeWorld();
      for (int x = -3; x <= 9; x++) {
         for (int y = -1; y <= 2; y++) {
            for (int z = -1; z <= 1; z++) {
               boolean inside = z == 0 && (y == 0 || y == 1);
               if (!inside) {
                  world.place(new BlockPos(x, y, z), FakeWorld.target("minecraft:stone"), true);
               }
            }
         }
      }
      if (facing != null) {
         world.place(new BlockPos(3, 0, 0), FakeWorld.target("minecraft:oak_door[facing=" + facing + ",half=lower]"), true);
         world.place(new BlockPos(3, 1, 0), FakeWorld.target("minecraft:oak_door[facing=" + facing + ",half=upper]"), true);
      }
      return world;
   }

   private static Walker.Result walk(WalkWorld captured) {
      Walker.Settings settings = new Walker.Settings();
      return new Walker(captured, new Walker.Bounds(-3, -1, -1, 9, 2, 1), settings).find(new int[]{-2, 0, 0}, new int[]{8, 0, 0});
   }

   private static WalkWorld capture(FakeWorld world) {
      return WalkWorld.capture(world, Map.of(), new Walker.Bounds(-4, -6, -2, 10, 5, 2));
   }

   private static List<SupportCheck.Issue> doorIssues(FakeWorld world) {
      return SupportCheck.check(world, Map.of(), Set.of(new BlockPos(3, 0, 0)), 10).stream()
         .filter(i -> i.message().contains("sideways")).toList();
   }

   private static void doors() {
      System.out.println("doors on the way");
      for (String facing : new String[]{"east", "west"}) {
         Harness.check("a door facing " + facing + " in an east-west corridor is passable", walk(capture(corridor(facing))).reached(), null);
         Harness.check("and is not called sideways (" + facing + ")", doorIssues(corridor(facing)).isEmpty(), null);
      }
      for (String facing : new String[]{"north", "south"}) {
         Walker.Result result = walk(capture(corridor(facing)));
         Harness.check("a door facing " + facing + " in that corridor blocks once opened", !result.reached(), result);
         Harness.check("the blocker names the door (" + facing + ")", result.blockers().stream().anyMatch(b -> b.block().contains("oak_door (opened")), result.blockers());
         Harness.check("check calls it sideways (" + facing + ")", doorIssues(corridor(facing)).size() == 1, null);
      }
   }

   private static void entities() {
      System.out.println("entities on the way");
      Harness.check("the empty corridor is walkable", walk(capture(corridor(null))).reached(), null);
      WalkWorld boat = capture(corridor(null));
      boat.addSolid(new AABB(3.8, 0, -0.2, 5.2, 0.9, 1.2), "minecraft:oak_boat (entity)");
      Walker.Result result = walk(boat);
      Harness.check("a boat across the corridor blocks", !result.reached(), result);
      Harness.check("the blocker names the boat", result.blockers().stream().anyMatch(b -> b.block().contains("boat")), result.blockers());
   }
}
