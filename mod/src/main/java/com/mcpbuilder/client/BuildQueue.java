package com.mcpbuilder.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.Config;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.world.CommandGuard;
import com.mcpbuilder.world.PlacementCheck;
import com.mcpbuilder.world.WorldView;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.Iterator;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CopyOnWriteArrayList;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.neoforged.neoforge.client.event.ClientChatReceivedEvent.System;
import net.neoforged.neoforge.client.event.ClientTickEvent.Post;

public final class BuildQueue {
   private static final int GRACE_TICKS = 30;
   private static final int MAX_REPORTED_ERRORS = 15;
   /** Block updates arrive a moment after the command feedback; a slow server gets this long to catch up. */
   private static final int SETTLE_TICKS = 10;
   private static final int SETTLE_LIMIT_TICKS = 60;
   private static final Deque<BuildQueue.Job> queue = new ArrayDeque<>();
   private static BuildQueue.Job current;
   private static BuildQueue.Job last;
   private static int nextId = 1;
   private static final List<List<String>> captures = new CopyOnWriteArrayList<>();
   private static final List<DeferredAction> deferred = new ArrayList<>();

   private BuildQueue() {
   }

   public static BuildQueue.Job enqueue(String label, List<String> commands, JsonObject plan) {
      return enqueue(label, commands, plan, null);
   }

   /**
    * @param expected the blocks that should stand in the world afterwards, compared with it before the job reports done
    */
   public static BuildQueue.Job enqueue(String label, List<String> commands, JsonObject plan, Map<BlockPos, BlockState> expected) {
      for (String command : commands) {
         String refused = CommandGuard.refusal(command);
         if (refused != null) {
            throw new ToolException(refused + "\nNone of the " + commands.size() + " command(s) of '" + label + "' was sent: " + command);
         }
      }

      BuildQueue.Job job = new BuildQueue.Job(nextId++, label, commands, plan);
      job.expected = expected == null || expected.isEmpty() ? null : expected;
      if (commands.isEmpty()) {
         job.done.complete(job.status("done"));
         last = job;
         return job;
      } else {
         queue.add(job);
         return job;
      }
   }

   public static JsonObject status() {
      JsonObject o = new JsonObject();
      o.add("current", current == null ? null : current.status("running"));
      o.addProperty("queued_jobs", queue.size());
      o.add("last_finished", last == null ? null : (JsonElement)last.done.getNow(null));
      return o;
   }

   public static int cancelAll(String reason) {
      int n = queue.size() + (current == null ? 0 : 1);
      if (current != null) {
         current.done.complete(current.status("cancelled: " + reason));
         last = current;
         current = null;
      }

      for (BuildQueue.Job j : queue) {
         j.done.complete(j.status("cancelled: " + reason));
      }

      queue.clear();
      return n;
   }

   public static List<String> startCapture() {
      List<String> lines = new CopyOnWriteArrayList<>();
      captures.add(lines);
      return lines;
   }

   public static void stopCapture(List<String> lines) {
      captures.remove(lines);
   }

   public static void scheduleAfterTicks(int ticks, Runnable action) {
      synchronized (deferred) {
         deferred.add(new DeferredAction(Math.max(0, ticks), action));
      }
   }

   public static void onClientTick(Post event) {
      List<Runnable> ready = null;
      synchronized (deferred) {
         if (!deferred.isEmpty()) {
            Iterator<DeferredAction> it = deferred.iterator();
            while (it.hasNext()) {
               DeferredAction d = it.next();
               if (d.ticksRemaining <= 0) {
                  if (ready == null) {
                     ready = new ArrayList<>();
                  }
                  ready.add(d.action);
                  it.remove();
               } else {
                  d.ticksRemaining--;
               }
            }
         }
      }
      if (ready != null) {
         for (Runnable r : ready) {
            r.run();
         }
      }

      Minecraft mc = Minecraft.getInstance();
      ClientPacketListener connection = mc.getConnection();
      if (mc.player != null && connection != null) {
         // Commands run wherever the player is now. A job from another dimension or server must not go on here.
         if (mc.level != null) {
            cancelElsewhere(mc.level);
         }

         if (current == null) {
            current = queue.poll();
            if (current == null) {
               return;
            }
         }

         if (current.sent < current.commands.size()) {
            int perTick = Config.COMMANDS_PER_TICK.getAsInt();

            for (int i = 0; i < perTick && current.sent < current.commands.size(); i++) {
               connection.sendCommand(current.commands.get(current.sent++));
            }
         } else {
            boolean allAnswered = current.succeeded + current.failed + current.noChange >= current.commands.size();
            if ((allAnswered || --current.grace <= 0) && settled(current, mc)) {
               current.done.complete(current.status("done"));
               last = current;
               current = null;
            }
         }
      } else {
         if (current != null || !queue.isEmpty()) {
            cancelAll("left the world");
         }
      }
   }

   /** Compares the world with the plan; the job waits while blocks are still missing and there is time left. */
   private static boolean settled(BuildQueue.Job job, Minecraft mc) {
      if (job.expected == null || mc.level == null) {
         return true;
      }

      int tick = ++job.settle;
      if (tick < SETTLE_TICKS || tick % 5 != 0) {
         return false;
      }

      PlacementCheck.Result result = PlacementCheck.compare(WorldView.of(mc.level), job.expected);
      if (result.wrong() > 0 && tick < SETTLE_LIMIT_TICKS) {
         return false;
      }

      job.plan.add("placed_check", result.toJson());
      return true;
   }

   private static void cancelElsewhere(Object level) {
      if (current != null && current.level != level) {
         current.done.complete(current.status(elsewhere(current)));
         last = current;
         current = null;
      }

      Iterator<BuildQueue.Job> it = queue.iterator();
      while (it.hasNext()) {
         BuildQueue.Job job = it.next();
         if (job.level != level) {
            job.done.complete(job.status(elsewhere(job)));
            last = job;
            it.remove();
         }
      }
   }

   private static String elsewhere(BuildQueue.Job job) {
      return "cancelled: the player changed dimension or world after " + job.sent + " of " + job.commands.size()
         + " commands; the rest was not sent, because it would have been built here instead";
   }

   public static void onSystemChat(System event) {
      Component message = event.getMessage();

      for (List<String> capture : captures) {
         capture.add(message.getString());
      }

      BuildQueue.Job job = current;
      if (job != null && !event.isOverlay()) {
         String key = translationKey(message);
         if (key != null) {
            if (key.startsWith("commands.setblock.success") || key.startsWith("commands.fill.success")) {
               job.succeeded++;
            } else if (!key.equals("commands.setblock.failed") && !key.equals("commands.fill.failed")) {
               if (!key.startsWith("commands.setblock.")
                  && !key.startsWith("commands.fill.")
                  && !key.startsWith("command.")
                  && !key.startsWith("argument.")
                  && !key.startsWith("permissions.")) {
                  return;
               }

               if (!key.equals("command.context.here") && !key.startsWith("command.context")) {
                  job.failed++;
                  if (job.errors.size() < 15) {
                     job.errors.add(message.getString());
                  }
               }
            } else {
               job.noChange++;
            }

            event.setCanceled(true);
         }
      }
   }

   private static String translationKey(Component c) {
      if (c.getContents() instanceof TranslatableContents t) {
         return t.getKey();
      } else {
         for (Component sibling : c.getSiblings()) {
            String key = translationKey(sibling);
            if (key != null) {
               return key;
            }
         }

         return null;
      }
   }

   public static final class Job {
      final int id;
      final String label;
      final List<String> commands;
      final JsonObject plan;
      /** The client level the job was planned against. */
      final Object level = Minecraft.getInstance().level;
      final CompletableFuture<JsonObject> done = new CompletableFuture<>();
      final long startedAt = java.lang.System.currentTimeMillis();
      int sent;
      int succeeded;
      int noChange;
      int failed;
      int grace = 30;
      int settle;
      Map<BlockPos, BlockState> expected;
      final List<String> errors = new ArrayList<>();

      Job(int id, String label, List<String> commands, JsonObject plan) {
         this.id = id;
         this.label = label;
         this.commands = commands;
         this.plan = plan;
      }

      public int id() {
         return this.id;
      }

      public CompletableFuture<JsonObject> done() {
         return this.done;
      }

      JsonObject status(String state) {
         JsonObject o = this.plan.deepCopy();
         o.addProperty("job_id", this.id);
         o.addProperty("label", this.label);
         o.addProperty("state", state);
         o.addProperty("commands_sent", this.sent);
         o.addProperty("commands_total", this.commands.size());
         o.addProperty("succeeded", this.succeeded);
         if (this.noChange > 0) {
            o.addProperty("no_change", this.noChange);
         }

         o.addProperty("failed", this.failed);
         if (!this.errors.isEmpty()) {
            JsonArray arr = new JsonArray();
            this.errors.forEach(arr::add);
            o.add("errors", arr);
         }

         o.addProperty("seconds", Math.round((java.lang.System.currentTimeMillis() - this.startedAt) / 100.0) / 10.0);
         if (state.equals("done") && this.succeeded == 0 && this.failed == 0 && this.noChange == 0 && this.sent > 0) {
            o.addProperty("note", "No command feedback received (sendCommandFeedback may be off). Verify with scan_region.");
         }

         return o;
      }
   }

   private static final class DeferredAction {
      int ticksRemaining;
      final Runnable action;

      DeferredAction(int ticksRemaining, Runnable action) {
         this.ticksRemaining = ticksRemaining;
         this.action = action;
      }
   }
}
