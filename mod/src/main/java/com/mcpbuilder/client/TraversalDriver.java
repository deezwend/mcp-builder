package com.mcpbuilder.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mcpbuilder.Config;
import com.mcpbuilder.walk.StraightWalk;
import com.mcpbuilder.walk.TraversalRun;
import com.mcpbuilder.world.TraversalGrid;
import com.mcpbuilder.world.WorldView;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Options;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.ClientInput;
import net.minecraft.client.player.KeyboardInput;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Input;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec2;
import net.neoforged.neoforge.client.event.ClientTickEvent;

/**
 * Walks the player for test_traversal. For the length of a run {@code player.input} is replaced by a wrapper that
 * still reads the real keyboard first; key bindings are never pressed, so there is no key that could stay down.
 * The original input object goes back on every way out. Client thread only, except hookAlive().
 */
public final class TraversalDriver {
   private static final long HOOK_FRESH_NANOS = 1_000_000_000L;
   private static final long NO_INPUT_TICK_NANOS = 2_000_000_000L;
   private static Session active;
   private static volatile long lastHook;
   private static volatile boolean hookSeen;

   private TraversalDriver() {
   }

   /** Whether {@link #tick} is wired to the client tick event. Without it nobody would watch a run from outside. */
   public static boolean hookAlive() {
      return hookSeen && System.nanoTime() - lastHook < HOOK_FRESH_NANOS;
   }

   /** Everything that speaks against taking the controls right now. Empty means a run may start. */
   public static List<String> startBlockers(double hostileRadius) {
      List<String> out = new ArrayList<>();
      Minecraft mc = Minecraft.getInstance();
      LocalPlayer player = mc.player;
      if (player == null || mc.level == null) {
         out.add("the player is not in a world");
         return out;
      }

      if (!Config.ALLOW_COMMANDS.getAsBoolean()) {
         out.add("actions are switched off (allowCommands=false)");
      }

      if (!hookAlive()) {
         out.add("the client tick hook is not running (TraversalDriver::tick is not registered, or the game is frozen)");
      }

      if (active != null) {
         out.add("another traversal is running");
      }

      if (BuildQueue.status().get("queued_jobs").getAsInt() > 0 || !BuildQueue.status().get("current").isJsonNull()) {
         out.add("a build job is still running");
      }

      if (mc.gui.screen() != null) {
         out.add("a screen is open (" + mc.gui.screen().getClass().getSimpleName() + ")");
      }

      if (player.input == null || player.input.getClass() != KeyboardInput.class) {
         out.add("something else is controlling the player's input");
      } else if (!player.input.keyPresses.equals(Input.EMPTY)) {
         out.add("a movement key is held down or toggled on");
      }

      if (actionKey(mc.options) != null) {
         out.add("the " + actionKey(mc.options) + " key is held down");
      }

      if (mc.getCameraEntity() != player) {
         out.add("the camera is not on the player");
      }

      String state = unsafeState(player);
      if (state != null) {
         out.add(state);
      }

      if (!player.onGround()) {
         out.add("the player is not standing on the ground");
      }

      String hostile = hostileNear(mc.level, player, hostileRadius);
      if (hostile != null) {
         out.add(hostile);
      }

      return out;
   }

   /**
    * Takes the controls. The caller has checked {@link #startBlockers}; watched are the blocks along the path as
    * they were when it was checked. The future completes with the report, after the controls are back.
    */
   public static CompletableFuture<JsonObject> start(List<int[]> waypoints, TraversalRun.Limits limits, double hostileRadius,
                                                     Map<BlockPos, BlockState> watched) {
      Minecraft mc = Minecraft.getInstance();
      LocalPlayer player = mc.player;
      Session s = new Session();
      s.player = player;
      s.level = mc.level;
      s.waypoints = List.copyOf(waypoints);
      s.run = new TraversalRun(waypoints, limits, player.getX(), player.getY(), player.getZ(), health(player));
      s.hostileRadius = hostileRadius;
      s.watched = new LinkedHashMap<>(watched);
      s.startYaw = s.lastYaw = player.getYRot();
      s.startPitch = s.lastPitch = player.getXRot();
      s.slot = player.getInventory().getSelectedSlot();
      s.lastInputTick = System.nanoTime();
      // Ticks can run slow; the wall clock is the outer limit.
      s.deadline = s.lastInputTick + limits.timeoutTicks() * 50_000_000L + 3_000_000_000L;
      s.original = player.input;
      s.wrapper = new Wrapper(s);
      s.wrapper.pass();
      active = s;
      player.input = s.wrapper;
      return s.done;
   }

   /** Ends a running traversal and gives the controls back. Does nothing when none is running. */
   public static void abort(String reason, String detail) {
      Session s = active;
      if (s != null) {
         s.run.stop(reason, detail);
         finish(s);
      }
   }

   /** Watches a run from outside the player's own tick: a paused game or a dead player would otherwise keep the wrapper. */
   public static void tick(ClientTickEvent.Post event) {
      lastHook = System.nanoTime();
      hookSeen = true;
      Session s = active;
      if (s == null) {
         return;
      }

      Minecraft mc = Minecraft.getInstance();
      if (mc.player != s.player || mc.level != s.level) {
         abort("world_changed", "the player left, respawned or changed dimension");
      } else if (mc.gui.screen() != null) {
         abort("user_input", "a screen opened (" + mc.gui.screen().getClass().getSimpleName() + ")");
      } else if (s.player.input != s.wrapper) {
         abort("risk", "something else took over the player's input");
      } else if (lastHook > s.deadline) {
         abort("timeout", "the wall clock limit was reached");
      } else if (lastHook - s.lastInputTick > NO_INPUT_TICK_NANOS) {
         abort("timeout", "the player was not ticked for 2 seconds (paused or frozen)");
      }
   }

   private static TraversalRun.Obs observe(Session s) {
      LocalPlayer p = s.player;
      String stop = null;
      String detail = null;
      Minecraft mc = Minecraft.getInstance();
      Input keys = s.original.keyPresses;
      if (mc.player != p || mc.level != s.level) {
         stop = "world_changed";
         detail = "the player left, respawned or changed dimension";
      } else if (System.nanoTime() > s.deadline) {
         stop = "timeout";
         detail = "the wall clock limit was reached";
      } else if (mc.gui.screen() != null) {
         stop = "user_input";
         detail = "a screen opened";
      } else if (!keys.equals(Input.EMPTY)) {
         stop = "user_input";
         detail = "a movement key was pressed";
      } else if (actionKey(mc.options) != null) {
         stop = "user_input";
         detail = "the " + actionKey(mc.options) + " key was pressed";
      } else if (p.getInventory().getSelectedSlot() != s.slot) {
         stop = "user_input";
         detail = "the hotbar slot changed";
      } else if (Math.abs(Mth.wrapDegrees(p.getYRot() - s.lastYaw)) > 0.05F || Math.abs(p.getXRot() - s.lastPitch) > 0.05F) {
         stop = "user_input";
         detail = "the view was turned (mouse or server)";
      } else if (!Config.ALLOW_COMMANDS.getAsBoolean()) {
         stop = "risk";
         detail = "actions were switched off";
      } else if (p.hurtTime > 0) {
         stop = "risk";
         detail = "the player was hurt";
      } else if (unsafeState(p) != null) {
         stop = "risk";
         detail = unsafeState(p);
      } else {
         for (var cell : s.watched.entrySet()) {
            if (!WorldView.loaded(s.level, cell.getKey()) || s.level.getBlockState(cell.getKey()) != cell.getValue()) {
               stop = "world_changed";
               detail = "the block at " + cell.getKey().toShortString() + " changed or unloaded during the run";
               break;
            }
         }

         if (stop == null && s.run.ticks() % 5 == 0) {
            detail = hostileNear(s.level, p, s.hostileRadius);
            if (detail != null) {
               stop = "risk";
            }
         }
      }

      return new TraversalRun.Obs(p.getX(), p.getY(), p.getZ(), p.onGround(), health(p), stop, detail);
   }

   private static float health(LocalPlayer player) {
      return player.getHealth() + player.getAbsorptionAmount();
   }

   private static String unsafeState(LocalPlayer p) {
      if (!p.isAlive()) return "the player is dead";
      if (p.isSpectator()) return "the player is in spectator mode";
      if (p.getAbilities().flying) return "the player is flying";
      if (p.isFallFlying()) return "the player is gliding";
      if (p.isPassenger()) return "the player is riding something";
      if (p.isSleeping()) return "the player is sleeping";
      if (p.isOnFire()) return "the player is on fire";
      if (p.isInWater() || p.isInLava()) return "the player is in a fluid";
      return null;
   }

   private static String actionKey(Options o) {
      if (o.keyAttack.isDown()) return "attack";
      if (o.keyUse.isDown()) return "use";
      if (o.keyDrop.isDown()) return "drop";
      if (o.keySwapOffhand.isDown()) return "swap hands";
      if (o.keyPickItem.isDown()) return "pick block";
      return null;
   }

   private static String hostileNear(ClientLevel level, LocalPlayer player, double radius) {
      if (radius <= 0) {
         return null;
      }

      for (Entity e : level.getEntities(player, player.getBoundingBox().inflate(radius), e -> e instanceof Enemy && e.isAlive())) {
         return "hostile " + BuiltInRegistries.ENTITY_TYPE.getKey(e.getType()) + " within " + Math.round(e.distanceTo(player)) + " blocks";
      }

      return null;
   }

   private static void finish(Session s) {
      if (active == s) {
         active = null;
      }

      // Controls first: nothing below may keep them.
      if (s.player.input == s.wrapper) {
         s.player.input = s.original;
      }

      TraversalRun.Outcome outcome = s.run.outcome();
      boolean viewRestored = false;
      // A player who took the mouse keeps the view they chose.
      if (Minecraft.getInstance().player == s.player && !"user_input".equals(outcome.reason())) {
         s.player.setYRot(s.startYaw);
         s.player.setXRot(s.startPitch);
         viewRestored = true;
      }

      JsonObject out = new JsonObject();
      out.addProperty("status", outcome.completed() ? "completed" : "stopped");
      out.addProperty("executed", true);
      out.addProperty("reason", outcome.reason());
      if (outcome.detail() != null) {
         out.addProperty("detail", outcome.detail());
      }

      TraversalRun run = s.run;
      JsonArray position = new JsonArray();
      position.add(round(run.x()));
      position.add(round(run.y()));
      position.add(round(run.z()));
      out.add(outcome.completed() ? "position" : outcome.reason().equals("stuck") ? "stuck_at" : "stopped_at", position);
      JsonArray feet = new JsonArray();
      feet.add((int)Math.floor(run.x()));
      feet.add((int)Math.floor(run.y() + 1.0E-4));
      feet.add((int)Math.floor(run.z()));
      out.add("feet", feet);
      out.addProperty("on_ground", run.onGround());
      out.addProperty("waypoints_reached", run.waypointsReached());
      out.addProperty("waypoints_total", s.waypoints.size());
      if (run.waypointsReached() < s.waypoints.size()) {
         int[] target = s.waypoints.get(run.waypointsReached());
         JsonArray t = new JsonArray();
         for (int v : target) t.add(v);
         out.add("target", t);
         out.addProperty("distance_to_target", round(Math.hypot(target[0] + 0.5 - run.x(), target[2] + 0.5 - run.z())));
         StraightWalk.Problem problem = outcome.problem();
         if (problem == null && outcome.reason().equals("stuck") && Minecraft.getInstance().level == s.level) {
            problem = StraightWalk.probe(new TraversalGrid(WorldView.of(s.level)), run.x(), run.y(), run.z(),
               target[0] + 0.5, target[2] + 0.5, 1.5, 1, false).problem();
         }

         if (problem != null) {
            JsonObject blocker = new JsonObject();
            blocker.addProperty("reason", problem.reason());
            blocker.addProperty("block", problem.block());
            JsonArray at = new JsonArray();
            at.add(problem.x());
            at.add(problem.y());
            at.add(problem.z());
            blocker.add("pos", at);
            out.add("blocker", blocker);
         }
      }

      out.addProperty("ticks", run.ticks());
      out.addProperty("travelled", round(run.travelled()));
      out.addProperty("controls_restored", s.player.input != s.wrapper);
      out.addProperty("view_restored", viewRestored);
      s.done.complete(out);
   }

   private static double round(double v) {
      return Math.round(v * 100) / 100.0;
   }

   private static final class Session {
      final CompletableFuture<JsonObject> done = new CompletableFuture<>();
      LocalPlayer player;
      ClientLevel level;
      List<int[]> waypoints;
      TraversalRun run;
      double hostileRadius;
      Map<BlockPos, BlockState> watched;
      ClientInput original;
      Wrapper wrapper;
      float startYaw;
      float startPitch;
      float lastYaw;
      float lastPitch;
      int slot;
      long deadline;
      long lastInputTick;
   }

   private static final class Wrapper extends ClientInput {
      private final Session session;

      Wrapper(Session session) {
         this.session = session;
      }

      void pass() {
         this.keyPresses = this.session.original.keyPresses;
         this.moveVector = this.session.original.getMoveVector();
      }

      @Override
      public void tick() {
         Session s = this.session;
         // The real keyboard is read first, every tick: that is how user input is seen, and what remains on exit.
         s.original.tick();
         this.pass();
         if (active != s) {
            if (s.player.input == this) {
               s.player.input = s.original;
            }

            return;
         }

         try {
            s.lastInputTick = System.nanoTime();
            TraversalRun.Step step = s.run.tick(observe(s), new TraversalGrid(WorldView.of(s.level)));
            if (step.done()) {
               finish(s);
               return;
            }

            float yaw = s.player.getYRot();
            s.player.setYRot(yaw + Mth.wrapDegrees(step.yaw() - yaw));
            s.lastYaw = s.player.getYRot();
            this.keyPresses = new Input(true, false, false, false, step.jump(), false, false);
            this.moveVector = new Vec2(0.0F, 1.0F);
         } catch (RuntimeException | Error e) {
            this.pass();
            abort("error", e.toString());
         }
      }
   }
}
