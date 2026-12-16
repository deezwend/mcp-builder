package com.mcpbuilder.world;

/**
 * A command the server does not accept as a chat command disconnects the player. Everything the mod sends is
 * checked here first, whoever asked for it.
 */
public final class CommandGuard {
   public static final int MAX_LENGTH = 256;

   private CommandGuard() {
   }

   /**
    * Why the command must not be sent, or null when it is safe.
    *
    * @param command without the leading slash
    */
   public static String refusal(String command) {
      if (command.isBlank()) {
         return "Not sent: the command is empty.";
      }

      if (command.length() > MAX_LENGTH) {
         return "Not sent: the command is " + command.length() + " characters and the limit is " + MAX_LENGTH
            + ". A longer one disconnects the player. Split it (for entity or block NBT: summon or place first, then "
            + "several 'data merge' commands), or use the display tool for display entities.";
      }

      for (int i = 0; i < command.length(); i++) {
         char c = command.charAt(i);
         if (c < ' ' || c == 0x7F || c == 0xA7) {
            String what = c == '\n' || c == '\r' ? "a line break" : c == 0xA7 ? "a section sign (§)"
               : "a control character (code " + (int)c + ")";
            return "Not sent: the command contains " + what + " at position " + i + ", which disconnects the player."
               + (c == 0xA7 ? " Colours go into the text component instead, e.g. {text:\"..\",color:\"red\"}." : "");
         }
      }

      return null;
   }
}
