import com.mcpbuilder.live.Box;
import com.mcpbuilder.live.BuildSession;
import com.mcpbuilder.live.BuildSession.Finished;
import com.mcpbuilder.live.BuildSession.Kind;
import com.mcpbuilder.live.BuildSession.Outcome;
import com.mcpbuilder.live.BuildSession.Summary;
import com.mcpbuilder.live.CinematicBlocks;
import com.mcpbuilder.live.CinematicOrder;
import com.mcpbuilder.live.LeftoverBars;
import com.mcpbuilder.live.PauseGate;
import com.mcpbuilder.live.ReplyMatcher;
import com.mcpbuilder.live.ReplyMatcher.Reply;
import com.mcpbuilder.live.SecondPress;
import com.mcpbuilder.live.ShowCommands;
import com.mcpbuilder.live.ShowCommands.Tone;
import com.mcpbuilder.live.ShowQueue;
import com.mcpbuilder.world.AutoConnector;
import com.mcpbuilder.world.CommandGuard;
import com.mcpbuilder.world.CommandPlanner;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.TreeMap;
import java.util.regex.Pattern;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;

/** Broadcast, session grouping, pause, and the cinematic order. */
final class LiveChecks {
   static void run() throws Exception {
      texts();
      budget();
      sessions();
      replies();
      pause();
      leftovers();
      arrange();
      cinematicBuilds();
      cinematicRandom();
      language();
   }

   // ---- commands ----

   private static void texts() {
      System.out.println("broadcast commands");
      ShowCommands commands = new ShowCommands(name -> "minecraft:" + name);
      String emoji = "\uD83C\uDFF0";
      List<String> nasty = List.of("Merhaba", "", "x".repeat(3000), "\"\\".repeat(900), emoji.repeat(700), "a\nb\tc\u0000\u007f\u00a7cd",
         "Çatı örülüyor " + "şğıöü ".repeat(300), "\uD83C", "lone \uDFF0 half", "\u2028\u0085line");
      List<String> all = new ArrayList<>();
      for (String text : nasty) {
         for (Tone tone : Tone.values()) {
            List<String> chat = commands.chat(text, text, tone);
            Harness.check("chat takes at most " + ShowCommands.MAX_LINES + " lines", chat.size() <= ShowCommands.MAX_LINES, chat.size());
            all.addAll(chat);
            all.add(commands.actionBar(text, 57, "gold"));
            all.add(commands.actionBar(text, -1, "gold"));
            all.addAll(commands.bossBarStart(ShowCommands.bossBarId(text), text, 250, tone));
            all.add(commands.bossBarName(ShowCommands.bossBarId(text), text));
            all.add(commands.sound(tone.sound, 5F, tone.pitch));
         }
      }

      all.add(commands.clearActionBar());
      all.addAll(commands.particles(new Box(-30000000, -64, -30000000, 30000000, 319, 30000000)));
      String broken = null;
      for (String command : all) {
         boolean plain = command.chars().noneMatch(c -> c < ' ' || c == 0x7F || c == 0xA7);
         if (command.length() > CommandGuard.MAX_LENGTH || !plain || !StandardCharsets.UTF_8.newEncoder().canEncode(command)) {
            broken = command;
         }

         if (CommandGuard.refusal(command) != null) {
            broken = command + " / " + CommandGuard.refusal(command);
         }
      }

      Harness.check(all.size() + " commands from difficult texts pass the guard (256 characters, no control characters)", broken == null, broken);
      boolean parses = true;
      for (String command : all) {
         int at = command.indexOf("{text:");
         if (at >= 0) {
            String json = command.substring(command.startsWith("minecraft:bossbar") ? at : command.indexOf('['));
            try {
               JsonParser.parseString(json);
            } catch (RuntimeException e) {
               parses = false;
               broken = command;
            }
         }
      }

      Harness.check("every text component is well formed", parses, broken);
      String said = String.join(" ", commands.chat("MCP Builder", "Kule bitti, " + "uzun metin ".repeat(20), Tone.INFO));
      Harness.check("a text that fits on a few lines is not shortened", !said.contains("…"), said);
      Harness.check("two players do not share a boss bar", !ShowCommands.bossBarId("Ali").equals(ShowCommands.bossBarId("Veli")), null);
      Harness.check("one block gives one particle command", commands.particles(new Box(0, 0, 0, 0, 0, 0)).size() == 1, null);
   }

   // ---- shared budget ----

   private static void budget() {
      System.out.println("shared command budget");
      for (int perTick : new int[]{1, 2, 6}) {
         ShowQueue queue = new ShowQueue();
         int build = 1000;
         int most = 0;
         int ticks = 0;
         int decor = 0;
         while (build > 0) {
            // Far more decoration than could ever be sent.
            for (int i = 0; i < 20; i++) {
               queue.offer("chat" + ticks + "." + i, "tellraw", ticks + 100);
               queue.offer("bar", "title " + ticks, ticks + 100);
            }

            int shown = queue.poll(ticks, true) == null ? 0 : 1;
            int sent = Math.min(build, ShowQueue.buildAllowance(perTick, shown));
            build -= sent;
            decor += shown;
            most = Math.max(most, sent + shown);
            ticks++;
            if (queue.size() > ShowQueue.CAPACITY) {
               most = 999;
            }
         }

         Harness.check("with commandsPerTick=" + perTick + " a tick never carries more, decoration included", most <= perTick, most);
         Harness.check("a flood of decoration slows that build by less than 12 %", ticks <= 1000.0 / perTick * 1.12 + 1 && decor > 0,
            ticks + " ticks, " + decor + " decorative");
      }

      ShowQueue queue = new ShowQueue();
      queue.offer("bar", "old", 100);
      queue.offer("bar", "new", 100);
      Harness.check("newer progress replaces what waits", queue.size() == 1 && queue.poll(0, true).command().equals("new"), queue);
      queue.offer("bar", "late", 5);
      Harness.check("progress that waited too long is dropped", queue.poll(50, true) == null && queue.size() == 0, queue);
      for (int i = 0; i < 100; i++) {
         queue.offer("s" + i, "x", 1000);
      }

      queue.offerEssential("bossbar.remove", "remove");
      Harness.check("the queue is bounded, but cleaning up still gets in and goes first",
         queue.size() == ShowQueue.CAPACITY + 1 && queue.poll(100, true).command().equals("remove"), queue.size());
   }

   // ---- sessions ----

   private static final BuildSession.World<String, String> NOTHING_LANDED = (pos, planned) -> false;

   private static Finished<String, String> job(long blocks, Map<String, String> wrong) {
      return new Finished<>(Kind.BUILD, false, blocks, wrong, true, 0, 0, (int)blocks, new Box(0, 0, 0, 3, 3, 3));
   }

   private static void sessions() {
      System.out.println("build sessions");
      BuildSession<String, String> session = new BuildSession<>();
      int told = 0;
      Summary last = null;
      long now = 1000;
      for (int i = 0; i < 25; i++) {
         session.finished(job(100, Map.of()), List.of("cell" + i), now);
         for (int t = 0; t < 100; t++) { // 5 s until the agent's next call
            now += 50;
            Summary s = session.tick(now, false, 30_000, NOTHING_LANDED);
            told += s == null ? 0 : 1;
         }
      }

      Harness.check("25 jobs in a row announce nothing in between", told == 0 && session.jobs() == 25, told);
      for (int t = 0; t < 2000; t++) {
         now += 50;
         Summary s = session.tick(now, false, 30_000, NOTHING_LANDED);
         if (s != null) {
            told++;
            last = s;
         }
      }

      Harness.check("they are announced once, together", told == 1 && last.blocks() == 2500 && last.jobs() == 25, last);
      Harness.check("the duration leaves the idle wait out", last.millis() == 24 * 5000, last.millis());
      Harness.check("a finished build is complete and celebrated", last.outcome() == Outcome.COMPLETE && last.celebrate(), last);

      session.finished(job(50, Map.of("a", "stone", "b", "stone")), List.of("a", "b"), 0);
      Summary incomplete = session.tick(40_000, false, 30_000, NOTHING_LANDED);
      Harness.check("missing blocks: never complete, never celebrated, and counted",
         incomplete.outcome() == Outcome.INCOMPLETE && !incomplete.celebrate() && incomplete.wrong() == 2 && incomplete.blocks() == 48, incomplete);

      session.finished(job(50, Map.of("a", "stone", "b", "stone")), List.of("a", "b"), 0);
      session.finished(job(2, Map.of()), List.of("a", "b"), 1000);
      Summary repaired = session.tick(40_000, false, 30_000, NOTHING_LANDED);
      Harness.check("blocks a later job repaired no longer count as missing", repaired.outcome() == Outcome.COMPLETE, repaired);

      session.finished(job(50, Map.of("a", "stone")), List.of("a"), 0);
      Summary late = session.tick(40_000, false, 30_000, (pos, planned) -> true);
      Harness.check("blocks that arrived late are looked at again", late.outcome() == Outcome.COMPLETE && late.blocks() == 50, late);

      session.finished(new Finished<>(Kind.BUILD, false, 50, Map.of(), false, 0, 7, 50, null), List.of(), 0);
      Harness.check("refused commands without a comparison are not a success",
         session.tick(40_000, false, 30_000, NOTHING_LANDED).outcome() == Outcome.INCOMPLETE, null);
      session.finished(new Finished<>(Kind.BUILD, false, 50, Map.of(), true, 9, 0, 50, null), List.of(), 0);
      Harness.check("unloaded chunks are said to be unchecked",
         session.tick(40_000, false, 30_000, NOTHING_LANDED).outcome() == Outcome.UNCHECKED, null);
      session.finished(new Finished<>(Kind.BUILD, true, 50, Map.of(), false, 0, 0, 20, null), List.of(), 0);
      Summary cancelled = session.tick(40_000, false, 30_000, NOTHING_LANDED);
      Harness.check("a cancelled build is not complete", cancelled.outcome() == Outcome.CANCELLED && !cancelled.celebrate(), cancelled);

      session.finished(job(100, Map.of()), List.of(), 0);
      session.agentProgress(100, "done", 100);
      Harness.check("100 % does not end the session while jobs run", session.tick(200, true, 30_000, NOTHING_LANDED) == null, null);
      Harness.check("100 % ends it at once when the queue is empty", session.tick(300, false, 30_000, NOTHING_LANDED) != null && !session.active(), null);

      session.working(0);
      Harness.check("a long pause does not end the session", session.tick(9_000_000, true, 30_000, NOTHING_LANDED) == null
         && session.tick(9_000_050, false, 30_000, NOTHING_LANDED) == null, null);
      session.abandon();
      Harness.check("nothing is announced after leaving the world", session.tick(99_000_000, false, 30_000, NOTHING_LANDED) == null, null);

      session.finished(job(1, Map.of()), List.of(), 0);
      Harness.check("one changed block is not worth telling", !session.tick(40_000, false, 30_000, NOTHING_LANDED).worthTelling(), null);
      session.finished(job(300, Map.of()), List.of(), 0);
      Harness.check("a new job does not begin at 0 %", session.percent(0, 100) == 75, session.percent(0, 100));
      Harness.check("nobody knows the progress between two jobs", session.percent(0, 0) == -1, null);
   }

   // ---- replies ----

   private static void replies() {
      System.out.println("server replies");
      ShowCommands commands = new ShowCommands(name -> name);
      ReplyMatcher matcher = new ReplyMatcher();
      List<String> none = List.of();
      Harness.check("with nothing sent every reply belongs to the player",
         matcher.match("commands.title.show.actionbar.multiple", List.of("3"), 0) == Reply.FOREIGN, null);
      matcher.sent(commands.actionBar("x", 10, "gold"), 0);
      Harness.check("the player's own /title title stays visible", matcher.match("commands.title.show.title.single", List.of("Ali"), 1) == Reply.FOREIGN, null);
      Harness.check("our action bar's reply is recognised", matcher.match("commands.title.show.actionbar.multiple", List.of("3"), 1) == Reply.SUCCESS, null);
      Harness.check("one command uses up one reply", matcher.match("commands.title.show.actionbar.multiple", List.of("3"), 1) == Reply.FOREIGN, null);

      matcher.sent(commands.sound("minecraft:block.note_block.pling", 1F, 1F), 10);
      Harness.check("another sound is the player's", matcher.match("commands.playsound.success.multiple", List.of("minecraft:entity.pig.ambient", "3"), 11) == Reply.FOREIGN, null);
      Harness.check("build replies are never taken",
         matcher.match("commands.setblock.success", List.of("1", "2", "3"), 11) == Reply.FOREIGN
            && matcher.match("commands.setblock.failed", none, 11) == Reply.FOREIGN
            && matcher.match("commands.fill.success", List.of("8"), 11) == Reply.FOREIGN
            && matcher.match("commands.fill.failed", none, 11) == Reply.FOREIGN, null);
      Harness.check("our sound is ours", matcher.match("commands.playsound.success.multiple", List.of("minecraft:block.note_block.pling", "3"), 11) == Reply.SUCCESS, null);

      for (String command : commands.bossBarStart("mcpbuilder:ali", "Kule \"A\"", 10, Tone.INFO)) {
         matcher.sent(command, 20);
      }

      Harness.check("somebody else's boss bar stays visible", matcher.match("commands.bossbar.create.success", List.of("[Yarış]"), 21) == Reply.FOREIGN, null);
      Harness.check("a bar left from an earlier session is noticed", matcher.match("commands.bossbar.create.failed", List.of("mcpbuilder:ali"), 21) == Reply.LEFTOVER_BAR, null);
      Harness.check("its other replies are matched", matcher.match("commands.bossbar.set.name.success", List.of("[Kule \"A\"]"), 21) == Reply.SUCCESS
         && matcher.match("commands.bossbar.set.value.unchanged", none, 21) == Reply.SUCCESS, null);
      matcher.clear();
      matcher.sent(commands.actionBar("x", 10, "gold"), 100);
      Harness.check("an expectation does not last for ever",
         matcher.match("commands.title.show.actionbar.multiple", List.of("3"), 101 + ReplyMatcher.LIFETIME_TICKS) == Reply.FOREIGN, null);
      matcher.sent(commands.chat("a", "b", Tone.INFO).get(0), 1000);
      Harness.check("a server that forbids @a is noticed", matcher.match("argument.entity.selector.not_allowed", none, 1001) == Reply.DENIED, null);
   }

   // ---- pause, confirmation, leftovers ----

   private static void pause() {
      System.out.println("pause and confirmation");
      PauseGate gate = new PauseGate();
      Harness.check("pausing with nothing to do does nothing", gate.toggle(false, 0) == PauseGate.Change.NOTHING_RUNNING && !gate.holds(true), null);
      Harness.check("pausing a build holds it", gate.toggle(true, 1000) == PauseGate.Change.PAUSED && gate.holds(true) && gate.millis(3000) == 2000, null);
      Harness.check("the same key continues it", gate.toggle(true, 0) == PauseGate.Change.RESUMED && !gate.holds(true), null);
      gate.pause(true, 0);
      Harness.check("a pause ends with the work it held (cancel, leaving the world)", !gate.holds(false) && !gate.holds(true), null);

      SecondPress press = new SecondPress();
      Harness.check("the first press only asks", !press.press("house", 0), null);
      Harness.check("the second within 5 s confirms", press.press("house", 4000), null);
      Harness.check("and is used up", !press.press("house", 4100), null);
      Harness.check("too late counts as a first press", !press.press("house", 4100 + SecondPress.WINDOW_MILLIS + 1), null);
      Harness.check("so does a different build", !press.press("tower", 4200 + SecondPress.WINDOW_MILLIS), null);
   }

   private static void leftovers() throws Exception {
      Path file = Files.createTempDirectory("mcpbuilder-bars").resolve("config").resolve("bar.txt");
      new LeftoverBars(file).shown("play.example.org");
      LeftoverBars next = new LeftoverBars(file);
      Harness.check("a boss bar that stayed behind is remembered after a restart", next.standsOn("play.example.org") && !next.standsOn("other"), null);
      next.removed("play.example.org");
      Harness.check("and forgotten once removed", !new LeftoverBars(file).standsOn("play.example.org") && !Files.exists(file), null);
   }

   // ---- cinematic ----

   private static void arrange() {
      System.out.println("cinematic order");
      var result = CinematicOrder.arrange(List.of("setblock 0 5 0 stone", "fill 1 0 0 3 3 0 stone", "setblock 0 1 0 stone"), box -> true);
      List<Integer> heights = result.commands().stream().map(c -> Integer.parseInt(c.split(" ")[2])).toList();
      Harness.check("plain blocks rise from the bottom, tall fills in layers", heights.equals(List.of(0, 1, 1, 2, 3, 5)), result.commands());
      Harness.check("it waits where a new layer starts", result.layerStarts().equals(List.of(1, 3, 4, 5)), result.layerStarts());
      List<String> modes = List.of("fill 0 0 0 5 5 5 stone hollow", "fill 9 0 0 12 5 5 stone outline", "fill 0 9 0 5 12 5 stone keep",
         "fill 0 0 0 5 5 5 stone replace dirt", "setblock 0 0 0 stone keep", "say hello");
      Harness.check("hollow, outline, keep, replace and unknown commands stay whole and in place",
         CinematicOrder.arrange(modes, box -> true).commands().equals(modes), null);
      List<String> overlap = List.of("setblock 0 5 0 stone", "fill 0 0 0 0 9 0 dirt", "setblock 0 2 0 stone");
      Harness.check("commands that touch the same cell keep their order", CinematicOrder.arrange(overlap, box -> true).commands().equals(overlap), null);
      List<String> huge = List.of("fill 0 0 0 200 100 200 stone", "setblock 0 -5 0 stone");
      Harness.check("a volume too large to check is left alone", CinematicOrder.arrange(huge, box -> true).commands().equals(huge), null);
      List<String> tall = new ArrayList<>();
      for (int y = 0; y < 380; y++) {
         tall.add("setblock 0 " + y + " 0 stone");
      }

      var tower = CinematicOrder.arrange(tall, box -> true);
      Harness.check("the waiting of a tall build stays bounded",
         tower.ticksPerLayer(20) * tower.layerStarts().size() <= CinematicOrder.MAX_WAIT_TICKS, tower.ticksPerLayer(20));

      // Random commands: the same world in the end, and before every command that was not free to move.
      Random random = new Random(7);
      String failure = null;
      for (int round = 0; round < 400 && failure == null; round++) {
         List<String> commands = new ArrayList<>();
         for (int i = 0; i < 25; i++) {
            int x = random.nextInt(7);
            int y = random.nextInt(7);
            int z = random.nextInt(7);
            String state = List.of("stone", "dirt", "stone", "air", "torch").get(random.nextInt(5));
            String mode = List.of("", "", "", "", " hollow", " outline", " keep", " strict").get(random.nextInt(8));
            commands.add(random.nextInt(3) == 0 || state.equals("torch") ? "setblock " + x + " " + y + " " + z + " " + state + (mode.equals(" strict") ? mode : "")
               : "fill " + x + " " + y + " " + z + " " + (x + random.nextInt(3)) + " " + (y + random.nextInt(4)) + " " + (z + random.nextInt(2)) + " " + state + mode);
         }

         // The real predicate knows the planned state per cell; here it is read from the command itself.
         List<List<String>> orders = List.of(commands, arrangeByState(commands));
         List<Object> traces = new ArrayList<>();
         for (List<String> order : orders) {
            Map<String, String> world = new TreeMap<>();
            List<Object> trace = new ArrayList<>();
            for (String command : order) {
               if (!free(command)) {
                  trace.add(command + " on " + world);
               }

               cells(world, command);
            }

            trace.add(world);
            traces.add(trace);
         }

         if (!traces.get(0).equals(traces.get(1))) {
            failure = String.join("; ", commands);
         }
      }

      Harness.check("400 random command lists: same final cells, and the same world before every fixed command", failure == null, failure);
   }

   private static boolean free(String command) {
      String[] t = command.split(" ");
      boolean fill = t[0].equals("fill");
      int at = fill ? 7 : 4;
      return t.length == at + 2 ? t[at + 1].equals("strict") : t[at].equals("stone") || t[at].equals("dirt");
   }

   private static List<String> arrangeByState(List<String> commands) {
      // arrange() asks once per command without strict and without a mode, in order.
      List<Boolean> answers = new ArrayList<>();
      for (String command : commands) {
         String[] t = command.split(" ");
         if (t.length == (t[0].equals("fill") ? 8 : 5)) {
            answers.add(free(command));
         }
      }

      var it = answers.iterator();
      return CinematicOrder.arrange(commands, box -> it.next()).commands();
   }

   /** setblock and fill as plain changes of cells. */
   private static void cells(Map<String, String> world, String command) {
      String[] t = command.split(" ");
      boolean fill = t[0].equals("fill");
      int[] n = new int[6];
      for (int i = 0; i < 6; i++) {
         n[i] = Integer.parseInt(t[1 + i % (fill ? 6 : 3)]);
      }

      String state = t[fill ? 7 : 4];
      String mode = t.length > (fill ? 8 : 5) ? t[fill ? 8 : 5] : "";
      for (int x = n[0]; x <= n[3]; x++) {
         for (int y = n[1]; y <= n[4]; y++) {
            for (int z = n[2]; z <= n[5]; z++) {
               boolean shell = x == n[0] || x == n[3] || y == n[1] || y == n[4] || z == n[2] || z == n[5];
               String key = x + "," + y + "," + z;
               String put = !shell && mode.equals("hollow") ? "air" : state;
               if (!shell && mode.equals("outline") || mode.equals("keep") && world.containsKey(key)) {
                  continue;
               }

               if (put.equals("air")) {
                  world.remove(key);
               } else {
                  world.put(key, put);
               }
            }
         }
      }
   }

   /** A world that also notices what would drop off for want of support. */
   private static List<String> unsupported(FakeWorld world, List<String> commands) {
      List<String> dropped = new ArrayList<>();
      for (String command : commands) {
         world.run(List.of(command));
         if (command.endsWith(" strict")) {
            continue;
         }

         var reader = AutoConnector.reader(world, Map.of());
         world.blocks.forEach((pos, state) -> {
            if (!state.canSurvive(reader, pos)) {
               dropped.add(state + " at " + pos.toShortString());
            }
         });
      }

      return dropped;
   }

   private static CinematicOrder.Result rise(CommandPlanner.Plan plan) {
      return CinematicOrder.arrange(plan.commands(), box ->
         CinematicBlocks.inert(plan.toPlace().get(new BlockPos(box.minX(), box.minY(), box.minZ())).state()));
   }

   private static void same(String name, Map<BlockPos, CommandPlanner.Target> wanted, boolean strict) {
      FakeWorld ordinary = new FakeWorld();
      FakeWorld slow = new FakeWorld();
      for (int x = -2; x < 12; x++) {
         for (int z = -2; z < 12; z++) {
            ordinary.blocks.put(new BlockPos(x, -1, z), FakeWorld.target("minecraft:smooth_stone").state());
         }
      }

      slow.blocks.putAll(ordinary.blocks);
      CommandPlanner.Plan plan = CommandPlanner.plan(ordinary, wanted, FakeWorld.options(strict));
      CinematicOrder.Result rise = rise(plan);
      List<String> dropsOrdinary = unsupported(ordinary, plan.commands());
      List<String> dropsSlow = unsupported(slow, rise.commands());
      Harness.check(name + ": same blocks" + (strict ? " (strict)" : ""), ordinary.blocks.equals(slow.blocks), difference(ordinary, slow));
      Harness.check(name + ": nothing loses its support that did not before" + (strict ? " (strict)" : ""),
         dropsOrdinary.containsAll(dropsSlow), dropsSlow);
   }

   private static Object difference(FakeWorld a, FakeWorld b) {
      Map<BlockPos, BlockState> out = new HashMap<>();
      b.blocks.forEach((pos, state) -> {
         if (a.blocks.get(pos) != state) {
            out.put(pos, state);
         }
      });
      return out;
   }

   private static BlockPos at(int x, int y, int z) {
      return new BlockPos(x, y, z);
   }

   private static void cinematicBuilds() {
      System.out.println("cinematic builds end in the same blocks");
      for (boolean strict : new boolean[]{false, true}) {
         Map<BlockPos, CommandPlanner.Target> house = new java.util.LinkedHashMap<>();
         for (int y = 0; y < 5; y++) {
            for (int x = 0; x < 8; x++) {
               for (int z = 0; z < 8; z++) {
                  boolean wall = x == 0 || x == 7 || z == 0 || z == 7;
                  if ((wall || y == 4) && !(z == 0 && x == 3 && y < 2)) {
                     house.put(at(x, y, z), FakeWorld.target(y == 4 ? "minecraft:oak_planks" : "minecraft:stone_bricks"));
                  }
               }
            }
         }

         house.putAll(FakeWorld.wanted(
            at(3, 0, 0), "minecraft:oak_door[half=lower,facing=north]", at(3, 1, 0), "minecraft:oak_door[half=upper,facing=north]",
            at(3, 3, 3), "minecraft:lantern[hanging=true]", at(5, 3, 3), "minecraft:iron_chain[axis=y]", at(5, 2, 3), "minecraft:lantern[hanging=true]",
            at(1, 2, 3), "minecraft:wall_torch[facing=east]", at(6, 0, 6), "minecraft:torch", at(1, 0, 1), "minecraft:chest[facing=south]",
            at(2, 0, 1), "minecraft:chest[facing=south]", at(1, 0, 4), "minecraft:oak_fence", at(1, 0, 5), "minecraft:oak_fence",
            at(1, 1, 4), "minecraft:white_carpet", at(4, 5, 4), "minecraft:oak_stairs[facing=east]", at(5, 5, 4), "minecraft:oak_slab[type=bottom]",
            at(2, 1, 6), "minecraft:ladder[facing=north]", at(6, 3, 1), "minecraft:glass_pane", at(4, 3, 5), "minecraft:bell[attachment=ceiling]"));
         same("house with door, chests, hanging lanterns, torches, ladder, fences", house, strict);
      }

      FakeWorld world = new FakeWorld();
      var lava = FakeWorld.wanted(at(0, 0, 0), "minecraft:stone", at(0, 3, 0), "minecraft:lava");
      Harness.check("a job with lava is sent the ordinary way", CinematicBlocks.refusal(world, lava) != null, null);
      Harness.check("so is one with sand", CinematicBlocks.refusal(world, FakeWorld.wanted(at(0, 0, 0), "minecraft:sand")) != null, null);
      Harness.check("and one with a redstone torch", CinematicBlocks.refusal(world, FakeWorld.wanted(at(0, 0, 0), "minecraft:redstone_torch")) != null, null);
      world.blocks.put(at(1, 0, 0), FakeWorld.target("minecraft:water").state());
      Harness.check("and one beside water", CinematicBlocks.refusal(world, FakeWorld.wanted(at(0, 0, 0), "minecraft:stone")) != null, null);
      Harness.check("a plain house rises", CinematicBlocks.refusal(world, FakeWorld.wanted(at(9, 0, 0), "minecraft:stone")) == null, null);
      for (String moves : List.of("minecraft:lantern", "minecraft:chest", "minecraft:oak_door", "minecraft:oak_fence", "minecraft:oak_stairs", "minecraft:grass_block",
         "minecraft:oak_leaves", "minecraft:oak_slab[waterlogged=true]", "minecraft:redstone_block", "minecraft:sand")) {
         Harness.check(moves + " is never moved", !CinematicBlocks.inert(FakeWorld.target(moves).state()), null);
      }
   }

   private static void cinematicRandom() {
      Random random = new Random(26);
      List<String> states = List.of("minecraft:stone", "minecraft:stone", "minecraft:oak_planks", "minecraft:oak_log[axis=x]", "minecraft:glass", "minecraft:oak_fence",
         "minecraft:glass_pane", "minecraft:cobblestone_wall", "minecraft:oak_stairs[facing=east]", "minecraft:oak_slab[type=top]", "minecraft:lantern[hanging=true]",
         "minecraft:torch", "minecraft:chest", "minecraft:air");
      int differing = 0;
      int dropped = 0;
      Object example = null;
      int moved = 0;
      for (int round = 0; round < 120; round++) {
         Map<BlockPos, CommandPlanner.Target> wanted = new java.util.LinkedHashMap<>();
         for (int i = 0; i < 90; i++) {
            wanted.put(at(random.nextInt(6), random.nextInt(6), random.nextInt(6)), FakeWorld.target(states.get(random.nextInt(states.size()))));
         }

         FakeWorld ordinary = new FakeWorld();
         for (int i = 0; i < 40; i++) {
            ordinary.blocks.put(at(random.nextInt(6), random.nextInt(6), random.nextInt(6)), FakeWorld.target("minecraft:stone").state());
         }

         FakeWorld slow = new FakeWorld();
         slow.blocks.putAll(ordinary.blocks);
         CommandPlanner.Plan plan = CommandPlanner.plan(ordinary, wanted, FakeWorld.options(round % 2 == 0));
         CinematicOrder.Result rise = rise(plan);
         moved += rise.commands().equals(plan.commands()) ? 0 : 1;
         List<String> before = unsupported(ordinary, plan.commands());
         List<String> after = unsupported(slow, rise.commands());
         if (!ordinary.blocks.equals(slow.blocks)) {
            differing++;
            example = difference(ordinary, slow);
         }

         if (!before.containsAll(after)) {
            dropped++;
            after.removeAll(before);
            example = after;
         }
      }

      Harness.check("120 random builds: same blocks in either order", differing == 0, differing + ", e.g. " + example);
      Harness.check("120 random builds: no block loses its support because of the order", dropped == 0, dropped + ", e.g. " + example);
      Harness.check("the check means something: orders did change", moved > 60, moved);
   }

   // ---- language files ----

   private static void language() throws Exception {
      System.out.println("language files");
      JsonObject en = language("en_us");
      JsonObject tr = language("tr_tr");
      Harness.check("both languages have the same keys", en.keySet().equals(tr.keySet()), null);
      Pattern hole = Pattern.compile("%(\\d+\\$)?s");
      List<String> odd = new ArrayList<>();
      for (String key : en.keySet()) {
         if (tr.has(key) && hole.matcher(en.get(key).getAsString()).results().count() != hole.matcher(tr.get(key).getAsString()).results().count()) {
            odd.add(key);
         }
      }

      Harness.check("translations take the same arguments", odd.isEmpty(), odd);
      Path source = Path.of(System.getProperty("blockdata")).getParent().resolveSibling("mod").resolve("src/main/java/com/mcpbuilder");
      List<String> missing = new ArrayList<>();
      Pattern used = Pattern.compile("\"(mcpbuilder\\.[a-z_]+\\.[a-zA-Z_.]*[a-zA-Z_])\"");
      try (var files = Files.walk(source)) {
         for (Path file : files.filter(f -> f.toString().endsWith(".java")).toList()) {
            used.matcher(Files.readString(file)).results().map(m -> m.group(1)).filter(k -> !en.has(k)).forEach(missing::add);
         }
      }

      Harness.check("every text the code names is translated", missing.isEmpty(), missing);
   }

   private static JsonObject language(String name) throws Exception {
      try (var in = LiveChecks.class.getClassLoader().getResourceAsStream("assets/mcpbuilder/lang/" + name + ".json")) {
         return JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
      }
   }
}
