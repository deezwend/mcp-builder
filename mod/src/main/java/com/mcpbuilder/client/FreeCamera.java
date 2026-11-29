package com.mcpbuilder.client;

import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Marker;
import net.minecraft.world.phys.Vec3;

/**
 * Looks at the world from any point for a screenshot. The view is attached to a marker that exists only
 * in this client: the player does not move and nothing is sent to the server. While the view is away the
 * player cannot be steered, so it is given back right after the picture. Client thread only.
 */
public final class FreeCamera {
   private final Entity previousEntity;
   private final CameraType previousType;
   private final boolean hidHud;

   private FreeCamera(Entity previousEntity, CameraType previousType, boolean hidHud) {
      this.previousEntity = previousEntity;
      this.previousType = previousType;
      this.hidHud = hidHud;
   }

   public static FreeCamera place(Minecraft mc, ClientLevel level, Vec3 eye, float yaw, float pitch) {
      Marker marker = new Marker(EntityTypes.MARKER, level);
      marker.setPos(eye.x, eye.y, eye.z);
      marker.setYRot(yaw);
      marker.setXRot(pitch);
      marker.yRotO = yaw;
      marker.xRotO = pitch;
      marker.xo = marker.xOld = eye.x;
      marker.yo = marker.yOld = eye.y;
      marker.zo = marker.zOld = eye.z;

      boolean hideHud = !mc.gui.hud.isHidden();
      FreeCamera camera = new FreeCamera(mc.getCameraEntity(), mc.options.getCameraType(), hideHud);
      if (hideHud) {
         mc.gui.hud.toggle(); // also removes the hand from the picture
      }

      mc.options.setCameraType(CameraType.FIRST_PERSON);
      mc.setCameraEntity(marker);
      return camera;
   }

   /** Gives the view back. Safe to call after leaving the world. */
   public void restore(Minecraft mc) {
      if (this.hidHud && mc.gui.hud.isHidden()) {
         mc.gui.hud.toggle();
      }

      mc.options.setCameraType(this.previousType);
      Entity back = this.previousEntity != null && !this.previousEntity.isRemoved() ? this.previousEntity : mc.player;
      if (back != null) {
         mc.setCameraEntity(back);
      }
   }

   /** Minecraft angles from a point towards a target: yaw 0 faces south, 90 west; positive pitch looks down. */
   public static float[] lookAt(Vec3 eye, Vec3 target) {
      double dx = target.x - eye.x;
      double dy = target.y - eye.y;
      double dz = target.z - eye.z;
      float yaw = (float)Math.toDegrees(Math.atan2(-dx, dz));
      float pitch = (float)(-Math.toDegrees(Math.atan2(dy, Math.sqrt(dx * dx + dz * dz))));
      return new float[]{yaw, pitch};
   }
}
