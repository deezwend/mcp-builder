package com.mcpbuilder.client;

import com.google.gson.JsonObject;
import com.mcpbuilder.Config;
import com.mcpbuilder.McpBuilder;
import com.mcpbuilder.live.Box;
import com.mcpbuilder.live.BuildSession;
import com.mcpbuilder.live.LeftoverBars;
import com.mcpbuilder.live.ReplyMatcher;
import com.mcpbuilder.live.ShowCommands;
import com.mcpbuilder.live.ShowCommands.Tone;
import com.mcpbuilder.live.ShowQueue;
import com.mcpbuilder.world.CommandGuard;
import com.mcpbuilder.world.PlacementCheck;
import com.mcpbuilder.world.WorldView;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;

/**
 * Tells people what is being built: messages, progress, sounds and particles. What everybody sees goes out as commands
 * through one {@link ShowQueue}, which shares the rate limit with the builds. Where the player may not use those
 * commands, or has turned broadcasting off, the same is shown to the player alone. All of it runs on the client
 * thread.
 */
public final class LiveShow {
   /** The action bar fades after three seconds, so this keeps it standing with little traffic. */
   private static final int REFRESH_TICKS = 40;
   /** A progress update older than this is not worth sending any more. */
   private static final int PROGRESS_LIFETIME = 40;
   private static final int MESSAGE_LIFETIME = 1200;
   /** Shorter jobs are over before anybody has read a progress bar. */
   private static final int SHOW_FROM_COMMANDS = 40;
   /** A long pause does not need repeating for ever. */
   private static final long PAUSE_SHOWN_MILLIS = 30_000;
   /** After the game menu was closed the changed blocks still have to arrive. */
   private static final long CATCH_UP_MILLIS = 2000;
   private static long blindUntil;
   private static final ShowQueue queue = new ShowQueue();
   private static final ReplyMatcher replies = new ReplyMatcher();
   private static final BuildSession<BlockPos, BlockState> session = new BuildSession<>();
   private static final ShowCommands commands = new ShowCommands(LiveShow::root);
   private static LeftoverBars leftovers;
   private static Object sessionLevel;
   private static long tick;
   private static int messages;
   /** This server refused to let the player address others; asking again would only fail again. */
   private static boolean denied;
   private static long contextLineUntil = -1;
   private static boolean barShown;
   private static int barPercent;
   private static String barTitle = "";
   private static Boolean barWanted;
   private static String speaker;

   private LiveShow() {
   }

   static void install() {
      BuildQueue.listen(LiveShow::jobFinished);
   }

   private static LeftoverBars leftovers() {
      if (leftovers == null) {
         leftovers = new LeftoverBars(Minecraft.getInstance().gameDirectory.toPath().resolve("config").resolve("mcpbuilder-bossbar.txt"));
      }

      return leftovers;
   }

   // ------------------------------------------------------------------ sending

   private static ClientPacketListener connection() {
      return Minecraft.getInstance().getConnection();
   }

   private static boolean has(String command) {
      ClientPacketListener connection = connection();
      return connection != null && connection.getCommands().getRoot().getChild(command) != null;
   }

   /** The game's own command, where a plugin has taken the short name for something else. */
   private static String root(String command) {
      return has("minecraft:" + command) ? "minecraft:" + command : command;
   }

   private static boolean may(String command) {
      return !denied && Config.BROADCAST.getAsBoolean() && (has(command) || has("minecraft:" + command));
   }

   /**
    * Sends at most one decorative command; called by the build queue every tick.
    *
    * @return how many were sent, to be taken off what the build may send
    */
   static int send(ClientPacketListener connection, long now, boolean building) {
      tick = now;
      ShowQueue.Item item = queue.poll(now, building);
      if (item == null) {
         return 0;
      }

      String refused = CommandGuard.refusal(item.command());
      if (refused != null) {
         McpBuilder.LOGGER.warn("Announcement dropped: {}", refused);
         return 0;
      }

      replies.sent(item.command(), now);
      connection.sendCommand(item.command());
      if (item.slot().equals("bar:add")) {
         leftovers().shown(server());
      } else if (item.slot().equals("bar:remove")) {
         leftovers().removed(server());
      }

      return 1;
   }

   /** Whether this message answers one of the commands above; then nobody needs to see it. */
   static boolean isReply(TranslatableContents message, long now) {
      if (message == null) {
         return false;
      }

      if (now <= contextLineUntil && message.getKey().equals("command.context.here")) {
         contextLineUntil = -1;
         return true;
      }

      List<String> args = new ArrayList<>();
      for (Object arg : message.getArgs()) {
         args.add(arg instanceof Component c ? c.getString() : String.valueOf(arg));
      }

      ReplyMatcher.Reply reply = replies.match(message.getKey(), args, now);
      if (reply == ReplyMatcher.Reply.DENIED) {
         denied = true;
         // The server quotes the refused command in a second line.
         contextLineUntil = now + 2;
         queue.clear();
         barShown = false;
      }

      return reply != ReplyMatcher.Reply.FOREIGN;
   }

   /** The server, or the singleplayer world. */
   private static String server() {
      Minecraft mc = Minecraft.getInstance();
      return mc.getCurrentServer() != null ? mc.getCurrentServer().ip
         : mc.getSingleplayerServer() != null ? "world " + mc.getSingleplayerServer().getWorldData().getLevelName() : "unknown";
   }

   private static String barId() {
      return ShowCommands.bossBarId(Minecraft.getInstance().getUser().getName());
   }

   // ------------------------------------------------------------------ what is shown

   /** Shows a chat line to everybody, or to the player alone. Returns how many lines were dropped. */
   private static int chat(String who, String text, Tone tone) {
      if (!may("tellraw")) {
         ChatFormatting color = switch (tone) {
            case INFO -> ChatFormatting.WHITE;
            case SUCCESS -> ChatFormatting.GREEN;
            case WARNING -> ChatFormatting.YELLOW;
            case ERROR -> ChatFormatting.RED;
         };
         tell(Component.literal("[" + ShowCommands.clean(who) + "] ").withStyle(ChatFormatting.GOLD)
            .append(Component.literal(ShowCommands.clean(text)).withStyle(color)));
         return 0;
      }

      int dropped = 0;
      for (String command : commands.chat(who, text, tone)) {
         if (!queue.offer("chat:" + messages++, command, tick + MESSAGE_LIFETIME)) {
            dropped++;
         }
      }

      return dropped;
   }

   private static void actionBar(String text, int percent, Tone tone) {
      if (may("title")) {
         queue.offer("progress", commands.actionBar(text, percent, tone.color), tick + PROGRESS_LIFETIME);
      } else {
         String cells = percent < 0 ? "" : "|".repeat(percent / 5) + "§8" + "|".repeat(20 - percent / 5) + "§r " + percent + "% ";
         overlay(Component.literal((cells.isEmpty() ? "" : "§a") + cells + ShowCommands.clean(text)));
      }
   }

   private static void sound(Tone tone) {
      if (!Config.SOUNDS.getAsBoolean()) {
         return;
      }

      if (may("playsound")) {
         queue.offer("sound", commands.sound(tone.sound, 0.6F, tone.pitch), tick + PROGRESS_LIFETIME);
      } else {
         Minecraft.getInstance().getSoundManager().play(
            SimpleSoundInstance.forUI(SoundEvent.createVariableRangeEvent(Identifier.parse(tone.sound)), tone.pitch, 0.6F));
      }
   }

   private static void particles(Box box) {
      if (box == null || !Config.PARTICLES.getAsBoolean() || !may("particle")) {
         return;
      }

      int i = 0;
      for (String command : commands.particles(box)) {
         queue.offer("particle:" + i++, command, tick + MESSAGE_LIFETIME);
      }
   }

   private static void bossBar(String title, int percent, Tone tone) {
      boolean wanted = barWanted == null ? Config.BOSSBAR.getAsBoolean() : barWanted;
      if (!wanted || !may("bossbar")) {
         endBossBar();
         return;
      }

      if (!barShown) {
         String[] slots = {"bar:add", "bar:name", "bar:color", "bar:value", "bar:players"};
         List<String> start = commands.bossBarStart(barId(), title, percent, tone);
         for (int i = 0; i < slots.length; i++) {
            queue.offer(slots[i], start.get(i), tick + MESSAGE_LIFETIME);
         }

         barShown = true;
      } else {
         if (percent != barPercent) {
            queue.offer("bar:value", commands.bossBarValue(barId(), percent), tick + MESSAGE_LIFETIME);
         }

         if (!title.equals(barTitle)) {
            queue.offer("bar:name", commands.bossBarName(barId(), title), tick + MESSAGE_LIFETIME);
         }
      }

      barPercent = percent;
      barTitle = title;
   }

   /** Every way a build can end comes through here. The removal is never dropped and goes out first. */
   private static void endBossBar() {
      if (barShown) {
         barShown = false;
         queue.drop("bar:");
         queue.offerEssential("bar:remove", commands.bossBarRemove(barId()));
      }
   }

   // ------------------------------------------------------------------ builds

   private static void jobFinished(BuildQueue.Job job, boolean cancelled, PlacementCheck.Result check, Map<BlockPos, BlockState> wrong) {
      long blocks = job.expected == null ? 0
         : job.plan.has("blocks_to_change") ? job.plan.get("blocks_to_change").getAsLong() : job.expected.size();
      startSession();
      session.finished(new BuildSession.Finished<>(job.kind, cancelled, blocks, wrong, check != null, check == null ? 0 : check.unloaded(),
         job.failed, job.sent, job.box), job.expected == null ? null : job.expected.keySet(), now());
   }

   private static long now() {
      return System.currentTimeMillis();
   }

   private static void startSession() {
      if (!session.active()) {
         sessionLevel = Minecraft.getInstance().level;
      }
   }

   static void onTick(ClientTickEvent.Post event) {
      Minecraft mc = Minecraft.getInstance();
      if (mc.player == null || mc.level == null || mc.getConnection() == null) {
         return;
      }

      boolean busy = BuildQueue.busy();
      if (busy) {
         startSession();
         session.working(now());
      }

      if (!session.active()) {
         return;
      }

      // While the game menu is open (or the window lost focus) in singleplayer, the server carries out commands but does
      // not show the client their blocks. Judged now, a complete build would be announced as incomplete.
      if (mc.isPaused()) {
         blindUntil = now() + CATCH_UP_MILLIS;
      }

      BuildSession.Summary summary = session.tick(now(), busy || now() < blindUntil, Config.SESSION_IDLE_SECONDS.getAsInt() * 1000L, (pos, planned) -> {
         WorldView world = WorldView.of(mc.level);
         return mc.level == sessionLevel && world.isLoaded(pos) && PlacementCheck.landed(world.get(pos), planned);
      });
      if (summary != null) {
         ended(summary, mc.level == sessionLevel);
      } else if (mc.player.tickCount % REFRESH_TICKS == 0) {
         progress(busy);
      }
   }

   private static void progress(boolean busy) {
      boolean paused = BuildQueue.paused();
      long pending = BuildQueue.pendingCommands();
      if (!session.agentLed() && (!busy || session.blocks() < BuildSession.ANNOUNCE_FROM_BLOCKS && pending < SHOW_FROM_COMMANDS)
         || paused && BuildQueue.pausedMillis() > PAUSE_SHOWN_MILLIS) {
         return;
      }

      BuildQueue.Job job = BuildQueue.running();
      int percent = session.percent(job == null ? 0 : job.sent, pending);
      String text = paused ? text("mcpbuilder.progress.paused")
         : !session.stage().isEmpty() ? session.stage()
         : job != null && job.kind == BuildSession.Kind.UNDO ? text("mcpbuilder.progress.undo")
         : text("mcpbuilder.progress.building", session.jobs() + 1, session.blocks());
      show(text, percent, paused ? Tone.WARNING : Tone.INFO);
   }

   private static void show(String text, int percent, Tone tone) {
      actionBar(text, percent, tone);
      bossBar(name() + ": " + text, percent, tone);
   }

   private static void ended(BuildSession.Summary s, boolean here) {
      queue.drop("progress");
      endBossBar();
      if (s.worthTelling() && Config.SUMMARY.getAsBoolean()) {
         String time = duration(s.millis());
         String text = switch (s.outcome()) {
            case COMPLETE -> text("mcpbuilder.summary.complete", s.blocks(), time);
            case INCOMPLETE -> s.wrong() > 0 ? text("mcpbuilder.summary.incomplete", s.wrong(), s.blocks(), time)
               : text("mcpbuilder.summary.failed_commands", s.failedCommands(), s.blocks(), time);
            case UNCHECKED -> text("mcpbuilder.summary.unchecked", s.unchecked(), s.blocks(), time);
            case CANCELLED -> text("mcpbuilder.summary.cancelled", s.blocks(), time);
         };
         chat(name(), text, s.outcome() == BuildSession.Outcome.COMPLETE ? Tone.SUCCESS : Tone.WARNING);
      }

      if (s.celebrate()) {
         sound(Tone.SUCCESS);
         if (here) {
            particles(s.box());
         }
      }

      speaker = null;
      barWanted = null;
   }

   private static String duration(long millis) {
      long seconds = Math.max(1, Math.round(millis / 1000.0));
      return seconds < 60 ? text("mcpbuilder.duration.seconds", seconds) : text("mcpbuilder.duration.minutes", seconds / 60, seconds % 60);
   }

   /** The player stopped everything: no bar may stay behind. */
   static void stopped() {
      queue.drop("progress");
      endBossBar();
   }

   /** A setting was changed; what it no longer allows disappears now. */
   static void settingsChanged() {
      if (!Config.BROADCAST.getAsBoolean() || !(barWanted == null ? Config.BOSSBAR.getAsBoolean() : barWanted)) {
         endBossBar();
      }
   }

   // ------------------------------------------------------------------ the agent's own announcements

   private static String name() {
      String name = speaker != null ? speaker : ShowCommands.clean(Config.SPEAKER.get());
      return name.isEmpty() ? "MCP Builder" : name;
   }

   /** What an agent wants to say. Null fields were not given; percent is -1 then. */
   public record Announcement(String message, int percent, String stage, Tone tone, String speaker, boolean clear, Boolean bossbar, boolean sound) {
   }

   public static JsonObject announce(Announcement a) {
      JsonObject out = new JsonObject();
      if (a.speaker() != null && !ShowCommands.clean(a.speaker()).isEmpty()) {
         speaker = ShowCommands.clean(a.speaker());
      }

      String who = name();
      if (a.bossbar() != null) {
         barWanted = a.bossbar();
      }

      if (a.clear()) {
         session.agentCleared();
         stopped();
         if (may("title")) {
            queue.offer("progress", commands.clearActionBar(), tick + PROGRESS_LIFETIME);
         } else {
            overlay(Component.empty());
         }

         out.addProperty("cleared", true);
      }

      Tone tone = a.tone() == null ? Tone.INFO : a.tone();
      if (a.message() != null && !ShowCommands.clean(a.message()).isEmpty()) {
         int dropped = chat(who, a.message(), tone);
         out.addProperty("message", dropped == 0 ? "shown" : "partly dropped: too many announcements are waiting");
      }

      if (a.percent() >= 0 || a.stage() != null) {
         startSession();
         session.agentProgress(a.percent(), a.stage() == null ? null : ShowCommands.clean(a.stage()), now());
         int percent = session.percent(0, BuildQueue.pendingCommands());
         show(session.stage().isEmpty() ? who : session.stage(), percent, tone);
         out.addProperty("progress", percent);
      } else if (a.bossbar() != null && !a.bossbar()) {
         endBossBar();
      }

      if (a.sound()) {
         if (Config.SOUNDS.getAsBoolean()) {
            sound(tone);
         } else {
            out.addProperty("sound", "not played: the player has turned sounds off");
         }
      }

      if (Boolean.TRUE.equals(a.bossbar()) && !may("bossbar")) {
         out.addProperty("bossbar", "not shown: broadcasting is off or the player may not use /bossbar here");
      }

      boolean everyone = may("tellraw") || may("title");
      out.addProperty("seen_by", everyone ? "everybody" : "the player only");
      if (!everyone) {
         out.addProperty("why", Config.BROADCAST.getAsBoolean() ? "the server does not let this player use /tellraw and /title on others"
            : "the player has turned broadcasting off");
      }

      if (BuildQueue.paused()) {
         out.addProperty("note", "the player has paused the builds");
      }

      return out;
   }

   // ------------------------------------------------------------------ coming and going

   static void onLogin(ClientPlayerNetworkEvent.LoggingIn event) {
      reset();
      // The commands the server offers arrive a moment later; the queue waits for the first tick with a world.
      BuildQueue.scheduleAfterTicks(100, () -> {
         if (connection() != null && leftovers().standsOn(server()) && !barShown && (has("bossbar") || has("minecraft:bossbar"))) {
            queue.offerEssential("bar:remove", commands.bossBarRemove(barId()));
         }
      });
   }

   static void onLogout(ClientPlayerNetworkEvent.LoggingOut event) {
      // The connection is gone, so a boss bar can only be taken away on the next visit; LeftoverBars remembers it.
      reset();
   }

   private static void reset() {
      queue.clear();
      replies.clear();
      session.abandon();
      denied = false;
      barShown = false;
      barWanted = null;
      speaker = null;
      contextLineUntil = -1;
   }

   // ------------------------------------------------------------------ the player's own screen

   /** Text in the player's language. */
   static String text(String key, Object... args) {
      return Component.translatable(key, args).getString();
   }

   /** A line in this player's chat only. */
   static void tell(Component message) {
      Minecraft.getInstance().gui.hud.getChat().addClientSystemMessage(message);
   }

   static void overlay(Component message) {
      Minecraft.getInstance().gui.hud.setOverlayMessage(message, false);
   }
}
