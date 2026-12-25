package com.mcpbuilder.client;

import com.mcpbuilder.Config;
import com.mcpbuilder.live.Box;
import net.minecraft.client.Minecraft;
import net.minecraft.gizmos.GizmoStyle;
import net.minecraft.gizmos.Gizmos;
import net.minecraft.world.phys.AABB;
import net.neoforged.neoforge.client.event.RenderFrameEvent;

/**
 * The outline of what is planned or being built, drawn as real lines, so it looks the same at any size and distance.
 * Only this client draws it, and never into a picture the agent takes.
 */
public final class PreviewFrame {
   private static final int PLANNED = 0xFF4FC3F7;
   private static final int BUILDING = 0xFFFFB300;
   private static final float WIDTH = 2.5F;
   /** Just outside the blocks, so that the line does not flicker in their faces. */
   private static final double MARGIN = 0.02;
   private static Box planned;
   private static Object plannedIn;
   private static long plannedUntil;
   private static BuildQueue.Job hidden;

   private PreviewFrame() {
   }

   /** Shows the area of a dry run for a while; a newer one replaces it. */
   public static void showPlanned(Box box) {
      planned = box;
      plannedIn = Minecraft.getInstance().level;
      plannedUntil = System.currentTimeMillis() + Config.PREVIEW_SECONDS.getAsInt() * 1000L;
   }

   /** @return whether a frame was there */
   public static boolean clear() {
      BuildQueue.Job job = BuildQueue.running();
      boolean shown = planned != null || job != null && job.box != null && job != hidden;
      planned = null;
      hidden = job;
      return shown;
   }

   static void onFrame(RenderFrameEvent.Pre event) {
      Minecraft mc = Minecraft.getInstance();
      if (hidden != null && hidden != BuildQueue.running()) {
         hidden = null; // it ended, and would keep its world in memory
      }

      if (mc.level == null) {
         planned = null;
         hidden = null;
         return;
      }

      if (planned != null && (plannedIn != mc.level || System.currentTimeMillis() > plannedUntil)) {
         planned = null;
      }

      if (!Config.PREVIEW.getAsBoolean() || CleanCapture.armed() || CameraSession.running()) {
         return;
      }

      BuildQueue.Job job = BuildQueue.running();
      if (job != null && job.box != null && job != hidden && job.level == mc.level) {
         // The build has begun; its own frame takes the place of the plan's.
         if (job.box.equals(planned)) {
            planned = null;
         }

         draw(job.box, BUILDING);
      }

      if (planned != null) {
         draw(planned, PLANNED);
      }
   }

   private static void draw(Box b, int color) {
      AABB box = new AABB(b.minX(), b.minY(), b.minZ(), b.maxX() + 1, b.maxY() + 1, b.maxZ() + 1).inflate(MARGIN);
      Gizmos.cuboid(box, GizmoStyle.stroke(color, WIDTH));
      // Once more, faint, through walls and hills: otherwise a frame in the ground could not be found.
      Gizmos.cuboid(box, GizmoStyle.stroke(color & 0x00FFFFFF | 0x50000000, WIDTH)).setAlwaysOnTop();
   }
}
