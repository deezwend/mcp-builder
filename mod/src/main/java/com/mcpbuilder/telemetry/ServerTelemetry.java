package com.mcpbuilder.telemetry;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.logging.LogUtils;
import java.lang.reflect.Field;
import java.util.Arrays;
import java.util.Collection;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.gamerules.GameRules;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.event.level.PistonEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.LevelTickEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Read-only measurements of the server running in this JVM (dedicated or integrated).
 * All state belongs to the server thread.
 */
public final class ServerTelemetry {
   private ServerTelemetry() {}

   /** Owner of requests made in-process by the player hosting an integrated server. */
   public static final UUID HOST = new UUID(0L, 0L);

   private static final Recordings RECORDINGS = new Recordings();
   private static final long[] TICK_ENDS = new long[101];
   private static int tickEnds;
   private static int nextTickEnd;

   static void listen(IEventBus bus) {
      bus.addListener(ServerTelemetry::onServerTick);
      bus.addListener(ServerTelemetry::onLevelTick);
      bus.addListener(EventPriority.LOWEST, ServerTelemetry::onNotify);
      bus.addListener(ServerTelemetry::onPiston);
      bus.addListener(ServerTelemetry::onLogout);
      bus.addListener(ServerTelemetry::onStopped);
   }

   private static void onServerTick(ServerTickEvent.Post event) {
      TICK_ENDS[nextTickEnd] = System.nanoTime();
      nextTickEnd = (nextTickEnd + 1) % TICK_ENDS.length;
      if (tickEnds < TICK_ENDS.length) tickEnds++;
   }

   private static void onLevelTick(LevelTickEvent.Post event) {
      if (event.getLevel() instanceof ServerLevel level && !RECORDINGS.idle()) RECORDINGS.endTick(level);
   }

   private static void onNotify(BlockEvent.NeighborNotifyEvent event) {
      if (event.getLevel() instanceof ServerLevel level && !RECORDINGS.idle()) RECORDINGS.notified(level, event.getPos());
   }

   private static void onPiston(PistonEvent.Post event) {
      if (event.getLevel() instanceof ServerLevel level && !RECORDINGS.idle())
         RECORDINGS.piston(level, event.getPos(), event.getDirection(), event.getPistonMoveType().isExtend);
   }

   private static void onLogout(PlayerEvent.PlayerLoggedOutEvent event) {
      if (event.getEntity() instanceof ServerPlayer player) RECORDINGS.dropOwner(player.getUUID());
   }

   private static void onStopped(ServerStoppedEvent event) {
      RECORDINGS.clear();
      tickEnds = 0;
      nextTickEnd = 0;
   }

   /**
    * Runs one request on the server thread. Authorisation of remote players happens before this, in TelemetryNet.
    * player == null means the in-process host of an integrated server, who names the dimension in the request.
    */
   public static JsonObject handle(MinecraftServer server, ServerPlayer player, JsonObject request, int maxDistance) {
      if (!server.isSameThread()) throw new IllegalStateException("telemetry requests run on the server thread");
      String op = request.has("op") && request.get("op").isJsonPrimitive() ? request.get("op").getAsString() : "";
      if (op.equals("metrics")) return metrics(server);
      if (player != null) {
         return RECORDINGS.handle(op, player.getUUID(), player.level(), request, Recordings.MAX_REMOTE_EVENTS,
            player.blockPosition(), maxDistance);
      }
      Level level = op.equals("start") ? dimension(server, request) : null;
      return RECORDINGS.handle(op, HOST, level, request, Recordings.MAX_EVENTS, (BlockPos)null, 0);
   }

   private static ServerLevel dimension(MinecraftServer server, JsonObject request) {
      ServerLevel level;
      try {
         level = server.getLevel(ResourceKey.create(Registries.DIMENSION, Identifier.parse(request.get("dimension").getAsString())));
      } catch (RuntimeException e) {
         throw new TelemetryException("dimension must be a dimension id");
      }
      if (level == null) throw new TelemetryException("that dimension does not exist on the server");
      return level;
   }

   public static JsonObject metrics(MinecraftServer server) {
      var out = new JsonObject();
      out.add("tick", tick(server));
      var dimensions = new JsonArray();
      for (ServerLevel level : server.getAllLevels()) dimensions.add(dimension(level));
      out.add("dimensions", dimensions);
      return out;
   }

   private static JsonObject tick(MinecraftServer server) {
      var out = new JsonObject();
      var rate = server.tickRateManager();
      out.addProperty("target_tps", round(rate.tickrate()));
      out.addProperty("frozen", rate.isFrozen());
      out.addProperty("sprinting", rate.isSprinting());
      out.addProperty("paused", server.isPaused());
      out.addProperty("tick_count", server.getTickCount());
      if (tickEnds >= 2) {
         long newest = TICK_ENDS[(nextTickEnd + TICK_ENDS.length - 1) % TICK_ENDS.length];
         long oldest = TICK_ENDS[(nextTickEnd + TICK_ENDS.length - tickEnds) % TICK_ENDS.length];
         double seconds = (newest - oldest) / 1e9;
         if (seconds > 0) {
            out.addProperty("tps_measured", round((tickEnds - 1) / seconds));
            out.addProperty("tps_window_ticks", tickEnds - 1);
            out.addProperty("tps_window_s", round(seconds));
         }
         out.addProperty("seconds_since_last_tick", round((System.nanoTime() - newest) / 1e9));
      }
      long[] all = server.getTickTimesNanos();
      int samples = Math.min(server.getTickCount(), all.length);
      if (samples > 0) {
         // The history is a ring indexed by tick count; until it has wrapped, only the written slots count.
         long[] times = samples == all.length ? all.clone() : written(all, server.getTickCount(), samples);
         Arrays.sort(times);
         var mspt = new JsonObject();
         mspt.addProperty("avg", ms(Arrays.stream(times).average().orElse(0)));
         mspt.addProperty("p50", ms(times[(samples - 1) / 2]));
         mspt.addProperty("p95", ms(times[(int)Math.ceil(samples * 0.95) - 1]));
         mspt.addProperty("max", ms(times[samples - 1]));
         mspt.addProperty("samples", samples);
         out.add("mspt", mspt);
      }
      return out;
   }

   private static long[] written(long[] ring, int tickCount, int samples) {
      long[] out = new long[samples];
      for (int i = 0; i < samples; i++) out[i] = ring[Math.floorMod(tickCount - i, ring.length)];
      return out;
   }

   private static JsonObject dimension(ServerLevel level) {
      var out = new JsonObject();
      out.addProperty("id", level.dimension().identifier().toString());
      out.addProperty("players", level.players().size());
      var chunks = new JsonObject();
      var source = level.getChunkSource();
      chunks.addProperty("loaded", source.getLoadedChunksCount());
      int[] ticking = {0};
      source.chunkMap.forEachBlockTickingChunk(chunk -> ticking[0]++);
      chunks.addProperty("block_ticking", ticking[0]);
      chunks.addProperty("forced", level.getForceLoadedChunks().size());
      out.add("chunks", chunks);
      var queues = new JsonObject();
      queues.addProperty("block_ticks", level.getBlockTicks().count());
      queues.addProperty("fluid_ticks", level.getFluidTicks().count());
      Integer events = blockEvents(level);
      if (events != null) queues.addProperty("block_events", events);
      else queues.addProperty("block_events_unsupported", "ServerLevel.blockEvents is not readable in this build");
      out.add("tick_queues", queues);
      out.add("mob_spawning", spawning(level));
      return out;
   }

   private static Integer blockEvents(ServerLevel level) {
      try {
         Field field = ServerLevel.class.getDeclaredField("blockEvents");
         field.setAccessible(true);
         return field.get(level) instanceof Collection<?> queue ? queue.size() : null;
      } catch (ReflectiveOperationException | RuntimeException e) {
         LogUtils.getLogger().debug("blockEvents queue is not readable", e);
         return null;
      }
   }

   private static JsonObject spawning(ServerLevel level) {
      var out = new JsonObject();
      out.addProperty("spawn_mobs_gamerule", level.getGameRules().get(GameRules.SPAWN_MOBS));
      var state = level.getChunkSource().getLastSpawnState();
      if (state == null) {
         out.addProperty("supported", false);
         out.addProperty("reason", "this dimension has not computed a natural spawn state yet");
         return out;
      }
      out.addProperty("supported", true);
      int chunks = state.getSpawnableChunkCount();
      out.addProperty("spawnable_chunks", chunks);
      var categories = new JsonObject();
      var counts = state.getMobCategoryCounts();
      for (MobCategory category : MobCategory.values()) {
         if (category.getMaxInstancesPerChunk() < 0) continue;
         var row = new JsonObject();
         row.addProperty("count", counts.getInt(category));
         // Same formula as NaturalSpawner.SpawnState.canSpawnForCategoryGlobal (17 * 17 = 289).
         row.addProperty("global_cap", category.getMaxInstancesPerChunk() * chunks / 289);
         row.addProperty("per_chunk_base", category.getMaxInstancesPerChunk());
         categories.add(category.getName(), row);
      }
      out.add("categories", categories);
      return out;
   }

   private static double ms(double nanos) {
      return round(nanos / 1e6);
   }

   private static double round(double value) {
      return Math.round(value * 100) / 100.0;
   }
}
