package com.mcpbuilder.client;

import java.util.concurrent.atomic.AtomicReference;
import net.neoforged.neoforge.client.event.RenderLevelStageEvent;

/**
 * Runs a capture at the one moment of a frame when the image holds only the world: after the level is
 * drawn and before the hand and the interface. Chat (other players' messages included), an open chat box,
 * menus and notifications cannot be in such a picture, because they have not been drawn yet.
 */
public final class CleanCapture {
   private static final AtomicReference<Runnable> pending = new AtomicReference<>();

   private CleanCapture() {
   }

   /** The action runs on the render thread during the next drawn frame. */
   public static void arm(Runnable action) {
      pending.set(action);
   }

   /** A picture of the bare world is taken in this frame; nothing of the mod's own may be drawn into it. */
   public static boolean armed() {
      return pending.get() != null;
   }

   public static void cancel() {
      pending.set(null);
   }

   public static void onAfterLevel(RenderLevelStageEvent.AfterLevel event) {
      Runnable action = pending.getAndSet(null);
      if (action != null) {
         action.run();
      }
   }
}
