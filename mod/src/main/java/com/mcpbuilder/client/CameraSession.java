package com.mcpbuilder.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mcpbuilder.McpBuilder;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.world.Describe;
import com.mojang.blaze3d.platform.NativeImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import net.minecraft.client.CameraType;
import net.minecraft.client.ClientClockManager;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.world.clock.ClockNetworkState;
import net.minecraft.world.clock.WorldClock;
import net.minecraft.world.clock.WorldClocks;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Marker;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.InputEvent;
import net.neoforged.neoforge.client.event.RenderFrameEvent;
import net.neoforged.neoforge.client.event.RenderLevelStageEvent;
import net.neoforged.neoforge.client.event.ViewportEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.common.NeoForge;

/**
 * Takes a series of pictures from a camera that exists only in this client. The view is attached to a marker
 * entity that is never added to the world, so the player is not moved and nothing is sent to the server.
 *
 * <p>One session at a time. Every way out (last picture, error, damage, disconnect, deadline, a caller that
 * stopped waiting) goes through {@link #finish}, which gives back the camera, the perspective and the client
 * clock. All state is touched on the client thread only.
 */
public final class CameraSession {
   /**
    * @param candidates camera positions in order of preference; the first usable one is taken
    * @param lookAt     point to face, or null to use yaw and pitch
    * @param target     what counts as "the subject" for the line of sight test, or null for no test
    * @param time       client-only time of day 0..23999, or null for the real time
    */
   public record Shot(String label, List<Vec3> candidates, Vec3 lookAt, float yaw, float pitch, AABB target,
                      boolean eyeLevel, boolean requireClear, Float fov, Integer time, int waitTicks) {
   }

   public record Picture(byte[] png) {
   }

   public record Result(JsonObject meta, List<Picture> pictures) {
   }

   static final double EYE_HEIGHT = 1.62;
   private static final int MIN_FRAMES = 3;
   private static final int MAX_COMPILE_TICKS = 100;
   private static final int MAX_CORRECTIONS = 30;
   private static final double POSITION_TOLERANCE = 0.03;

   private static boolean installed;
   /** Client thread only. */
   private static CameraSession active;
   /** The last marker we attached the view to, so a view left on it can always be taken back. */
   private static Marker lastMarker;

   private final List<Shot> shots;
   private final int maxWidth;
   private final long deadlineNanos;
   private final CompletableFuture<Result> future = new CompletableFuture<>();
   private final JsonArray report = new JsonArray();
   private final List<Picture> pictures = new ArrayList<>();

   private Minecraft mc;
   private ClientLevel level;
   private LocalPlayer player;
   private Marker marker;
   private CameraType previousType;
   private Vec3 startPos;
   private float startHealth;
   private boolean finished;

   private int index;
   private boolean reading;
   private Shot shot;
   private Vec3 eye;
   private JsonObject row;
   private JsonArray warnings;
   private int ticksLeft;
   private int compileTicks;
   private int frames;
   private int corrections;

   private ClientClockManager clocks;
   private Holder<WorldClock> clock;
   private long clockTarget;
   private long realTotal;
   private float realPartial;
   private float realRate;
   private long realGameTime;

   public CameraSession(List<Shot> shots, int maxWidth, long timeoutMillis) {
      this.shots = List.copyOf(shots);
      this.maxWidth = maxWidth;
      this.deadlineNanos = System.nanoTime() + timeoutMillis * 1_000_000L;
   }

   public static synchronized void install() {
      if (installed) {
         return;
      }

      installed = true;
      NeoForge.EVENT_BUS.addListener(ClientTickEvent.Post.class, CameraSession::onTick);
      NeoForge.EVENT_BUS.addListener(RenderFrameEvent.Pre.class, CameraSession::onFrame);
      NeoForge.EVENT_BUS.addListener(RenderLevelStageEvent.AfterLevel.class, CameraSession::onAfterLevel);
      NeoForge.EVENT_BUS.addListener(ViewportEvent.ComputeFov.class, CameraSession::onFov);
      NeoForge.EVENT_BUS.addListener(InputEvent.InteractionKeyMappingTriggered.class, CameraSession::onInteraction);
      NeoForge.EVENT_BUS.addListener(ClientPlayerNetworkEvent.LoggingOut.class, CameraSession::onLogout);
   }

   public CompletableFuture<Result> future() {
      return this.future;
   }

   /** Client thread. Throws, having changed nothing, when a session cannot begin. */
   public void start(Minecraft mc) {
      if (this.future.isDone() || this.finished) {
         throw new ToolException("This camera session was cancelled before it started.");
      }

      if (active != null) {
         throw new ToolException("Another camera capture is running. Wait for it to finish.");
      }

      if (mc.player == null || mc.level == null) {
         throw new ToolException("The player is not in a world. Join a world or server first.");
      }

      if (mc.player.isDeadOrDying()) {
         throw new ToolException("The player is dead. No picture was taken.");
      }

      if (mc.getCameraEntity() != mc.player) {
         throw new ToolException("The view is already attached to something other than the player (spectating, or another screenshot). No picture was taken.");
      }

      this.mc = mc;
      this.level = mc.level;
      this.player = mc.player;
      this.startPos = this.player.position();
      this.startHealth = this.player.getHealth();
      this.previousType = mc.options.getCameraType();
      this.marker = new Marker(EntityTypes.MARKER, this.level);
      lastMarker = this.marker;
      active = this;
      try {
         this.beginShot();
      } catch (Throwable t) {
         this.finish("internal error: " + t);
      }
   }

   /** Any thread. Ends the session if it is still running and gives everything back. */
   public void abort(Minecraft mc, String reason) {
      mc.execute(() -> {
         if (active == this) {
            this.finish(reason);
         } else if (!this.finished) {
            this.finished = true;
            this.future.completeExceptionally(new ToolException(reason));
         }
      });
   }

   private void beginShot() {
      // Shots that cannot be taken are recorded and passed over without waiting.
      while (this.index < this.shots.size()) {
         this.shot = this.shots.get(this.index);
         this.row = new JsonObject();
         this.warnings = new JsonArray();
         this.row.addProperty("label", this.shot.label());
         this.report.add(this.row);
         Choice choice = this.choose(this.shot);
         if (choice.pos == null) {
            this.row.addProperty("status", "skipped");
            this.row.addProperty("reason", choice.problem);
            this.index++;
            continue;
         }

         if (choice.problem != null) {
            this.warnings.add(choice.problem);
         }

         this.row.addProperty("candidate", choice.index);
         this.eye = choice.pos;
         float yaw = this.shot.yaw();
         float pitch = this.shot.pitch();
         if (this.shot.lookAt() != null) {
            float[] angles = FreeCamera.lookAt(this.eye, this.shot.lookAt());
            yaw = angles[0];
            pitch = angles[1];
         }

         this.row.addProperty("yaw", Math.round(yaw * 10.0F) / 10.0);
         this.row.addProperty("pitch", Math.round(pitch * 10.0F) / 10.0);
         this.moveMarker(this.eye);
         this.marker.setYRot(yaw);
         this.marker.setXRot(pitch);
         this.marker.yRotO = yaw;
         this.marker.xRotO = pitch;
         this.setTime(this.shot.time());
         this.mc.options.setCameraType(CameraType.FIRST_PERSON);
         if (this.mc.getCameraEntity() != this.marker) {
            this.mc.setCameraEntity(this.marker);
         }

         this.ticksLeft = this.shot.waitTicks();
         this.compileTicks = 0;
         this.frames = 0;
         this.corrections = 0;
         this.reading = false;
         return;
      }

      this.finish(null);
   }

   private void moveMarker(Vec3 to) {
      this.marker.setPos(to.x, to.y, to.z);
      this.marker.xo = this.marker.xOld = to.x;
      this.marker.yo = this.marker.yOld = to.y;
      this.marker.zo = this.marker.zOld = to.z;
   }

   private record Choice(Vec3 pos, int index, String problem) {
   }

   private Choice choose(Shot s) {
      Choice occluded = null;
      Choice buried = null;
      String problem = "camera position is in an unloaded chunk or outside the world height";
      List<Vec3> list = s.candidates();
      for (int i = 0; i < list.size(); i++) {
         Vec3 c = list.get(i);
         if (!this.loaded(c)) {
            continue;
         }

         if (s.eyeLevel()) {
            Vec3 standing = this.standingEye(c);
            if (standing == null) {
               problem = "no floor within 48 blocks below the camera position (eye_level)";
               continue;
            }

            c = standing;
            if (!this.loaded(c)) {
               continue;
            }
         }

         if (this.insideBlock(c)) {
            if (buried == null) {
               buried = new Choice(c, i, "camera_inside_block");
            }
         } else if (!this.seesTarget(c, s)) {
            if (occluded == null) {
               occluded = new Choice(c, i, "target_occluded");
            }
         } else {
            return new Choice(c, i, null);
         }
      }

      if (s.requireClear()) {
         return new Choice(null, -1, occluded != null || buried != null ? "no candidate position has a clear view of the target" : problem);
      }

      if (occluded != null) {
         return occluded;
      }

      return buried != null ? buried : new Choice(null, -1, problem);
   }

   private boolean loaded(Vec3 p) {
      BlockPos b = BlockPos.containing(p);
      return this.level.isInWorldBounds(b) && this.level.getChunkSource().getChunk(b.getX() >> 4, b.getZ() >> 4, ChunkStatus.FULL, false) != null;
   }

   private Vec3 standingEye(Vec3 from) {
      BlockHitResult hit = this.level.clip(new ClipContext(from, from.add(0, -48, 0), ClipContext.Block.COLLIDER, ClipContext.Fluid.ANY, this.player));
      if (hit.getType() != HitResult.Type.BLOCK || hit.isInside()) {
         return null;
      }

      return new Vec3(from.x, hit.getLocation().y + EYE_HEIGHT, from.z);
   }

   private boolean insideBlock(Vec3 p) {
      BlockPos b = BlockPos.containing(p);
      for (AABB box : this.level.getBlockState(b).getCollisionShape(this.level, b).toAabbs()) {
         if (box.move(b).inflate(0.05).contains(p)) {
            return true;
         }
      }

      return false;
   }

   private boolean seesTarget(Vec3 from, Shot s) {
      if (s.target() == null || s.lookAt() == null || s.target().contains(from)) {
         return true;
      }

      BlockHitResult hit = this.level.clip(new ClipContext(from, s.lookAt(), ClipContext.Block.VISUAL, ClipContext.Fluid.NONE, this.player));
      return hit.getType() == HitResult.Type.MISS || s.target().contains(hit.getLocation());
   }

   private void setTime(Integer time) {
      if (time == null) {
         this.restoreClock();
         return;
      }

      Holder<WorldClock> own = this.level.dimensionType().defaultClock().orElse(null);
      if (own == null || !own.is(WorldClocks.OVERWORLD)) {
         this.warnings.add("time_unsupported_in_dimension");
         this.restoreClock();
         return;
      }

      if (this.clocks == null) {
         this.clocks = this.level.clockManager();
         this.clock = own;
         this.rememberRealClock();
      }

      this.clockTarget = Math.floorDiv(this.realTotal, 24000L) * 24000L + time;
      this.applyClock();
      this.row.addProperty("time", time);
      if (this.level.isRaining()) {
         this.warnings.add("weather_active");
      }
   }

   private void rememberRealClock() {
      ClientClockManager.ClientClockInstance now = this.clocks.getInstance(this.clock);
      this.realTotal = now.totalTicks();
      this.realPartial = now.partialTick();
      this.realRate = now.rate();
      this.realGameTime = this.level.getGameTime();
   }

   private void applyClock() {
      this.clocks.handleUpdates(this.level.getGameTime(), Map.of(this.clock, new ClockNetworkState(this.clockTarget, 0.0F, 0.0F)));
      this.level.environmentAttributes().invalidateTickCache();
   }

   /** A time packet from the server replaces our override: keep its values as the real ones and override again. */
   private void holdClock() {
      if (this.clocks == null) {
         return;
      }

      ClientClockManager.ClientClockInstance now = this.clocks.getInstance(this.clock);
      if (now.totalTicks() != this.clockTarget || now.rate() != 0.0F || now.partialTick() != 0.0F) {
         this.rememberRealClock();
         this.applyClock();
      }
   }

   private void restoreClock() {
      if (this.clocks == null) {
         return;
      }

      ClientClockManager manager = this.clocks;
      Holder<WorldClock> which = this.clock;
      ClientClockManager.ClientClockInstance now = manager.getInstance(which);
      // Untouched since our last write: run the remembered clock forward. Otherwise the server has spoken.
      boolean ours = now.totalTicks() == this.clockTarget && now.rate() == 0.0F && now.partialTick() == 0.0F;
      this.clocks = null;
      this.clock = null;
      if (!ours) {
         return;
      }

      ClientLevel current = this.mc.level != null ? this.mc.level : this.level;
      long gameTime = current.getGameTime();
      double run = this.realPartial + Math.max(0L, gameTime - this.realGameTime) * (double)this.realRate;
      long whole = (long)Math.floor(run);
      manager.handleUpdates(gameTime, Map.of(which, new ClockNetworkState(this.realTotal + whole, (float)(run - whole), this.realRate)));
      current.environmentAttributes().invalidateTickCache();
   }

   private String unsafe() {
      if (this.mc.player == null || this.mc.level == null) {
         return "left the world";
      }

      if (this.mc.level != this.level || this.mc.player != this.player) {
         return "the world, dimension or player changed";
      }

      if (this.player.isDeadOrDying()) {
         return "the player died";
      }

      if (this.player.getHealth() < this.startHealth - 0.01F) {
         return "the player took damage";
      }

      if (this.mc.getCameraEntity() != this.marker) {
         return "something else took over the camera";
      }

      if (System.nanoTime() > this.deadlineNanos) {
         return "the capture ran out of time (is the game window minimised?)";
      }

      return null;
   }

   private static void onTick(ClientTickEvent.Post event) {
      CameraSession s = active;
      if (s == null) {
         reclaimOrphan();
         return;
      }

      try {
         String reason = s.unsafe();
         if (reason != null) {
            s.finish(reason);
            return;
         }

         // Gaining health between pictures must not hide damage taken later.
         s.startHealth = Math.max(s.startHealth, s.player.getHealth());
         s.holdClock();
         if (s.ticksLeft > 0) {
            s.ticksLeft--;
         } else if (!s.reading) {
            s.compileTicks++;
         }
      } catch (Throwable t) {
         s.finish("internal error: " + t);
      }
   }

   /** Belt and braces: whatever happened, the view never stays on one of our markers without a session. */
   private static void reclaimOrphan() {
      Marker stale = lastMarker;
      if (stale == null) {
         return;
      }

      Minecraft mc = Minecraft.getInstance();
      if (mc.getCameraEntity() == stale) {
         if (mc.player == null) {
            return;
         }

         mc.setCameraEntity(mc.player);
      }

      // The marker is discarded, so nothing attaches to it again. Forget it, and the level it points to.
      lastMarker = null;
   }

   private static void onFrame(RenderFrameEvent.Pre event) {
      CameraSession s = active;
      if (s == null) {
         return;
      }

      try {
         String reason = s.unsafe();
         if (reason != null) {
            s.finish(reason);
            return;
         }

         if (s.mc.options.getCameraType() != CameraType.FIRST_PERSON) {
            s.mc.options.setCameraType(CameraType.FIRST_PERSON);
         }

         s.holdClock();
      } catch (Throwable t) {
         s.finish("internal error: " + t);
      }
   }

   private static void onFov(ViewportEvent.ComputeFov event) {
      CameraSession s = active;
      if (s != null && s.shot != null && s.shot.fov() != null && s.mc.getCameraEntity() == s.marker) {
         event.setFOV(s.shot.fov());
      }
   }

   /** While the view is away the crosshair is away too, so a click would hit whatever the camera faces. */
   private static void onInteraction(InputEvent.InteractionKeyMappingTriggered event) {
      if (active != null) {
         event.setSwingHand(false);
         event.setCanceled(true);
      }
   }

   private static void onLogout(ClientPlayerNetworkEvent.LoggingOut event) {
      CameraSession s = active;
      if (s != null) {
         s.finish("left the world");
      }
   }

   /** The camera is away from the player to take pictures. */
   static boolean running() {
      return active != null;
   }

   private static void onAfterLevel(RenderLevelStageEvent.AfterLevel event) {
      CameraSession s = active;
      if (s == null || s.reading) {
         return;
      }

      try {
         s.frame();
      } catch (Throwable t) {
         s.finish("internal error: " + t);
      }
   }

   private void frame() {
      if (this.ticksLeft > 0 || ++this.frames < MIN_FRAMES) {
         return;
      }

      boolean compiled = this.mc.levelRenderer.hasRenderedAllSections();
      if (!compiled && this.compileTicks < MAX_COMPILE_TICKS) {
         return;
      }

      // The camera eases its eye height from the player's to the marker's, and not at all while the game is
      // paused. Measure where it really is and shift the marker until it is where it was asked to be.
      Vec3 actual = this.mc.gameRenderer.mainCamera().position();
      Vec3 error = this.eye.subtract(actual);
      if (error.length() > POSITION_TOLERANCE) {
         if (this.corrections < MAX_CORRECTIONS) {
            this.corrections++;
            this.moveMarker(this.marker.position().add(error));
            this.frames = MIN_FRAMES - 2;
            return;
         }

         this.warnings.add("camera_position_off");
      }

      if (!compiled) {
         this.warnings.add("sections_still_compiling");
      }

      this.row.add("pos", Describe.vec(actual));
      if (this.shot.fov() != null) {
         this.row.addProperty("fov", this.shot.fov());
      }

      this.reading = true;
      Screenshot.takeScreenshot(this.mc.gameRenderer.mainRenderTarget(), 1, this::received);
   }

   private void received(NativeImage image) {
      byte[] png = null;
      String failure = null;
      int[] size = new int[2];
      try (NativeImage src = image) {
         png = encode(src, this.maxWidth, size);
      } catch (Throwable t) {
         failure = "could not encode the picture: " + t;
      }

      byte[] bytes = png;
      String problem = failure;
      this.mc.execute(() -> {
         if (active != this) {
            return;
         }

         if (problem != null) {
            this.row.addProperty("status", "failed");
            this.row.addProperty("reason", problem);
         } else {
            this.row.addProperty("status", "ok");
            this.row.addProperty("image", this.pictures.size());
            this.row.addProperty("width", size[0]);
            this.row.addProperty("height", size[1]);
            this.pictures.add(new Picture(bytes));
         }

         if (!this.warnings.isEmpty()) {
            this.row.add("warnings", this.warnings);
         }

         this.index++;
         try {
            this.beginShot();
         } catch (Throwable t) {
            this.finish("internal error: " + t);
         }
      });
   }

   private static byte[] encode(NativeImage src, int maxWidth, int[] size) throws IOException {
      int w = src.getWidth();
      int h = src.getHeight();
      if (w <= maxWidth) {
         size[0] = w;
         size[1] = h;
         return png(src);
      }

      size[0] = maxWidth;
      size[1] = Math.max(1, Math.round((float)h * maxWidth / w));
      try (NativeImage resized = new NativeImage(src.format(), size[0], size[1], false)) {
         src.resizeSubRectTo(0, 0, w, h, resized);
         return png(resized);
      }
   }

   private static byte[] png(NativeImage image) throws IOException {
      Path tmp = Files.createTempFile("mcpbuilder-camera-", ".png");
      try {
         image.writeToFile(tmp);
         return Files.readAllBytes(tmp);
      } finally {
         Files.deleteIfExists(tmp);
      }
   }

   /** Client thread, idempotent. */
   private void finish(String aborted) {
      if (this.finished) {
         return;
      }

      this.finished = true;
      if (active == this) {
         active = null;
      }

      JsonObject meta = new JsonObject();
      boolean restored = true;
      try {
         this.restoreClock();
      } catch (Throwable t) {
         restored = false;
         McpBuilder.LOGGER.error("Camera session could not restore the client clock", t);
      }

      try {
         this.mc.options.setCameraType(this.previousType);
         Entity now = this.mc.getCameraEntity();
         // Leave the view alone if something else owns it by now.
         if ((now == this.marker || now == null) && this.mc.player != null) {
            this.mc.setCameraEntity(this.mc.player);
         }

         // A removed marker is never accepted as "the previous camera" by another screenshot.
         this.marker.discard();
      } catch (Throwable t) {
         restored = false;
         McpBuilder.LOGGER.error("Camera session could not restore the view", t);
      }

      if (aborted != null) {
         meta.addProperty("aborted", aborted);
         if (this.row != null && !this.row.has("status")) {
            this.row.addProperty("status", "aborted");
         }
      }

      meta.addProperty("restored", restored);
      meta.addProperty("dimension", this.level.dimension().identifier().toString());
      meta.add("player_pos", Describe.vec(this.startPos));
      if (this.mc.player == this.player && this.player != null) {
         meta.addProperty("player_moved", Math.round(this.player.position().distanceTo(this.startPos) * 100.0) / 100.0);
      }

      meta.addProperty("requested", this.shots.size());
      meta.addProperty("captured", this.pictures.size());
      meta.add("shots", this.report);
      this.future.complete(new Result(meta, List.copyOf(this.pictures)));
   }
}
