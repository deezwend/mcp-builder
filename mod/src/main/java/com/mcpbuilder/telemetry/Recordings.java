package com.mcpbuilder.telemetry;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.piston.PistonMovingBlockEntity;
import net.minecraft.world.level.chunk.status.ChunkStatus;

/**
 * The recordings of one side (the client, or the current server). Every method must run on that side's main thread.
 */
public final class Recordings {
   public static final int MAX_POSITIONS = 64;
   public static final int MAX_TICKS = 1200;
   public static final int MAX_EVENTS = 4000;
   /** Remote results travel in one custom payload, so they are kept smaller. */
   public static final int MAX_REMOTE_EVENTS = 1500;
   private static final int MAX_SESSIONS = 8;
   private static final long TTL_NANOS = 600_000_000_000L;

   private record Session(UUID owner, Level level, TickRecorder recorder, long created) {}

   private final Map<UUID, Session> sessions = new LinkedHashMap<>();

   /** Validates {positions, ticks} and starts recording. Never loads a chunk. */
   public JsonObject start(UUID owner, Level level, JsonObject request, int maxEvents, BlockPos near, int maxDistance) {
      List<BlockPos> positions = positions(request.get("positions"));
      int ticks = integer(request.get("ticks"), 100, "ticks");
      if (ticks < 1 || ticks > MAX_TICKS) throw new TelemetryException("ticks must be 1.." + MAX_TICKS);
      for (BlockPos pos : positions) {
         if (near != null && !within(pos, near, maxDistance))
            throw new TelemetryException("position " + pos.toShortString() + " is more than " + maxDistance + " blocks from you");
         if (level.isOutsideBuildHeight(pos))
            throw new TelemetryException("position " + pos.toShortString() + " is outside the world height");
         if (!loaded(level, pos.getX() >> 4, pos.getZ() >> 4))
            throw new TelemetryException("position " + pos.toShortString() + " is not in a loaded chunk");
      }
      this.expire();
      if (this.sessions.size() >= MAX_SESSIONS) throw new TelemetryException("too many open recordings; read or cancel one first");
      for (Session s : this.sessions.values()) {
         if (s.owner.equals(owner) && !s.recorder.finished())
            throw new TelemetryException("a recording is already running; read or cancel it first");
      }
      UUID id = UUID.randomUUID();
      var recorder = new TickRecorder(positions, ticks, maxEvents, pos -> sample(level, pos), level.getGameTime());
      this.sessions.put(id, new Session(owner, level, recorder, System.nanoTime()));
      JsonObject out = recorder.status();
      out.addProperty("recording_id", id.toString());
      out.addProperty("dimension", level.dimension().identifier().toString());
      return out;
   }

   /** Progress while running; the full result, once, when finished. */
   public JsonObject read(UUID owner, UUID id) {
      Session s = this.owned(owner, id);
      if (!s.recorder.finished()) {
         JsonObject out = s.recorder.status();
         out.addProperty("recording_id", id.toString());
         return out;
      }
      this.sessions.remove(id);
      return finish(s);
   }

   public JsonObject cancel(UUID owner, UUID id) {
      Session s = this.owned(owner, id);
      this.sessions.remove(id);
      s.recorder.stop("cancelled");
      return finish(s);
   }

   private static JsonObject finish(Session s) {
      JsonObject out = s.recorder.result();
      out.addProperty("dimension", s.level.dimension().identifier().toString());
      return out;
   }

   private Session owned(UUID owner, UUID id) {
      this.expire();
      Session s = this.sessions.get(id);
      if (s == null || !s.owner.equals(owner)) throw new TelemetryException("unknown or expired recording_id");
      return s;
   }

   private void expire() {
      long now = System.nanoTime();
      this.sessions.values().removeIf(s -> now - s.created > TTL_NANOS);
   }

   public boolean idle() {
      return this.sessions.isEmpty();
   }

   public void endTick(Level level) {
      for (Session s : this.sessions.values()) {
         if (s.level == level) s.recorder.endTick(level.getGameTime());
      }
   }

   public void notified(Level level, BlockPos pos) {
      for (Session s : this.sessions.values()) {
         if (s.level == level) s.recorder.notified(pos);
      }
   }

   public void piston(Level level, BlockPos pos, Direction direction, boolean extend) {
      for (Session s : this.sessions.values()) {
         if (s.level == level) s.recorder.piston(pos, direction.getSerializedName(), extend);
      }
   }

   public void dropOwner(UUID owner) {
      this.sessions.values().removeIf(s -> s.owner.equals(owner));
   }

   /** The world went away: keep what was seen readable, but stop sampling it. */
   public void stopAll(String reason) {
      this.sessions.values().forEach(s -> s.recorder.stop(reason));
   }

   public void clear() {
      this.sessions.clear();
   }

   private static TickRecorder.Sample sample(Level level, BlockPos pos) {
      if (!loaded(level, pos.getX() >> 4, pos.getZ() >> 4)) return TickRecorder.Sample.UNLOADED;
      var state = level.getBlockState(pos);
      // A signal query reads up to two blocks away. On a server that could load a chunk, so check first.
      int signal = -1;
      boolean around = true;
      for (int cx = (pos.getX() - 2) >> 4; around && cx <= (pos.getX() + 2) >> 4; cx++) {
         for (int cz = (pos.getZ() - 2) >> 4; around && cz <= (pos.getZ() + 2) >> 4; cz++) {
            around = loaded(level, cx, cz);
         }
      }
      if (around) signal = level.getBestNeighborSignal(pos);
      String moving = null;
      if (level.getBlockEntity(pos) instanceof PistonMovingBlockEntity piston) {
         moving = BlockStateParser.serialize(piston.getMovedState())
            + " direction=" + piston.getDirection().getSerializedName()
            + " extending=" + piston.isExtending()
            + " source=" + piston.isSourcePiston()
            + " progress=" + piston.getProgress(1.0F);
      }
      return new TickRecorder.Sample(BlockStateParser.serialize(state), signal, moving);
   }

   private static boolean loaded(Level level, int chunkX, int chunkZ) {
      return level.getChunkSource().getChunk(chunkX, chunkZ, ChunkStatus.FULL, false) != null;
   }

   private static boolean within(BlockPos a, BlockPos b, int distance) {
      return Math.abs((long)a.getX() - b.getX()) <= distance && Math.abs((long)a.getZ() - b.getZ()) <= distance;
   }

   static List<BlockPos> positions(JsonElement value) {
      if (value == null || !value.isJsonArray() || value.getAsJsonArray().isEmpty() || value.getAsJsonArray().size() > MAX_POSITIONS)
         throw new TelemetryException("positions must be a list of 1.." + MAX_POSITIONS + " [x,y,z]");
      var out = new LinkedHashMap<BlockPos, BlockPos>();
      for (JsonElement e : value.getAsJsonArray()) {
         if (!e.isJsonArray() || e.getAsJsonArray().size() != 3) throw new TelemetryException("each position must be [x,y,z]");
         var a = e.getAsJsonArray();
         var pos = new BlockPos(integer(a.get(0), null, "x"), integer(a.get(1), null, "y"), integer(a.get(2), null, "z"));
         out.put(pos, pos);
      }
      return new ArrayList<>(out.keySet());
   }

   static int integer(JsonElement value, Integer fallback, String name) {
      if ((value == null || value.isJsonNull()) && fallback != null) return fallback;
      if (value == null || !value.isJsonPrimitive() || !value.getAsJsonPrimitive().isNumber())
         throw new TelemetryException(name + " must be an integer");
      try {
         return value.getAsBigDecimal().intValueExact();
      } catch (ArithmeticException | NumberFormatException e) {
         throw new TelemetryException(name + " must be an integer");
      }
   }

   static UUID id(JsonElement value) {
      try {
         return UUID.fromString(value.getAsString());
      } catch (RuntimeException e) {
         throw new TelemetryException("recording_id must be a recording id returned by a start");
      }
   }

   /** Runs one {op: start|read|cancel} request. Shared by the client, the integrated server and remote requests. */
   public JsonObject handle(String op, UUID owner, Level level, JsonObject request, int maxEvents, BlockPos near, int maxDistance) {
      return switch (op) {
         case "start" -> this.start(owner, level, request, maxEvents, near, maxDistance);
         case "read" -> this.read(owner, id(request.get("recording_id")));
         case "cancel" -> this.cancel(owner, id(request.get("recording_id")));
         default -> throw new TelemetryException("unknown op");
      };
   }
}
