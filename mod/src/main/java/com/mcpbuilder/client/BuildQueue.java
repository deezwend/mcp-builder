package com.mcpbuilder.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mcpbuilder.Config;
import com.mcpbuilder.McpBuilder;
import com.mcpbuilder.live.Box;
import com.mcpbuilder.live.BuildSession;
import com.mcpbuilder.live.CinematicOrder;
import com.mcpbuilder.live.PauseGate;
import com.mcpbuilder.live.ShowQueue;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.world.CommandGuard;
import com.mcpbuilder.world.PlacementCheck;
import com.mcpbuilder.world.WorldView;
import java.util.HashMap;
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
   /** How the newest ended job ended. Only the report: a job holds its commands and the world it was planned in. */
   private static JsonObject last;
   private static int nextId = 1;
   private static final List<List<String>> captures = new CopyOnWriteArrayList<>();
   private static final List<DeferredAction> deferred = new ArrayList<>();
   private static final PauseGate pause = new PauseGate();
   private static final List<Listener> listeners = new CopyOnWriteArrayList<>();
   private static long tick;
   private static int playerStops;
   /** Reports of the latest finished jobs, so that whoever waits for one is not told about another. */
   private static final Map<Integer, JsonObject> ended = new java.util.LinkedHashMap<>() {
      @Override
      protected boolean removeEldestEntry(Map.Entry<Integer, JsonObject> eldest) {
         return this.size() > 64;
      }
   };

   /** Told about every job that ended, on the client thread. */
   public interface Listener {
      /** @param check how the world compares with the plan, or null when it was not compared */
      void finished(Job job, boolean cancelled, PlacementCheck.Result check, Map<BlockPos, BlockState> wrong);
   }

   public static void listen(Listener listener) {
      listeners.add(listener);
   }

   private BuildQueue() {
   }

   public static BuildQueue.Job enqueue(String label, List<String> commands, JsonObject plan) {
      return enqueue(label, commands, plan, null);
   }

   /**
    * @param expected the blocks that should stand in the world afterwards, compared with it before the job reports done
    */
   public static BuildQueue.Job enqueue(String label, List<String> commands, JsonObject plan, Map<BlockPos, BlockState> expected) {
      return enqueue(label, commands, plan, expected, expected == null ? BuildSession.Kind.OTHER : BuildSession.Kind.BUILD, null);
   }

   /** @param rise the same commands arranged to rise layer by layer, or null to send them as fast as allowed */
   public static BuildQueue.Job enqueue(String label, List<String> commands, JsonObject plan, Map<BlockPos, BlockState> expected,
                                        BuildSession.Kind kind, CinematicOrder.Result rise) {
      for (String command : commands) {
         String refused = CommandGuard.refusal(command);
         if (refused != null) {
            throw new ToolException(refused + "\nNone of the " + commands.size() + " command(s) of '" + label + "' was sent: " + command);
         }
      }

      BuildQueue.Job job = new BuildQueue.Job(nextId++, label, commands, plan, kind);
      if (rise != null) {
         job.layerStarts = rise.layerStarts();
         job.ticksPerLayer = rise.ticksPerLayer(Config.CINEMATIC_LAYER_TICKS.getAsInt());
      }

      job.expected = expected == null || expected.isEmpty() ? null : expected;
      job.box = box(job.expected);
      if (commands.isEmpty()) {
         report(job, "done", true);
         return job;
      } else {
         queue.add(job);
         return job;
      }
   }

   /**
    * The player pressed cancel or undo. Jobs report how often that had happened when they were queued, and an agent that
    * sends a build in parts names that number with the next part, which is refused when it has changed since.
    */
   public static void playerStopped() {
      playerStops++;
   }

   public static int playerStops() {
      return playerStops;
   }

   /** One particular job: waiting, running or lately ended. Null when it is not known (any more). */
   public static JsonObject statusOf(int id) {
      if (current != null && current.id == id) {
         return waiting(current);
      }

      for (BuildQueue.Job job : queue) {
         if (job.id == id) {
            return waiting(job);
         }
      }

      return ended.get(id);
   }

   private static JsonObject waiting(BuildQueue.Job job) {
      JsonObject o = job.status("running");
      if (pause.paused()) {
         o.addProperty("paused", true);
      }

      return o;
   }

   public static JsonObject status() {
      JsonObject o = new JsonObject();
      // Between two jobs the next one counts as running, so that nobody takes the queue for finished.
      BuildQueue.Job running = current != null ? current : queue.peek();
      JsonObject job = running == null ? null : waiting(running);

      o.add("current", job);
      o.addProperty("queued_jobs", current != null || queue.isEmpty() ? queue.size() : queue.size() - 1);
      if (pause.paused()) {
         o.addProperty("paused", true);
         o.addProperty("paused_seconds", pausedMillis() / 1000);
      }

      o.add("last_finished", last);
      return o;
   }

   public static int cancelAll(String reason) {
      List<BuildQueue.Job> stopped = new ArrayList<>();
      if (current != null) {
         stopped.add(current);
      }

      stopped.addAll(queue);
      queue.clear();
      pause.clear();
      BuildQueue.Job running = current;
      current = null;
      // The newest first: whoever puts an undo entry back finds the history in its old order.
      for (int i = stopped.size() - 1; i >= 0; i--) {
         finish(stopped.get(i), "cancelled: " + reason, null, Map.of(), stopped.get(i) == running);
      }

      return stopped.size();
   }

   /** @param newest whether build_status names it as the job that finished last */
   private static void finish(BuildQueue.Job job, String state, PlacementCheck.Result check, Map<BlockPos, BlockState> wrong,
                              boolean newest) {
      for (Listener listener : listeners) {
         try {
            listener.finished(job, state.startsWith("cancelled"), check, wrong);
         } catch (RuntimeException e) {
            // Announcing a build must never be able to spoil it.
            McpBuilder.LOGGER.error("After job {}", job.label, e);
         }
      }

      report(job, state, newest);
   }

   private static void report(BuildQueue.Job job, String state, boolean newest) {
      JsonObject report = job.status(state);
      ended.put(job.id, report);
      if (newest) {
         last = report;
      }

      job.done.complete(report);
   }

   private static Box box(Map<BlockPos, BlockState> cells) {
      if (cells == null) {
         return null;
      }

      int[] b = {Integer.MAX_VALUE, Integer.MAX_VALUE, Integer.MAX_VALUE, Integer.MIN_VALUE, Integer.MIN_VALUE, Integer.MIN_VALUE};
      for (BlockPos p : cells.keySet()) {
         b[0] = Math.min(b[0], p.getX());
         b[1] = Math.min(b[1], p.getY());
         b[2] = Math.min(b[2], p.getZ());
         b[3] = Math.max(b[3], p.getX());
         b[4] = Math.max(b[4], p.getY());
         b[5] = Math.max(b[5], p.getZ());
      }

      return new Box(b[0], b[1], b[2], b[3], b[4], b[5]);
   }

   /** Something is being sent, checked or waits for its turn. */
   public static boolean busy() {
      return current != null || !queue.isEmpty();
   }

   /** Commands are still to be sent, so there is something a pause can hold back. */
   private static boolean unsent() {
      return !queue.isEmpty() || current != null && current.sent < current.commands.size();
   }

   public static PauseGate.Change pause() {
      return pause.pause(unsent(), java.lang.System.currentTimeMillis());
   }

   public static PauseGate.Change resume() {
      return pause.resume();
   }

   public static PauseGate.Change togglePause() {
      return pause.toggle(unsent(), java.lang.System.currentTimeMillis());
   }

   public static boolean paused() {
      return pause.paused();
   }

   public static long pausedMillis() {
      return pause.millis(java.lang.System.currentTimeMillis());
   }

   /** The running job, or the one that is next. */
   public static BuildQueue.Job running() {
      return current != null ? current : queue.peek();
   }

   public static int queued() {
      return queue.size();
   }

   /** All commands of the running and waiting jobs, sent or not. */
   public static long pendingCommands() {
      long n = current == null ? 0 : current.commands.size();
      for (BuildQueue.Job job : queue) {
         n += job.commands.size();
      }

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

         tick++;
         boolean held = pause.holds(unsent());
         // One limit for everything: what is announced this tick is taken from what is built.
         int shown = LiveShow.send(connection, tick, unsent() && !held);
         if (current == null) {
            current = queue.poll();
            if (current == null) {
               return;
            }
         }

         if (current.sent < current.commands.size()) {
            if (held) {
               return;
            }

            int allowed = ShowQueue.buildAllowance(Config.COMMANDS_PER_TICK.getAsInt(), shown);

            for (int i = 0; i < allowed && current.sent < current.commands.size() && current.layerReached(tick); i++) {
               connection.sendCommand(current.commands.get(current.sent++));
            }
         } else {
            boolean allAnswered = current.succeeded + current.failed + current.noChange >= current.commands.size();
            if ((allAnswered || --current.grace <= 0) && settled(current, mc)) {
               BuildQueue.Job job = current;
               current = null;
               finish(job, "done", job.check, job.wrong, true);
            }
         }
      } else {
         pause.clear();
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

      Map<BlockPos, BlockState> wrong = new HashMap<>();
      PlacementCheck.Result result = PlacementCheck.compare(WorldView.of(mc.level), job.expected, wrong);
      if (result.wrong() > 0 && tick < SETTLE_LIMIT_TICKS) {
         return false;
      }

      job.check = result;
      job.wrong = wrong;
      job.plan.add("placed_check", result.toJson());
      return true;
   }

   private static void cancelElsewhere(Object level) {
      if (current != null && current.level != level) {
         BuildQueue.Job job = current;
         current = null;
         finish(job, elsewhere(job), null, Map.of(), true);
      }

      Iterator<BuildQueue.Job> it = queue.iterator();
      while (it.hasNext()) {
         BuildQueue.Job job = it.next();
         if (job.level != level) {
            it.remove();
            finish(job, elsewhere(job), null, Map.of(), true);
         }
      }
   }

   private static String elsewhere(BuildQueue.Job job) {
      return "cancelled: the player changed dimension or world after " + job.sent + " of " + job.commands.size()
         + " commands; the rest was not sent, because it would have been built here instead";
   }

   public static void onSystemChat(System event) {
      Component message = event.getMessage();
      if (!event.isOverlay() && LiveShow.isReply(translatable(message), tick)) {
         event.setCanceled(true);
         return;
      }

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
      TranslatableContents t = translatable(c);
      return t == null ? null : t.getKey();
   }

   private static TranslatableContents translatable(Component c) {
      if (c.getContents() instanceof TranslatableContents t) {
         return t;
      } else {
         for (Component sibling : c.getSiblings()) {
            TranslatableContents t = translatable(sibling);
            if (t != null) {
               return t;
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
      final BuildSession.Kind kind;
      /** The client level the job was planned against. */
      final Object level = Minecraft.getInstance().level;
      final CompletableFuture<JsonObject> done = new CompletableFuture<>();
      final int stopsBefore = playerStops;
      final long startedAt = java.lang.System.currentTimeMillis();
      int sent;
      int succeeded;
      int noChange;
      int failed;
      int grace = 30;
      int settle;
      Map<BlockPos, BlockState> expected;
      Box box;
      PlacementCheck.Result check;
      Map<BlockPos, BlockState> wrong = Map.of();
      /** Cinematic mode: commands that begin a higher layer, and how long the one below is shown first. */
      List<Integer> layerStarts = List.of();
      int ticksPerLayer;
      private int nextLayer;
      private long layerSince = -1;
      final List<String> errors = new ArrayList<>();

      Job(int id, String label, List<String> commands, JsonObject plan, BuildSession.Kind kind) {
         this.kind = kind;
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

      public String label() {
         return this.label;
      }

      public BuildSession.Kind kind() {
         return this.kind;
      }

      public JsonObject plan() {
         return this.plan;
      }

      public int sent() {
         return this.sent;
      }

      public int total() {
         return this.commands.size();
      }

      /** Whether the next command may go now, or the layer below is still to be looked at. */
      private boolean layerReached(long tick) {
         if (this.layerSince < 0) {
            this.layerSince = tick;
         }

         if (this.nextLayer < this.layerStarts.size() && this.sent == this.layerStarts.get(this.nextLayer)) {
            if (tick - this.layerSince < this.ticksPerLayer) {
               return false;
            }

            this.nextLayer++;
            this.layerSince = tick;
         }

         return true;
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

         o.addProperty("player_stops", this.stopsBefore);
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
