package com.mcpbuilder.live;

/** Whether the player holds the builds back. A pause only exists while there is something to hold back. */
public final class PauseGate {
   private boolean paused;
   private long since;

   public enum Change {
      PAUSED,
      RESUMED,
      ALREADY_PAUSED,
      NOT_PAUSED,
      /** Nothing is running, so nothing was paused: the next build must not freeze for no visible reason. */
      NOTHING_RUNNING
   }

   public Change pause(boolean unsentWork, long now) {
      if (this.paused) {
         return Change.ALREADY_PAUSED;
      }

      if (!unsentWork) {
         return Change.NOTHING_RUNNING;
      }

      this.paused = true;
      this.since = now;
      return Change.PAUSED;
   }

   public Change resume() {
      if (!this.paused) {
         return Change.NOT_PAUSED;
      }

      this.paused = false;
      return Change.RESUMED;
   }

   public Change toggle(boolean unsentWork, long now) {
      return this.paused ? this.resume() : this.pause(unsentWork, now);
   }

   /** Called every tick: ends a pause that has nothing left to hold back. */
   public boolean holds(boolean unsentWork) {
      if (!unsentWork) {
         this.paused = false;
      }

      return this.paused;
   }

   public void clear() {
      this.paused = false;
   }

   public boolean paused() {
      return this.paused;
   }

   public long millis(long now) {
      return this.paused ? now - this.since : 0;
   }
}
