package com.mcpbuilder.tools;

import static com.mcpbuilder.tools.BuilderTools.level;
import static com.mcpbuilder.tools.BuilderTools.onClient;
import static com.mcpbuilder.tools.BuilderTools.self;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mcpbuilder.mcp.Tool;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.telemetry.Recordings;
import com.mcpbuilder.telemetry.ServerTelemetry;
import com.mcpbuilder.telemetry.TelemetryException;
import com.mcpbuilder.telemetry.TelemetryNet;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import net.minecraft.client.Minecraft;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.network.ClientPacketDistributor;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.event.level.PistonEvent;
import net.neoforged.neoforge.network.registration.NetworkRegistry;

/** MCP tools server_telemetry and record_redstone. The measuring itself lives in com.mcpbuilder.telemetry. */
public final class TelemetryTools {
   private TelemetryTools() {}

   private static final String INTEGRATED = "integrated", REMOTE = "remote", CLIENT = "client";
   private static final UUID CLIENT_OWNER = new UUID(0L, 1L);
   /** Client thread only. */
   private static final Recordings CLIENT_RECORDINGS = new Recordings();
   private static boolean listening;

   public static synchronized void register(List<Tool> tools) {
      if (!listening) {
         listening = true;
         NeoForge.EVENT_BUS.addListener(TelemetryTools::onTick);
         NeoForge.EVENT_BUS.addListener(EventPriority.LOWEST, TelemetryTools::onNotify);
         NeoForge.EVENT_BUS.addListener(TelemetryTools::onPiston);
         NeoForge.EVENT_BUS.addListener(TelemetryTools::onLogout);
      }
      tools.add(new Tool("server_telemetry",
         "TPS, MSPT, loaded chunks, tick queues and natural spawn caps measured on the server. Singleplayer host: in-process."
            + " Multiplayer: needs this mod on a NeoForge server with allowRemote=true and operator permission.",
         Schema.object().build(),
         json -> serverTelemetry()));
      tools.add(new Tool("record_redstone",
         "Record block state, signal and piston changes at up to 64 positions, per tick. Start with positions (+ticks, source);"
            + " poll or fetch with recording_id; cancel with recording_id + cancel. wait_seconds=0 returns at once so the circuit can be triggered.",
         Schema.object()
            .prop("positions", Schema.array("1..64 world positions", Schema.xyz("World block position")), false)
            .prop("ticks", Schema.integer("Game ticks to record, 1..1200 (default 100)"), false)
            .prop("source", Schema.enumOf("auto (default): server if available, else client samples", "auto", "server", "client"), false)
            .prop("wait_seconds", Schema.number("How long this call waits for the result, 0..45 (default 15)"), false)
            .prop("recording_id", Schema.string("Id returned by an earlier call"), false)
            .prop("cancel", Schema.bool("With recording_id: stop now and return what was seen"), false)
            .build(),
         TelemetryTools::record));
   }

   private static void onTick(ClientTickEvent.Post event) {
      if (CLIENT_RECORDINGS.idle()) return;
      var mc = Minecraft.getInstance();
      if (mc.level == null) CLIENT_RECORDINGS.stopAll("the client left the world");
      else if (!mc.isPaused()) CLIENT_RECORDINGS.endTick(mc.level);
   }

   // Both events also fire for the integrated server on its own thread, hence the side check first.
   private static void onNotify(BlockEvent.NeighborNotifyEvent event) {
      if (event.getLevel() instanceof net.minecraft.client.multiplayer.ClientLevel world && !CLIENT_RECORDINGS.idle())
         CLIENT_RECORDINGS.notified(world, event.getPos());
   }

   private static void onPiston(PistonEvent.Post event) {
      if (event.getLevel() instanceof net.minecraft.client.multiplayer.ClientLevel world && !CLIENT_RECORDINGS.idle())
         CLIENT_RECORDINGS.piston(world, event.getPos(), event.getDirection(), event.getPistonMoveType().isExtend);
   }

   private static void onLogout(ClientPlayerNetworkEvent.LoggingOut event) {
      CLIENT_RECORDINGS.stopAll("the client left the world");
   }

   private static JsonElement serverTelemetry() throws Exception {
      String source = serverSource();
      if (source == null) throw new ToolException(noServer());
      var request = new JsonObject();
      request.addProperty("op", "metrics");
      JsonObject out = call(source, request);
      out.addProperty("source", source);
      return out;
   }

   private static String serverSource() throws Exception {
      return onClient(() -> {
         self();
         var mc = Minecraft.getInstance();
         if (mc.getSingleplayerServer() != null) return INTEGRATED;
         var connection = mc.getConnection();
         return connection != null && NetworkRegistry.hasChannel(connection, TelemetryNet.Request.TYPE.id()) ? REMOTE : null;
      });
   }

   private static String noServer() {
      return "unavailable: this server does not offer mcpbuilder telemetry (it needs NeoForge with this mod installed)."
         + " TPS, MSPT, chunk counts, tick queues and spawn caps cannot be measured from the client.";
   }

   /** Sends one op to a source and returns its answer. Refusals become ToolExceptions. Not on the client thread. */
   private static JsonObject call(String source, JsonObject request) throws Exception {
      try {
         return switch (source) {
            case CLIENT -> onClient(() -> {
               var op = request.get("op").getAsString();
               return CLIENT_RECORDINGS.handle(op, CLIENT_OWNER, op.equals("start") ? level() : null, request,
                  Recordings.MAX_EVENTS, null, 0);
            });
            case INTEGRATED -> integrated(request);
            default -> remote(request);
         };
      } catch (TelemetryException e) {
         throw new ToolException(e.getMessage());
      } catch (ExecutionException e) {
         if (e.getCause() instanceof TelemetryException refusal) throw new ToolException(refusal.getMessage());
         throw e;
      }
   }

   private static JsonObject integrated(JsonObject request) throws Exception {
      record Target(net.minecraft.client.server.IntegratedServer server, String dimension) {}
      Target target = onClient(() -> {
         var server = Minecraft.getInstance().getSingleplayerServer();
         if (server == null) throw new ToolException("The integrated server is no longer running");
         return new Target(server, level().dimension().identifier().toString());
      });
      JsonObject body = request.deepCopy();
      body.addProperty("dimension", target.dimension);
      try {
         return target.server.submit(() -> ServerTelemetry.handle(target.server, null, body, 0)).get(10, TimeUnit.SECONDS);
      } catch (TimeoutException e) {
         throw new ToolException("The integrated server did not answer within 10s");
      }
   }

   private static JsonObject remote(JsonObject request) throws Exception {
      UUID id = UUID.randomUUID();
      var future = TelemetryNet.expect(id);
      try {
         onClient(() -> {
            ClientPacketDistributor.sendToServer(new TelemetryNet.Request(id, request.toString()));
            return true;
         });
         JsonObject out = JsonParser.parseString(future.get(10, TimeUnit.SECONDS)).getAsJsonObject();
         if (out.has("error")) throw new ToolException(out.get("error").getAsString());
         return out;
      } catch (TimeoutException e) {
         throw new ToolException("The server did not answer the telemetry request within 10s");
      } finally {
         TelemetryNet.forget(id);
      }
   }

   private static JsonElement record(JsonObject json) throws Exception {
      var args = new Args(json);
      double wait = args.number("wait_seconds", 15);
      if (!(wait >= 0 && wait <= 45)) throw new ToolException("wait_seconds must be 0..45");
      long deadline = System.nanoTime() + (long)(wait * 1e9);
      if (args.has("recording_id")) {
         if (args.has("positions")) throw new ToolException("Pass positions to start or recording_id to continue, not both");
         String handle = args.string("recording_id");
         int colon = handle.indexOf(':');
         String source = colon < 0 ? "" : handle.substring(0, colon);
         if (!List.of(INTEGRATED, REMOTE, CLIENT).contains(source)) throw new ToolException("recording_id must be a recording id returned by this tool");
         String id = handle.substring(colon + 1);
         return args.bool("cancel", false) ? tagged(call(source, op("cancel", id)), source, handle) : await(source, id, deadline);
      }
      if (args.bool("cancel", false)) throw new ToolException("cancel needs a recording_id");
      String wanted = args.string("source", "auto");
      if (!List.of("auto", "server", CLIENT).contains(wanted)) throw new ToolException("source must be auto, server or client");
      var request = new JsonObject();
      request.addProperty("op", "start");
      request.add("positions", args.raw("positions"));
      if (args.has("ticks")) request.add("ticks", args.raw("ticks"));

      String source = wanted.equals(CLIENT) ? null : serverSource();
      if (source == null && wanted.equals("server")) throw new ToolException(noServer());
      String fallback = source == null && wanted.equals("auto") ? noServer() : null;
      JsonObject started = null;
      if (source != null) {
         try {
            started = call(source, request);
         } catch (ToolException e) {
            // Only a remote refusal to serve us at all justifies weaker client samples; other errors are the caller's.
            String message = String.valueOf(e.getMessage());
            boolean refused = source.equals(REMOTE) && (message.startsWith("disabled:") || message.startsWith("permission_denied:"));
            if (!refused || !wanted.equals("auto")) throw e;
            fallback = message;
            source = null;
         }
      }
      if (source == null) {
         source = CLIENT;
         started = call(source, request);
      }
      String id = started.get("recording_id").getAsString();
      JsonObject out = wait > 0 ? await(source, id, deadline) : tagged(started, source, source + ":" + id);
      if (fallback != null) out.addProperty("fallback_reason", fallback);
      return out;
   }

   private static JsonObject await(String source, String id, long deadline) throws Exception {
      long pause = source.equals(REMOTE) ? 500 : 100;
      while (true) {
         JsonObject out = call(source, op("read", id));
         long left = deadline - System.nanoTime();
         if (!out.get("status").getAsString().equals("running") || left <= 0) return tagged(out, source, source + ":" + id);
         Thread.sleep(Math.max(1, Math.min(pause, left / 1_000_000)));
      }
   }

   private static JsonObject op(String op, String id) {
      var request = new JsonObject();
      request.addProperty("op", op);
      request.addProperty("recording_id", id);
      return request;
   }

   private static JsonObject tagged(JsonObject out, String source, String handle) {
      out.addProperty("source", source);
      out.addProperty("recording_id", handle);
      return out;
   }
}
