package com.mcpbuilder.telemetry;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.logging.LogUtils;
import io.netty.buffer.ByteBuf;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.UUIDUtil;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;
import net.neoforged.neoforge.network.handling.IPayloadContext;
import net.neoforged.neoforge.server.permission.PermissionAPI;
import net.neoforged.neoforge.server.permission.nodes.PermissionNode;
import net.neoforged.neoforge.server.permission.nodes.PermissionTypes;

/**
 * Remote measurements ride the existing, already authenticated play connection as two optional payloads.
 * This opens no socket and needs no token. Both sides work without the other having the mod.
 */
public final class TelemetryNet {
   private TelemetryNet() {}

   static final int MAX_REQUEST_CHARS = 16_384;
   static final int MAX_RESPONSE_CHARS = 524_288;
   /** At most this many requests from one player in any one-second window. */
   static final int REQUESTS_PER_SECOND = 10;

   public record Request(UUID id, String json) implements CustomPacketPayload {
      public static final Type<Request> TYPE = new Type<>(Identifier.fromNamespaceAndPath("mcpbuilder", "telemetry_request"));
      static final StreamCodec<ByteBuf, Request> CODEC = StreamCodec.composite(
         UUIDUtil.STREAM_CODEC, Request::id, ByteBufCodecs.stringUtf8(MAX_REQUEST_CHARS), Request::json, Request::new);

      @Override
      public Type<Request> type() {
         return TYPE;
      }
   }

   public record Response(UUID id, String json) implements CustomPacketPayload {
      public static final Type<Response> TYPE = new Type<>(Identifier.fromNamespaceAndPath("mcpbuilder", "telemetry_response"));
      static final StreamCodec<ByteBuf, Response> CODEC = StreamCodec.composite(
         UUIDUtil.STREAM_CODEC, Response::id, ByteBufCodecs.stringUtf8(MAX_RESPONSE_CHARS), Response::json, Response::new);

      @Override
      public Type<Response> type() {
         return TYPE;
      }
   }

   public static final PermissionNode<Boolean> PERMISSION = new PermissionNode<>(
      "mcpbuilder", "telemetry", PermissionTypes.BOOLEAN,
      (player, uuid, context) -> player != null
         && player.permissions().hasPermission(net.minecraft.server.permissions.Permissions.COMMANDS_GAMEMASTER));

   static void register(RegisterPayloadHandlersEvent event) {
      var registrar = event.registrar("1").optional();
      registrar.playToServer(Request.TYPE, Request.CODEC, TelemetryNet::onRequest);
      registrar.playToClient(Response.TYPE, Response.CODEC, (payload, context) -> complete(payload));
   }

   // ---- client side: futures waiting for a response. No client classes are referenced here.

   private static final Map<UUID, CompletableFuture<String>> PENDING = new ConcurrentHashMap<>();

   public static CompletableFuture<String> expect(UUID id) {
      var future = new CompletableFuture<String>();
      PENDING.put(id, future);
      return future;
   }

   public static void forget(UUID id) {
      PENDING.remove(id);
   }

   private static void complete(Response response) {
      var future = PENDING.remove(response.id);
      if (future != null) future.complete(response.json);
   }

   // ---- server side

   /** Per player: {window start in nanos, requests in that window}. Server thread only. */
   private static final Map<UUID, long[]> RATE = new HashMap<>();

   private static void onRequest(Request request, IPayloadContext context) {
      if (!(context.player() instanceof ServerPlayer player)) return;
      context.reply(new Response(request.id, answer(player, request.json)));
   }

   static String answer(ServerPlayer player, String json) {
      JsonObject out;
      try {
         if (!allow(player.getUUID(), System.nanoTime())) throw new TelemetryException("rate_limited: too many telemetry requests");
         if (!TelemetryConfig.ALLOW_REMOTE.getAsBoolean())
            throw new TelemetryException("disabled: this server has allowRemote=false in mcpbuilder-telemetry-server.toml");
         if (!PermissionAPI.getPermission(player, PERMISSION))
            throw new TelemetryException("permission_denied: needs operator (gamemaster) level or the mcpbuilder.telemetry permission");
         if (json.length() > MAX_REQUEST_CHARS) throw new TelemetryException("request too large");
         JsonObject body;
         try {
            body = JsonParser.parseString(json).getAsJsonObject();
         } catch (RuntimeException e) {
            throw new TelemetryException("request is not a JSON object");
         }
         out = ServerTelemetry.handle(player.level().getServer(), player, body, TelemetryConfig.MAX_DISTANCE.getAsInt());
      } catch (TelemetryException e) {
         out = error(e.getMessage());
      } catch (RuntimeException e) {
         // Never let a measurement bug disconnect the player, and keep server internals out of the reply.
         LogUtils.getLogger().error("mcpbuilder telemetry request failed", e);
         out = error("internal error, see the server log");
      }
      String text = out.toString();
      return text.length() <= MAX_RESPONSE_CHARS ? text : error("result too large; record fewer positions or ticks").toString();
   }

   private static boolean allow(UUID player, long now) {
      if (RATE.size() > 512) RATE.values().removeIf(w -> now - w[0] > 1_000_000_000L);
      long[] window = RATE.computeIfAbsent(player, k -> new long[]{now, 0});
      if (now - window[0] > 1_000_000_000L) {
         window[0] = now;
         window[1] = 0;
      }
      return ++window[1] <= REQUESTS_PER_SECOND;
   }

   private static JsonObject error(String message) {
      var out = new JsonObject();
      out.addProperty("error", message);
      return out;
   }
}
