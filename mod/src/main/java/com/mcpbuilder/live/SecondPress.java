package com.mcpbuilder.live;

/** A key that only acts when it is pressed twice within a few seconds for the same thing. */
public final class SecondPress {
   public static final long WINDOW_MILLIS = 5000;
   private String subject;
   private long until;

   /**
    * @param subject what would happen; when that has changed since the first press, this counts as a first press again
    * @return whether this press confirms
    */
   public boolean press(String subject, long now) {
      if (subject.equals(this.subject) && now <= this.until) {
         this.subject = null;
         return true;
      }

      this.subject = subject;
      this.until = now + WINDOW_MILLIS;
      return false;
   }

   public void forget() {
      this.subject = null;
   }
}
