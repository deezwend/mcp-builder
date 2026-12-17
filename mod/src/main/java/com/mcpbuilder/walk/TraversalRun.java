package com.mcpbuilder.walk;

import java.util.ArrayList;
import java.util.List;

/**
 * The decisions of one traversal: every client tick it gets what was observed and answers with a heading to walk
 * or with the reason it is over. It touches nothing itself and has no game dependencies.
 *
 * <p>Once stopped it stays stopped. There is no retry and no detour.
 */
public final class TraversalRun {
   public static final int MAX_WAYPOINTS = 32;
   public static final double MAX_LEG = 24;
   public static final double MAX_TOTAL = 128;
   public static final double MAX_FROM_START = 64;
   static final double ARRIVE = 0.3;
   static final double LEVEL_TOLERANCE = 0.75;
   static final double LOOKAHEAD = 0.9;
   static final double JUMP_WITHIN = 0.55;
   static final double CORRIDOR = 1.25;
   static final double MAX_MOVE_PER_TICK = 1.2;
   static final int MAX_AIR_TICKS = 25;
   private static final double PROGRESS = 0.15;

   public record Limits(double maxDrop, boolean allowJump, int timeoutTicks, int stuckTicks) {
   }

   /** What one tick looks like. stop is a reason found outside (user input, another world, damage), or null. */
   public record Obs(double x, double y, double z, boolean onGround, float health, String stop, String detail) {
      public Obs(double x, double y, double z, boolean onGround, float health) {
         this(x, y, z, onGround, health, null, null);
      }
   }

   /** yaw is in Minecraft degrees (0 south, 90 west). Meaningless when done. */
   public record Step(boolean done, float yaw, boolean jump) {
      static final Step DONE = new Step(true, 0, false);
   }

   public record Outcome(boolean completed, String reason, String detail, StraightWalk.Problem problem) {
   }

   public record Leg(int[] to, double length, double endY, int jumps, StraightWalk.Problem problem) {
   }

   private final List<int[]> waypoints;
   private final Limits limits;
   private final float startHealth;
   private int index;
   private int ticks;
   private int airTicks;
   private double legX;
   private double legZ;
   private double groundY;
   private double x;
   private double y;
   private double z;
   private boolean onGround = true;
   private double travelled;
   private double best = Double.MAX_VALUE;
   private int bestTick;
   private Outcome outcome;

   public TraversalRun(List<int[]> waypoints, Limits limits, double x, double y, double z, float health) {
      this.waypoints = List.copyOf(waypoints);
      this.limits = limits;
      this.startHealth = health;
      this.legX = this.x = x;
      this.legZ = this.z = z;
      this.groundY = this.y = y;
   }

   /** Why these waypoints are out of bounds, or null. */
   public static String validate(double x, double y, double z, List<int[]> waypoints) {
      if (waypoints.isEmpty() || waypoints.size() > MAX_WAYPOINTS) {
         return "waypoints needs 1.." + MAX_WAYPOINTS + " feet positions [x,y,z]";
      }

      double px = x;
      double pz = z;
      double total = 0;
      for (int i = 0; i < waypoints.size(); i++) {
         int[] p = waypoints.get(i);
         double cx = p[0] + 0.5;
         double cz = p[2] + 0.5;
         double leg = Math.hypot(cx - px, cz - pz);
         if (leg > MAX_LEG) {
            return "waypoints[" + i + "] is " + Math.round(leg) + " blocks from the point before it; a leg may be " + (int)MAX_LEG;
         }

         double away = Math.max(Math.hypot(cx - x, cz - z), Math.abs(p[1] - y));
         if (away > MAX_FROM_START) {
            return "waypoints[" + i + "] is " + Math.round(away) + " blocks from the player; the limit is " + (int)MAX_FROM_START;
         }

         total += leg;
         px = cx;
         pz = cz;
      }

      return total > MAX_TOTAL ? "the path is " + Math.round(total) + " blocks long; the limit is " + (int)MAX_TOTAL : null;
   }

   /** The same legs checked against the world as it stands, without moving. Ends after the first leg that fails. */
   public static List<Leg> plan(StraightWalk.Grid grid, double x, double y, double z, List<int[]> waypoints, Limits limits) {
      List<Leg> legs = new ArrayList<>();
      for (int[] p : waypoints) {
         double tx = p[0] + 0.5;
         double tz = p[2] + 0.5;
         double length = Math.hypot(tx - x, tz - z);
         StraightWalk.Probe probe = StraightWalk.probe(grid, x, y, z, tx, tz, length, limits.maxDrop, limits.allowJump);
         StraightWalk.Problem problem = probe.problem();
         if (problem == null && Math.abs(probe.endY() - p[1]) > LEVEL_TOLERANCE) {
            problem = new StraightWalk.Problem("wrong_level", p[0], p[1], p[2], "the line ends at feet height " + round(probe.endY()), length);
         }

         legs.add(new Leg(p.clone(), length, probe.endY(), probe.jumps(), problem));
         if (problem != null) {
            break;
         }

         x = tx;
         y = probe.endY();
         z = tz;
      }

      return legs;
   }

   public Step tick(Obs obs, StraightWalk.Grid grid) {
      if (this.outcome != null) {
         return Step.DONE;
      }

      double moved = Math.sqrt(sq(obs.x - this.x) + sq(obs.y - this.y) + sq(obs.z - this.z));
      this.travelled += Math.hypot(obs.x - this.x, obs.z - this.z);
      this.x = obs.x;
      this.y = obs.y;
      this.z = obs.z;
      this.onGround = obs.onGround;
      this.ticks++;
      if (obs.stop != null) {
         return this.end(obs.stop, obs.detail, null);
      }

      if (obs.health < this.startHealth - 0.001F) {
         return this.end("risk", "health went from " + this.startHealth + " to " + obs.health, null);
      }

      if (moved > MAX_MOVE_PER_TICK) {
         return this.end("risk", "position jumped " + round(moved) + " blocks in one tick (teleport, knockback or server correction)", null);
      }

      if (this.ticks > this.limits.timeoutTicks) {
         return this.end("timeout", "not finished after " + this.limits.timeoutTicks + " ticks", null);
      }

      if (obs.onGround) {
         this.groundY = obs.y;
         this.airTicks = 0;
      } else if (++this.airTicks > MAX_AIR_TICKS || obs.y < this.groundY - this.limits.maxDrop - 0.6) {
         return this.end("risk", "falling", null);
      }

      int[] target = this.waypoints.get(this.index);
      while (Math.hypot(target[0] + 0.5 - obs.x, target[2] + 0.5 - obs.z) < ARRIVE && obs.onGround) {
         if (Math.abs(obs.y - target[1]) > LEVEL_TOLERANCE) {
            return this.end("wrong_level", "reached x/z of waypoint " + this.index + " at feet height " + round(obs.y) + ", wanted " + target[1], null);
         }

         this.legX = target[0] + 0.5;
         this.legZ = target[2] + 0.5;
         this.best = Double.MAX_VALUE;
         if (++this.index == this.waypoints.size()) {
            this.outcome = new Outcome(true, "completed", null, null);
            return Step.DONE;
         }

         target = this.waypoints.get(this.index);
      }

      double tx = target[0] + 0.5;
      double tz = target[2] + 0.5;
      double off = distanceToSegment(obs.x, obs.z, this.legX, this.legZ, tx, tz);
      if (off > CORRIDOR) {
         return this.end("risk", "player is " + round(off) + " blocks off the line to waypoint " + this.index, null);
      }

      double distance = Math.hypot(tx - obs.x, tz - obs.z);
      if (distance < this.best - PROGRESS) {
         this.best = distance;
         this.bestTick = this.ticks;
      } else if (this.ticks - this.bestTick > this.limits.stuckTicks) {
         return this.end("stuck", "no progress toward waypoint " + this.index + " for " + this.limits.stuckTicks + " ticks", null);
      }

      boolean jump = false;
      if (obs.onGround) {
         StraightWalk.Probe probe = StraightWalk.probe(grid, obs.x, obs.y, obs.z, tx, tz, LOOKAHEAD, this.limits.maxDrop, this.limits.allowJump);
         StraightWalk.Problem p = probe.problem();
         if (p != null) {
            boolean obstacle = p.reason().equals("blocked") || p.reason().equals("needs_jump");
            return this.end(obstacle ? "stuck" : "risk", p.reason() + ": " + p.block() + " at " + p.x() + " " + p.y() + " " + p.z(), p);
         }

         jump = probe.jumpAt() >= 0 && probe.jumpAt() <= JUMP_WITHIN;
      }

      return new Step(false, (float)Math.toDegrees(Math.atan2(-(tx - obs.x), tz - obs.z)), jump);
   }

   /** Ends the run for a reason from outside the tick loop. The first reason wins. */
   public void stop(String reason, String detail) {
      if (this.outcome == null) {
         this.end(reason, detail, null);
      }
   }

   private Step end(String reason, String detail, StraightWalk.Problem problem) {
      this.outcome = new Outcome(false, reason, detail, problem);
      return Step.DONE;
   }

   /** Null while the run is going. */
   public Outcome outcome() {
      return this.outcome;
   }

   public int waypointsReached() {
      return this.index;
   }

   public int ticks() {
      return this.ticks;
   }

   public double travelled() {
      return this.travelled;
   }

   public double x() {
      return this.x;
   }

   public double y() {
      return this.y;
   }

   public double z() {
      return this.z;
   }

   public boolean onGround() {
      return this.onGround;
   }

   static double distanceToSegment(double px, double pz, double ax, double az, double bx, double bz) {
      double dx = bx - ax;
      double dz = bz - az;
      double len = dx * dx + dz * dz;
      double t = len == 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / len));
      return Math.hypot(px - ax - t * dx, pz - az - t * dz);
   }

   private static double sq(double v) {
      return v * v;
   }

   private static double round(double v) {
      return Math.round(v * 100) / 100.0;
   }
}
