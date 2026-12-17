package com.mcpbuilder.tools;

import static com.mcpbuilder.tools.BuilderTools.onClient;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.mcpbuilder.client.CameraSession;
import com.mcpbuilder.mcp.Tool;
import com.mcpbuilder.mcp.ToolException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import net.minecraft.client.Minecraft;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/** The camera_session tool: pictures from client-only camera positions. */
public final class CameraTools {
   static final int MAX_SHOTS = 12;
   static final int MAX_CANDIDATES = 24;
   static final Map<String, Integer> TIMES = Map.of(
      "sunrise", 23500, "morning", 1000, "day", 6000, "noon", 6000, "sunset", 12500, "night", 15000, "midnight", 18000);

   private CameraTools() {
   }

   static void register(List<Tool> tools) {
      CameraSession.install();
      tools.add(new Tool(
         "camera_session",
         "Take up to 12 pictures of the world from client-only camera positions in one session. The player is not moved, "
            + "nothing is sent to the server, and the view, perspective and client time are given back afterwards, also on "
            + "damage, disconnect, error or timeout. Pictures hold only the world: no HUD, chat, menus or hand.",
         Schema.object()
            .prop("shots", Schema.array("1..12 shots", Schema.anyObject(
               "{label?, pos:[x,y,z] or candidates:[[x,y,z],...] (first usable one is taken), look_at:[x,y,z] or yaw+pitch, "
                  + "target:[[minX,minY,minZ],[maxX,maxY,maxZ]] (subject for the line of sight test), require_clear?, eye_level?, "
                  + "fov? (vertical degrees 10..110), time? (0..23999 or sunrise|morning|day|noon|sunset|night|midnight, client only), "
                  + "wait_ticks? (10..200, default 30)}")), true)
            .prop("max_width", Schema.integer("Resize pictures down to at most this width (128..1920, default 640)"), false)
            .build(),
         json -> capture(new Args(json))));
   }

   private static JsonElement capture(Args args) throws Exception {
      JsonArray list = args.array("shots");
      if (list.isEmpty() || list.size() > MAX_SHOTS) {
         throw new ToolException("'shots' must hold 1.." + MAX_SHOTS + " shots");
      }

      List<CameraSession.Shot> shots = new ArrayList<>();
      long timeout = 10_000L;
      for (int i = 0; i < list.size(); i++) {
         CameraSession.Shot shot = shot(list.get(i), i);
         shots.add(shot);
         // Settling ticks, up to 5 s of chunk compilation and the readback, with room for a slow client.
         timeout += shot.waitTicks() * 50L + 8_000L;
      }

      timeout = Math.min(timeout, 170_000L);
      int maxWidth = Math.max(128, Math.min(1920, args.integer("max_width", 640)));
      Minecraft mc = Minecraft.getInstance();
      CameraSession session = new CameraSession(shots, maxWidth, timeout);
      CameraSession.Result result;
      try {
         onClient(() -> {
            session.start(mc);
            return null;
         });
         result = session.future().get(timeout + 10_000L, TimeUnit.MILLISECONDS);
      } catch (TimeoutException e) {
         throw new ToolException("Minecraft did not finish the camera capture in time. The view is being restored.");
      } catch (ExecutionException e) {
         Throwable cause = e.getCause() != null ? e.getCause() : e;
         throw new ToolException(cause instanceof ToolException ? cause.getMessage() : "Camera capture failed: " + cause);
      } finally {
         // No effect on a session that ended. Ends one whose caller stopped waiting, including a start that is still queued.
         if (!session.future().isDone()) {
            session.abort(mc, "the caller stopped waiting");
         }
      }

      JsonArray content = new JsonArray();
      JsonObject text = new JsonObject();
      text.addProperty("type", "text");
      text.addProperty("text", result.meta().toString());
      content.add(text);
      for (CameraSession.Picture picture : result.pictures()) {
         JsonObject image = new JsonObject();
         image.addProperty("type", "image");
         image.addProperty("data", Base64.getEncoder().encodeToString(picture.png()));
         image.addProperty("mimeType", "image/png");
         content.add(image);
      }

      JsonObject out = new JsonObject();
      out.add("_mcp_content", content);
      return out;
   }

   static CameraSession.Shot shot(JsonElement element, int index) {
      String where = "shots[" + index + "]";
      if (!element.isJsonObject()) {
         throw new ToolException(where + " must be an object");
      }

      Args a = new Args(element.getAsJsonObject());
      if (a.has("pos") == a.has("candidates")) {
         throw new ToolException(where + ": give exactly one of pos, candidates");
      }

      List<Vec3> candidates = new ArrayList<>();
      if (a.has("pos")) {
         candidates.add(point(a.raw("pos"), where + ".pos"));
      } else {
         JsonArray points = a.array("candidates");
         if (points.isEmpty() || points.size() > MAX_CANDIDATES) {
            throw new ToolException(where + ".candidates must hold 1.." + MAX_CANDIDATES + " positions");
         }

         for (JsonElement p : points) {
            candidates.add(point(p, where + ".candidates"));
         }
      }

      boolean angled = a.has("yaw") || a.has("pitch");
      if (a.has("look_at") == angled) {
         throw new ToolException(where + ": give either look_at or yaw/pitch");
      }

      Vec3 lookAt = a.has("look_at") ? point(a.raw("look_at"), where + ".look_at") : null;
      float yaw = (float)finite(a.number("yaw", 0), where + ".yaw");
      float pitch = (float)Math.max(-90, Math.min(90, finite(a.number("pitch", 0), where + ".pitch")));
      AABB target = null;
      if (a.has("target")) {
         JsonArray box = a.array("target");
         if (box.size() != 2) {
            throw new ToolException(where + ".target must be [[minX,minY,minZ],[maxX,maxY,maxZ]]");
         }

         target = new AABB(point(box.get(0), where + ".target"), point(box.get(1), where + ".target"));
      }

      boolean requireClear = a.bool("require_clear", false);
      if (requireClear && (target == null || lookAt == null)) {
         throw new ToolException(where + ": require_clear needs look_at and target");
      }

      Float fov = null;
      if (a.has("fov")) {
         double value = finite(a.number("fov", 70), where + ".fov");
         if (value < 10 || value > 110) {
            throw new ToolException(where + ".fov must be 10..110");
         }

         fov = (float)value;
      }

      Integer time = a.has("time") ? time(a.raw("time"), where + ".time") : null;
      int wait = Math.max(10, Math.min(200, a.integer("wait_ticks", 30)));
      return new CameraSession.Shot(a.string("label", "shot " + (index + 1)), candidates, lookAt, yaw, pitch, target,
         a.bool("eye_level", false), requireClear, fov, time, wait);
   }

   static int time(JsonElement value, String what) {
      if (value.isJsonPrimitive()) {
         JsonPrimitive p = value.getAsJsonPrimitive();
         if (p.isString()) {
            Integer named = TIMES.get(p.getAsString().toLowerCase(Locale.ROOT));
            if (named != null) {
               return named;
            }
         } else if (p.isNumber()) {
            double n = p.getAsDouble();
            if (n == Math.floor(n) && n >= 0 && n <= 23999) {
               return (int)n;
            }
         }
      }

      throw new ToolException(what + " must be 0..23999 or one of sunrise, morning, day, noon, sunset, night, midnight");
   }

   private static Vec3 point(JsonElement element, String what) {
      if (!element.isJsonArray() || element.getAsJsonArray().size() != 3) {
         throw new ToolException(what + " must be [x, y, z]");
      }

      JsonArray a = element.getAsJsonArray();
      return new Vec3(finite(a.get(0).getAsDouble(), what), finite(a.get(1).getAsDouble(), what), finite(a.get(2).getAsDouble(), what));
   }

   private static double finite(double value, String what) {
      if (!Double.isFinite(value) || Math.abs(value) > 3.0E7) {
         throw new ToolException(what + " is not a usable number");
      }

      return value;
   }
}
