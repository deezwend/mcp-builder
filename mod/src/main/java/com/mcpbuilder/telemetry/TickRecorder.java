package com.mcpbuilder.telemetry;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.List;
import java.util.Objects;
import net.minecraft.core.BlockPos;

/**
 * Change log for a fixed set of block positions. Knows nothing about sides or networking; the owner decides
 * when to sample. Not thread safe: confine it to the thread of the level it observes.
 */
final class TickRecorder {
   /** What one position looked like at one instant. signal -1 = a needed neighbour chunk was not loaded. */
   record Sample(String state, int signal, String piston) {
      static final Sample UNLOADED = new Sample(null, -1, null);
   }

   @FunctionalInterface
   interface Source {
      Sample read(BlockPos pos);
   }

   /** Vanilla pistons move at most 12 blocks, so anything further from every tracked cell cannot touch one. */
   static final int PISTON_RANGE = 13;

   private final List<BlockPos> positions;
   private final int ticks;
   private final int maxEvents;
   private final Source source;
   private final Sample[] last;
   private final JsonArray initial = new JsonArray();
   private final JsonArray events = new JsonArray();
   private final long startGameTime;
   private long gameTime;
   private int completed;
   private int dropped;
   private int unloadedSamples;
   private String stopped;

   TickRecorder(List<BlockPos> positions, int ticks, int maxEvents, Source source, long gameTime) {
      this.positions = List.copyOf(positions);
      this.ticks = ticks;
      this.maxEvents = maxEvents;
      this.source = source;
      this.startGameTime = gameTime;
      this.gameTime = gameTime;
      this.last = new Sample[this.positions.size()];
      for (int i = 0; i < this.last.length; i++) {
         this.last[i] = source.read(this.positions.get(i));
         var row = new JsonObject();
         describe(row, this.last[i]);
         this.initial.add(row);
      }
   }

   boolean finished() {
      return this.stopped != null || this.completed >= this.ticks;
   }

   int completed() {
      return this.completed;
   }

   int ticks() {
      return this.ticks;
   }

   void stop(String reason) {
      if (!this.finished()) this.stopped = reason;
   }

   /** Call once after every level tick. A frozen level (game time unchanged) is sampled but not counted. */
   void endTick(long now) {
      if (this.finished()) return;
      boolean advanced = now != this.gameTime;
      for (int i = 0; i < this.last.length; i++) this.observe(i, advanced ? "end" : "frozen");
      if (advanced) {
         this.gameTime = now;
         this.completed++;
      }
   }

   /** A neighbour notification left this cell: catches states that are gone again before the tick ends. */
   void notified(BlockPos pos) {
      if (this.finished()) return;
      int i = this.positions.indexOf(pos);
      if (i >= 0) this.observe(i, "update");
   }

   void piston(BlockPos pos, String direction, boolean extend) {
      if (this.finished() || !this.near(pos)) return;
      var row = this.event("piston");
      if (row != null) {
         row.add("pos", xyz(pos));
         row.addProperty("direction", direction);
         row.addProperty("move", extend ? "extend" : "retract");
      }
      for (int i = 0; i < this.last.length; i++) this.observe(i, "piston");
   }

   private boolean near(BlockPos pos) {
      for (BlockPos p : this.positions) {
         if (Math.abs(p.getX() - pos.getX()) <= PISTON_RANGE && Math.abs(p.getY() - pos.getY()) <= PISTON_RANGE
            && Math.abs(p.getZ() - pos.getZ()) <= PISTON_RANGE) return true;
      }
      return false;
   }

   private void observe(int i, String phase) {
      Sample now = this.source.read(this.positions.get(i));
      if (now.state == null) this.unloadedSamples++;
      if (Objects.equals(now, this.last[i])) return;
      this.last[i] = now;
      var row = this.event(phase);
      if (row == null) return;
      row.addProperty("i", i);
      describe(row, now);
   }

   private JsonObject event(String phase) {
      if (this.events.size() >= this.maxEvents) {
         this.dropped++;
         return null;
      }
      var row = new JsonObject();
      // t = number of the tick whose end sample this belongs to; 0 is the baseline.
      row.addProperty("t", this.completed + 1);
      row.addProperty("seq", this.events.size());
      row.addProperty("phase", phase);
      this.events.add(row);
      return row;
   }

   private static void describe(JsonObject row, Sample sample) {
      if (sample.state == null) {
         row.addProperty("loaded", false);
         return;
      }
      row.addProperty("state", sample.state);
      row.addProperty("signal", sample.signal);
      if (sample.piston != null) row.addProperty("moving", sample.piston);
   }

   static JsonArray xyz(BlockPos pos) {
      var a = new JsonArray();
      a.add(pos.getX());
      a.add(pos.getY());
      a.add(pos.getZ());
      return a;
   }

   JsonObject status() {
      var out = new JsonObject();
      out.addProperty("status", !this.finished() ? "running" : this.stopped == null && this.unloadedSamples == 0 ? "done" : "incomplete");
      out.addProperty("ticks_requested", this.ticks);
      out.addProperty("ticks_observed", this.completed);
      return out;
   }

   JsonObject result() {
      var out = this.status();
      if (this.stopped != null) out.addProperty("reason", this.stopped);
      else if (this.unloadedSamples > 0) out.addProperty("reason", "a tracked position was unloaded during the recording");
      out.addProperty("start_game_time", this.startGameTime);
      out.addProperty("end_game_time", this.gameTime);
      var cells = new JsonArray();
      this.positions.forEach(p -> cells.add(xyz(p)));
      out.add("positions", cells);
      out.add("initial", this.initial);
      out.add("events", this.events);
      out.addProperty("dropped_events", this.dropped);
      return out;
   }
}
