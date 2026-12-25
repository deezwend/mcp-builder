package com.mcpbuilder.client;

import com.google.gson.JsonObject;
import com.mcpbuilder.Config;
import com.mcpbuilder.McpBuilder;
import com.mcpbuilder.live.BuildSession;
import com.mcpbuilder.live.PauseGate;
import com.mcpbuilder.live.SecondPress;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.tools.BuilderTools;
import com.mcpbuilder.world.UndoHistory;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.ChatFormatting;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RegisterClientCommandsEvent;
import net.neoforged.neoforge.client.event.RegisterKeyMappingsEvent;
import net.neoforged.neoforge.common.ModConfigSpec.BooleanValue;

/** Keys and the /mcpbuilder command: what the player can do about a build without writing to the agent. */
public final class PlayerControls {
   private static final KeyMapping.Category CATEGORY = new KeyMapping.Category(Identifier.fromNamespaceAndPath(McpBuilder.MODID, "controls"));
   private static final KeyMapping PAUSE = new KeyMapping("key.mcpbuilder.pause", InputConstants.KEY_F8, CATEGORY);
   private static final KeyMapping CANCEL = new KeyMapping("key.mcpbuilder.cancel", InputConstants.KEY_F9, CATEGORY);
   private static final KeyMapping UNDO = new KeyMapping("key.mcpbuilder.undo", InputConstants.KEY_F10, CATEGORY);
   /** The agent recognises a stop by the player from this text. */
   public static final String BY_PLAYER = "stopped by the player in the game";
   /** Blocks of a build that was just stopped are still on their way to this client. */
   private static final int SETTLE_TICKS = 20;
   private static final Map<String, BooleanValue> SWITCHES = new LinkedHashMap<>();
   private static final SecondPress undoPress = new SecondPress();
   private static boolean undoing;

   static {
      SWITCHES.put("sounds", Config.SOUNDS);
      SWITCHES.put("particles", Config.PARTICLES);
      SWITCHES.put("bossbar", Config.BOSSBAR);
      SWITCHES.put("broadcast", Config.BROADCAST);
      SWITCHES.put("summary", Config.SUMMARY);
      SWITCHES.put("preview", Config.PREVIEW);
      SWITCHES.put("cinematic", Config.CINEMATIC);
   }

   private PlayerControls() {
   }

   public static void registerKeys(RegisterKeyMappingsEvent event) {
      event.registerCategory(CATEGORY);
      event.register(PAUSE);
      event.register(CANCEL);
      event.register(UNDO);
   }

   static void onTick(ClientTickEvent.Post event) {
      boolean inWorld = Minecraft.getInstance().player != null;
      while (PAUSE.consumeClick()) {
         if (inWorld) {
            pauseChanged(BuildQueue.togglePause());
         }
      }

      while (CANCEL.consumeClick()) {
         if (inWorld) {
            cancel();
         }
      }

      while (UNDO.consumeClick()) {
         if (inWorld) {
            undo(true);
         }
      }
   }

   // ------------------------------------------------------------------ actions

   private static void say(ChatFormatting color, String key, Object... args) {
      LiveShow.tell(Component.literal("[MCP Builder] ").withStyle(ChatFormatting.GOLD).append(Component.translatable(key, args).withStyle(color)));
   }

   private static void pauseChanged(PauseGate.Change change) {
      switch (change) {
         case PAUSED -> say(ChatFormatting.YELLOW, "mcpbuilder.pause.paused", PAUSE.getTranslatedKeyMessage());
         case RESUMED -> say(ChatFormatting.GREEN, "mcpbuilder.pause.resumed");
         case ALREADY_PAUSED -> say(ChatFormatting.YELLOW, "mcpbuilder.pause.already");
         case NOT_PAUSED -> say(ChatFormatting.GRAY, "mcpbuilder.pause.not_paused");
         case NOTHING_RUNNING -> say(ChatFormatting.GRAY, "mcpbuilder.pause.nothing");
      }
   }

   private static void cancel() {
      undoPress.forget();
      // Also with nothing running: it may be the moment between two parts of a large build.
      BuildQueue.playerStopped();
      int n = BuildQueue.cancelAll(BY_PLAYER);
      LiveShow.stopped();
      if (n == 0) {
         say(ChatFormatting.GRAY, "mcpbuilder.cancel.nothing");
      } else {
         say(ChatFormatting.YELLOW, "mcpbuilder.cancel.done", n, UNDO.getTranslatedKeyMessage());
      }
   }

   /**
    * Undoes the newest entry of the history. During a build that is the running build: it is stopped first, because
    * an undo waiting behind it (or behind a pause) would seem to do nothing. That always takes a second press.
    *
    * @param confirm ask for a second press in any case; a typed command is deliberate enough by itself
    */
   private static void undo(boolean confirm) {
      BuildQueue.Job running = BuildQueue.running();
      if (undoing || running != null && running.kind() == BuildSession.Kind.UNDO) {
         say(ChatFormatting.YELLOW, "mcpbuilder.undo.running");
         return;
      }

      long now = System.currentTimeMillis();
      if (running != null) {
         UndoHistory.Entry entry = BuilderTools.undoOf(running);
         if (entry == null) {
            // Sign texts or a command: undoing "it" would take an earlier build the player did not mean.
            say(ChatFormatting.YELLOW, "mcpbuilder.undo.no_entry", running.label(), CANCEL.getTranslatedKeyMessage());
            return;
         }

         String name = name(entry);
         if (!undoPress.press("stop " + name, now)) {
            say(ChatFormatting.YELLOW, "mcpbuilder.undo.confirm_running", name);
            return;
         }

         undoing = true;
         BuildQueue.playerStopped();
         BuildQueue.cancelAll(BY_PLAYER);
         LiveShow.stopped();
         if (running.sent() == 0) {
            undoing = false;
            say(ChatFormatting.GREEN, "mcpbuilder.undo.not_begun", name);
            return;
         }

         BuildQueue.scheduleAfterTicks(SETTLE_TICKS, () -> startUndo(entry.id()));
         return;
      }

      UndoHistory.Entry newest = BuilderTools.newestUndo();
      if (newest == null) {
         say(ChatFormatting.GRAY, "mcpbuilder.undo.refused.empty");
         return;
      }

      if (confirm && !undoPress.press(name(newest), now)) {
         say(ChatFormatting.YELLOW, "mcpbuilder.undo.confirm", name(newest), UNDO.getTranslatedKeyMessage());
         return;
      }

      undoPress.forget();
      undoing = true;
      BuildQueue.playerStopped();
      startUndo(newest.id());
   }

   private static String name(UndoHistory.Entry entry) {
      return entry.label() + " #" + entry.id();
   }

   private static void startUndo(int id) {
      // Asking the server what is in the chests may take seconds and must not happen on the client thread.
      Thread worker = new Thread(() -> {
         try {
            List<BuildQueue.Job> jobs = BuilderTools.undoByPlayer(id);
            Minecraft.getInstance().execute(() -> {
               undoing = false;
               for (BuildQueue.Job job : jobs) {
                  say(ChatFormatting.GRAY, "mcpbuilder.undo.started", undone(job));
                  // Not a word about success before the job itself has ended and looked at the world.
                  job.done().thenAccept(status -> Minecraft.getInstance().execute(() -> undoEnded(job, status)));
               }
            });
         } catch (Throwable e) {
            Minecraft.getInstance().execute(() -> {
               undoing = false;
               refused(e);
            });
         }
      }, "mcpbuilder-undo");
      worker.setDaemon(true);
      worker.start();
   }

   private static void refused(Throwable e) {
      Throwable cause = e;
      while (!(cause instanceof ToolException) && cause.getCause() != null) {
         cause = cause.getCause();
      }

      if (cause instanceof ToolException t && t.reason() != null) {
         say(ChatFormatting.RED, "mcpbuilder.undo.refused." + t.reason(), t.args());
      } else {
         McpBuilder.LOGGER.warn("Undo by the player failed", e);
         say(ChatFormatting.RED, "mcpbuilder.undo.refused.other", String.valueOf(cause.getMessage()));
      }
   }

   /** The name of the build an undo job reverts. */
   private static String undone(BuildQueue.Job job) {
      return job.label().startsWith("undo ") ? job.label().substring(5) : job.label();
   }

   private static void undoEnded(BuildQueue.Job job, JsonObject status) {
      String what = undone(job);
      if (status.get("state").getAsString().startsWith("cancelled")) {
         say(ChatFormatting.RED, "mcpbuilder.undo.cancelled", what);
         return;
      }

      JsonObject check = status.has("placed_check") ? status.getAsJsonObject("placed_check") : new JsonObject();
      int wrong = check.has("wrong") ? check.get("wrong").getAsInt() : 0;
      int unloaded = check.has("unloaded") ? check.get("unloaded").getAsInt() : 0;
      int failed = check.has("wrong") ? 0 : status.get("failed").getAsInt();
      if (wrong + failed > 0) {
         say(ChatFormatting.RED, "mcpbuilder.undo.incomplete", what, wrong + failed);
      } else if (unloaded > 0) {
         say(ChatFormatting.YELLOW, "mcpbuilder.undo.unchecked", what, unloaded);
      } else {
         say(ChatFormatting.GREEN, "mcpbuilder.undo.done", what);
      }
   }

   private static MutableComponent onOff(boolean on) {
      return Component.translatable(on ? "mcpbuilder.on" : "mcpbuilder.off").withStyle(on ? ChatFormatting.GREEN : ChatFormatting.GRAY);
   }

   private static void status() {
      BuildQueue.Job job = BuildQueue.running();
      if (job == null) {
         say(ChatFormatting.WHITE, "mcpbuilder.status.idle");
      } else {
         say(ChatFormatting.WHITE, BuildQueue.paused() ? "mcpbuilder.status.paused" : "mcpbuilder.status.running",
            job.label(), job.sent(), job.total(), BuildQueue.queued());
      }

      say(ChatFormatting.WHITE, "mcpbuilder.status.speed", Config.COMMANDS_PER_TICK.getAsInt());
      SWITCHES.forEach((name, setting) -> say(ChatFormatting.WHITE, "mcpbuilder.setting", Component.translatable("mcpbuilder.configuration." + setting.getPath().getLast()),
         onOff(setting.getAsBoolean())));
   }

   // ------------------------------------------------------------------ the command

   public static void registerCommands(RegisterClientCommandsEvent event) {
      LiteralArgumentBuilder<CommandSourceStack> root = Commands.literal("mcpbuilder").executes(c -> run(PlayerControls::status));
      root.then(Commands.literal("status").executes(c -> run(PlayerControls::status)));
      root.then(Commands.literal("pause").executes(c -> run(() -> pauseChanged(BuildQueue.pause()))));
      root.then(Commands.literal("resume").executes(c -> run(() -> pauseChanged(BuildQueue.resume()))));
      root.then(Commands.literal("cancel").executes(c -> run(PlayerControls::cancel)));
      root.then(Commands.literal("undo").executes(c -> run(() -> undo(false))));
      root.then(Commands.literal("speed").then(Commands.argument("commands_per_tick", IntegerArgumentType.integer(1, 50)).executes(c -> {
         int speed = IntegerArgumentType.getInteger(c, "commands_per_tick");
         return run(() -> {
            Config.change(Config.COMMANDS_PER_TICK, speed);
            say(ChatFormatting.GREEN, "mcpbuilder.status.speed", speed);
            // Paper counts packets: 30 a tick has got a player kicked.
            if (speed > 6 && !Minecraft.getInstance().hasSingleplayerServer()) {
               say(ChatFormatting.YELLOW, "mcpbuilder.speed.warning");
            }
         });
      })));
      SWITCHES.forEach((name, setting) -> {
         LiteralArgumentBuilder<CommandSourceStack> node = Commands.literal(name)
            .then(Commands.literal("on").executes(c -> run(() -> set(setting, true))))
            .then(Commands.literal("off").executes(c -> run(() -> set(setting, false))));
         if (name.equals("preview")) {
            node.then(Commands.literal("clear").executes(c -> run(() -> say(ChatFormatting.GRAY,
               PreviewFrame.clear() ? "mcpbuilder.preview.cleared" : "mcpbuilder.preview.nothing"))));
         }

         root.then(node);
      });
      event.getDispatcher().register(root);
   }

   private static void set(BooleanValue setting, boolean on) {
      Config.change(setting, on);
      LiveShow.settingsChanged();
      say(ChatFormatting.WHITE, "mcpbuilder.setting", Component.translatable("mcpbuilder.configuration." + setting.getPath().getLast()), onOff(on));
      if (setting == Config.CINEMATIC && on) {
         say(ChatFormatting.GRAY, "mcpbuilder.cinematic.next");
      }
   }

   private static int run(Runnable action) {
      action.run();
      return 1;
   }
}
