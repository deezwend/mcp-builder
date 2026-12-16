import com.mcpbuilder.world.BlockData;
import com.google.gson.JsonParser;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.world.CommandGuard;
import com.mcpbuilder.world.Displays;
import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.PlacementCheck;
import com.mcpbuilder.world.RegionMove;
import com.mcpbuilder.world.UndoHistory;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.TagParser;
import net.minecraft.world.level.block.state.BlockState;

/** Checks for the features of 0.10.0: the command guard, placement checks, stored undo, displays and moves. */
final class FeatureChecks {
   static void run() throws Exception {
      guard();
      placement();
      storedUndo();
      displays();
      moves();
      transformsAndBeams();
   }

   private static void moves() {
      System.out.println("moving a box");
      FakeWorld world = new FakeWorld();
      String[] row = {"minecraft:stone", "minecraft:oak_planks", "minecraft:gold_block"};
      for (int i = 0; i < 3; i++) {
         world.place(new BlockPos(i, 0, 0), FakeWorld.target(row[i]), false);
      }

      BlockPos low = BlockPos.ZERO;
      BlockPos high = new BlockPos(2, 0, 0);
      RegionMove.Plan far = RegionMove.plan(world, low, high, new BlockPos(10, 0, 0), true);
      Harness.check("a move fills the new place", far.changed().get(new BlockPos(12, 0, 0)).equals(state("minecraft:gold_block")), far);
      Harness.check("and clears the old one", far.changed().get(new BlockPos(0, 0, 0)).isAir(), far);
      Harness.check("undo knows both", far.previous().size() == 6, far.previous());
      RegionMove.Plan copy = RegionMove.plan(world, low, high, new BlockPos(10, 0, 0), false);
      Harness.check("a copy leaves the old place alone", copy.changed().size() == 3 && !copy.changed().containsKey(low), copy);
      RegionMove.Plan overlap = RegionMove.plan(world, low, high, new BlockPos(1, 0, 0), true);
      Harness.check("an overlapping move keeps every block",
         overlap.changed().get(new BlockPos(1, 0, 0)).equals(state("minecraft:stone"))
            && overlap.changed().get(new BlockPos(2, 0, 0)).equals(state("minecraft:oak_planks"))
            && overlap.changed().get(new BlockPos(3, 0, 0)).equals(state("minecraft:gold_block"))
            && overlap.changed().get(new BlockPos(0, 0, 0)).isAir(), overlap);

      world.place(new BlockPos(0, 5, 0), FakeWorld.target("minecraft:chest"), false);
      world.place(new BlockPos(9, 5, 0), FakeWorld.target("minecraft:chest"), false);
      RegionMove.Plan chest = RegionMove.plan(world, new BlockPos(0, 5, 0), new BlockPos(0, 5, 0), new BlockPos(9, 0, 0), false);
      Harness.check("a chest onto an identical chest still counts as a change", chest.changed().containsKey(new BlockPos(9, 5, 0)), chest);

      List<String> commands = CommandPlanner.exactCommands(far.changed(), true);
      Harness.check("with strict every command of a move is strict", commands.stream().allMatch(c -> c.endsWith(" strict")), commands);
      Harness.check("without it none is", CommandPlanner.exactCommands(far.changed(), false).stream().noneMatch(c -> c.endsWith(" strict")), null);
   }

   private static Displays.Planned display(String json) {
      return Displays.plan(JsonParser.parseString(json).getAsJsonObject(), "skor", UUID.randomUUID(), (line, bold) -> line.length() * 6);
   }

   private static boolean close(double a, double b) {
      return Math.abs(a - b) < 0.002;
   }

   private static void displays() {
      System.out.println("display entities");
      Displays.Planned south = display("{kind:'text', text:'GS 5-2', wall:[10, 70, 20], face:'south', height:1.75}");
      Harness.check("text on a south face stands just in front of it", close(south.x(), 10.5) && close(south.z(), 21.03), south);
      Harness.check("a capital letter of 1.75 blocks makes a line of 2.5", close(south.height(), 2.5), south);
      Harness.check("and the line is centred on the wall block", close(south.y(), 70.5 - 1.25), south);
      Harness.check("the width comes from the font", close(south.width(), 36 * 0.25), south);
      Displays.Planned north = display("{kind:'text', text:'A', wall:[10, 70, 20], face:'north'}");
      Harness.check("on a north face it is in front on the other side", close(north.z(), 19.97), north);
      Harness.check("and turned around", north.commands().get(0).contains("180.0f"), north.commands());
      Displays.Planned east = display("{kind:'text', text:'A', wall:[10, 70, 20], face:'east', offset:[2, 0, 0]}");
      Harness.check("right is the reader's right: north of an east face", close(east.x(), 11.03) && close(east.z(), 18.5), east);
      Displays.Planned fitted = display("{kind:'text', text:'COK UZUN YAZI', wall:[0,0,0], face:'south', height:5, max_width:4}");
      Harness.check("max_width shrinks the text to fit", close(fitted.width(), 4), fitted);

      Displays.Planned two = display("{kind:'text', text:'bir\\niki', at:[0, 80, 0]}");
      Harness.check("a line break is escaped, not sent raw", two.commands().stream().allMatch(c -> CommandGuard.refusal(c) == null), two.commands());
      String long_ = "Bereket Kuruyemis ".repeat(30);
      Displays.Planned essay = display("{kind:'text', text:'" + long_ + "', wall:[-7139551, 138, 28663351], face:'west', color:'gold', bold:true, glow:true}");
      Harness.check("long text is split into commands that fit", essay.commands().size() > 6
         && essay.commands().stream().allMatch(c -> c.length() <= 256), essay.commands());
      StringBuilder joined = new StringBuilder();
      for (String command : essay.commands()) {
         var found = java.util.regex.Pattern.compile("text\\.extra (?:set value \\[|append value )\\{text:\"([^\"]*)\"").matcher(command);
         if (found.find()) {
            joined.append(found.group(1));
         }
      }
      Harness.check("and the pieces add up to the text", joined.toString().equals(long_), joined);

      Displays.Planned block = display("{kind:'block', block:'minecraft:gold_block', at:[5.5, 64, 5.5], size:[0.4, 0.2, 0.6]}");
      Harness.check("a block display is centred on its position", block.commands().stream()
         .anyMatch(c -> c.contains("translation:[-0.2f,0.0f,-0.3f]")), block.commands());
      Harness.check("and names its block", block.commands().stream().anyMatch(c -> c.contains("block_state") && c.contains("gold_block")), block.commands());
      Displays.Planned item = display("{kind:'item', item:'minecraft:apple', at:[5.5, 65, 5.5]}");
      Harness.check("an item display names its item", item.commands().stream().anyMatch(c -> c.contains("minecraft:apple")), item.commands());
      Harness.check("the summon carries the tag", item.commands().get(0).contains("skor"), item.commands());

      for (String bad : new String[]{"{kind:'text', text:'x'}", "{kind:'text', text:'x', wall:[0,0,0]}",
         "{kind:'item', item:'minecraft:yok', at:[0,0,0]}", "{kind:'block', at:[0,0,0]}", "{kind:'resim', at:[0,0,0]}"}) {
         boolean refused = false;
         try {
            display(bad);
         } catch (ToolException e) {
            refused = true;
         }
         Harness.check("refused: " + bad, refused, null);
      }
   }

   private static BlockState state(String s) {
      return FakeWorld.target(s).state();
   }

   private static void placement() {
      System.out.println("checking a build against the world");
      FakeWorld world = new FakeWorld();
      Map<BlockPos, BlockState> plan = new LinkedHashMap<>();
      String[][] cells = {
         {"minecraft:stone", "minecraft:stone"},
         {"minecraft:oak_door[open=true]", "minecraft:oak_door"},
         {"minecraft:dirt", "minecraft:grass_block"},
         {"minecraft:exposed_copper", "minecraft:copper_block"},
         {"minecraft:water", "minecraft:air"},
         {"minecraft:air", "minecraft:sand"},
         {"minecraft:bedrock", "minecraft:gold_block"},
      };
      for (int i = 0; i < cells.length; i++) {
         BlockPos pos = new BlockPos(i, 0, 0);
         world.place(pos, FakeWorld.target(cells[i][0]), false);
         plan.put(pos, state(cells[i][1]));
      }

      PlacementCheck.Result result = PlacementCheck.compare(world, plan);
      Harness.check("every planned block is looked at", result.checked() == 7, result);
      Harness.check("fallen sand and a refused block are the only ones wrong", result.wrong() == 2, result.examples());
      Harness.check("an example says what was planned and what is there",
         result.examples().contains("6 0 0: planned gold_block, found bedrock"), result.examples());
   }

   private static void storedUndo() throws Exception {
      System.out.println("undo history on disk");
      Path folder = Files.createTempDirectory("mcpbuilder-undo");
      Map<BlockPos, BlockState> before = Map.of(new BlockPos(-7139551, 138, 28663351), state("minecraft:oak_stairs[facing=east,half=top]"),
         new BlockPos(1, 2, 3), state("minecraft:air"));
      Map<BlockPos, BlockState> after = Map.of(new BlockPos(1, 2, 3), state("minecraft:stone"));
      UUID mover = UUID.randomUUID();
      UndoHistory first = new UndoHistory(() -> 3, folder);
      int a = first.push("kafe", "srv|minecraft:overworld", before, after, Map.of(new BlockPos(1, 2, 3), "{is_waxed:1b}"),
         Map.of(new BlockPos(4, 5, 6), "{Items:[]}"), List.of(UUID.randomUUID()), Map.of(mover, new double[]{1.5, 2.0, -3.25}));
      int b = first.push("kule", "srv|minecraft:overworld", after, after, Map.of());
      first.flush();

      UndoHistory second = new UndoHistory(() -> 3, folder);
      UndoHistory.Entry kafe = second.find(a);
      Harness.check("both entries are there after a restart, newest first",
         second.peek(9).stream().map(UndoHistory.Entry::id).toList().equals(List.of(b, a)), second.peek(9));
      Harness.check("block states come back with their properties", kafe != null && kafe.previous().equals(before), kafe);
      Harness.check("so do placed blocks and block data", kafe != null && kafe.placed().equals(after)
         && "{is_waxed:1b}".equals(kafe.data().get(new BlockPos(1, 2, 3))) && kafe.placedData().size() == 1, kafe);
      Harness.check("and where a moved entity came from", kafe != null && kafe.moved().get(mover)[2] == -3.25, kafe);
      Harness.check("a newer entry on the same blocks is named", second.newerTouching(kafe).stream().map(UndoHistory.Entry::id).toList().equals(List.of(b)), null);

      int c = second.push("yeni", "srv|minecraft:overworld", after, after, Map.of());
      Harness.check("ids go on where they stopped", c == b + 1, c);
      second.remove(second.find(b));
      second.flush();
      Harness.check("an undone entry is gone from disk", new UndoHistory(() -> 3, folder).find(b) == null, null);
      second.push("d", "w", after, after, Map.of());
      second.push("e", "w", after, after, Map.of());
      second.flush();
      Harness.check("entries over the limit are deleted from disk", new UndoHistory(() -> 3, folder).peek(9).size() == 3, null);
      Files.writeString(folder.resolve("999.json.gz"), "not gzip");
      Harness.check("a damaged file does not break the rest", new UndoHistory(() -> 3, folder).peek(9).size() == 3, null);

      System.out.println("items an operation put there itself");
      var chest = TagParser.parseCompoundFully("{Items:[{Slot:0b,id:\"minecraft:diamond\",count:7}]}");
      Harness.check("the same items are recognised", BlockData.sameItems(chest, chest.toString()), null);
      Harness.check("one more diamond is not", !BlockData.sameItems(chest, "{Items:[{Slot:0b,id:\"minecraft:diamond\",count:6}]}"), null);
      Harness.check("nothing to compare with is not", !BlockData.sameItems(chest, null), null);
   }

   private static void guard() {
      System.out.println("commands that would disconnect the player");
      Harness.check("an ordinary command passes", CommandGuard.refusal("setblock 1 2 3 minecraft:stone") == null, null);
      Harness.check("256 characters pass", CommandGuard.refusal("say " + "a".repeat(252)) == null, null);
      Harness.check("257 characters do not", CommandGuard.refusal("say " + "a".repeat(253)) != null, null);
      Harness.check("a line break does not", CommandGuard.refusal("say a\nb") != null, null);
      Harness.check("a tab does not", CommandGuard.refusal("say a\tb") != null, null);
      Harness.check("a section sign does not", CommandGuard.refusal("say \u00a7cred") != null, null);
      Harness.check("Turkish letters pass", CommandGuard.refusal("say \u015e\u00fckr\u00fc \u00e7ay \u0131") == null, null);
   }

   private static void transformsAndBeams() {
      System.out.println("3D display transforms, angled beams and region mirror/rotate");
      Displays.Planned beam = display(
         "{kind:'block', block:'minecraft:stripped_spruce_log', from:[10, 64, 20], to:[13, 68, 20], thickness:0.25, brightness:[12,15]}");
      Harness.check("beam sits at the midpoint", close(beam.x(), 11.5) && close(beam.y(), 66.0) && close(beam.z(), 20.0), beam);
      Harness.check("beam height equals Euclidean length (3-4-5 -> 5.0)", close(beam.height(), 5.0) && close(beam.width(), 0.25), beam);
      Harness.check("beam has a fallback string block_state command", beam.fallbackBlockCommand() != null
         && beam.fallbackBlockCommand().contains("block_state:\"minecraft:stripped_spruce_log")
         && CommandGuard.refusal(beam.fallbackBlockCommand()) == null, beam.fallbackBlockCommand());
      Harness.check("beam commands all pass CommandGuard", beam.commands().stream().allMatch(c -> CommandGuard.refusal(c) == null), beam.commands());

      Displays.Planned plateItem = display(
         "{kind:'item', item:'minecraft:bread', at:[5.5, 65.02, 5.5], size:0.45, item_display:'fixed', rotation:[90, 30, 0]}");
      Harness.check("posed item sets item_display fixed and non-zero quaternion",
         plateItem.commands().stream().anyMatch(c -> c.contains("item_display:\"fixed\""))
            && plateItem.commands().stream().anyMatch(c -> c.contains("left_rotation") && !c.contains("left_rotation:[0.0f,0.0f,0.0f,1.0f]")),
         plateItem.commands());

      FakeWorld world = new FakeWorld();
      world.place(new BlockPos(0, 0, 0), FakeWorld.target("minecraft:chest[facing=north,type=left]"), false);
      world.place(new BlockPos(1, 0, 0), FakeWorld.target("minecraft:chest[facing=north,type=right]"), false);
      world.place(new BlockPos(0, 1, 0), FakeWorld.target("minecraft:oak_stairs[facing=east,shape=inner_left]"), false);

      RegionMove.Transform mirrorX = RegionMove.Transform.parse("x", "none");
      RegionMove.Plan mxPlan = RegionMove.plan(world, BlockPos.ZERO, new BlockPos(1, 1, 0), List.of(new BlockPos(10, 0, 0)), mirrorX, false);
      Harness.check("mirror X swaps double chest positions and left/right types so the mirrored pair still joins",
         mxPlan.changed().get(new BlockPos(11, 0, 0)).equals(state("minecraft:chest[facing=north,type=right]"))
            && mxPlan.changed().get(new BlockPos(10, 0, 0)).equals(state("minecraft:chest[facing=north,type=left]")),
         mxPlan.changed());
      Harness.check("mirror X flips east stairs to west and swaps inner_left to inner_right",
         mxPlan.changed().get(new BlockPos(11, 1, 0)).equals(state("minecraft:oak_stairs[facing=west,shape=inner_right]")),
         mxPlan.changed().get(new BlockPos(11, 1, 0)));

      RegionMove.Transform rotCw = RegionMove.Transform.parse("none", "cw_90");
      FakeWorld rect = new FakeWorld();
      rect.place(new BlockPos(0, 0, 0), FakeWorld.target("minecraft:oak_stairs[facing=north]"), false);
      rect.place(new BlockPos(2, 0, 1), FakeWorld.target("minecraft:gold_block"), false);
      RegionMove.Plan rotPlan = RegionMove.plan(rect, BlockPos.ZERO, new BlockPos(2, 0, 1), List.of(new BlockPos(20, 0, 20)), rotCw, false);
      Harness.check("cw_90 turns north stairs at (0,0,0) of 3x1x2 box into east stairs at (21,0,20)",
         rotPlan.changed().get(new BlockPos(21, 0, 20)).equals(state("minecraft:oak_stairs[facing=east]")),
         rotPlan.changed());
      Harness.check("cw_90 maps opposite corner (2,0,1) to (20,0,22)",
         rotPlan.changed().get(new BlockPos(20, 0, 22)).equals(state("minecraft:gold_block")),
         rotPlan.changed());

      RegionMove.Transform mirrorZ = RegionMove.Transform.parse("z", "none");
      double[] mappedDisplay = mirrorZ.mapEntity(10.5, 70.5, 21.03, 0f, new BlockPos(10, 70, 20), new BlockPos(10, 70, 20), new BlockPos(10, 70, 20));
      Harness.check("mirror Z flips south wall display (z=21.03, yaw=0) onto north wall (z=19.97, yaw=180)",
         close(mappedDisplay[0], 10.5) && close(mappedDisplay[2], 19.97) && close(Math.abs(mappedDisplay[3]), 180.0),
         java.util.Arrays.toString(mappedDisplay));

      RegionMove.Plan arrayPlan = RegionMove.plan(rect, BlockPos.ZERO, new BlockPos(2, 0, 1),
         List.of(new BlockPos(30, 0, 0), new BlockPos(35, 0, 0), new BlockPos(40, 0, 0)), RegionMove.Transform.IDENTITY, false);
      Harness.check("array repeat places all 3 copies in one plan",
         arrayPlan.changed().containsKey(new BlockPos(32, 0, 1))
            && arrayPlan.changed().containsKey(new BlockPos(37, 0, 1))
            && arrayPlan.changed().containsKey(new BlockPos(42, 0, 1)),
         arrayPlan.changed().size());
   }
}
