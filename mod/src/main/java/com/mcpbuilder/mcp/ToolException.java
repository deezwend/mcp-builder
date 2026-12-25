package com.mcpbuilder.mcp;

public class ToolException extends RuntimeException {
   private final transient String reason;
   private final transient Object[] args;

   public ToolException(String message) {
      this(message, null);
   }

   /**
    * @param reason short name of the cause, for a message in the player's own language; null when there is none
    * @param args   numbers or names that message mentions
    */
   public ToolException(String message, String reason, Object... args) {
      super(message);
      this.reason = reason;
      this.args = args;
   }

   public String reason() {
      return this.reason;
   }

   public Object[] args() {
      return this.args;
   }
}
