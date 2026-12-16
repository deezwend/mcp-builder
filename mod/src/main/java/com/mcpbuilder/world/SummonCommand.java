package com.mcpbuilder.world;

/**
 * A /summon command as far as undo needs to understand it: what is created and, when it can be told, where.
 *
 * @param type entity id with namespace
 * @param pos  world position, or null when the command does not say (execute, ^ coordinates)
 */
public record SummonCommand(String type, double[] pos) {
   /** null when the command does not summon anything. */
   public static SummonCommand parse(String command, double playerX, double playerY, double playerZ) {
      String[] words = command.trim().split("\\s+");

      for (int i = 0; i < words.length; i++) {
         if (i > 0 && !words[i - 1].equals("run")) {
            continue;
         }

         String name = words[i].startsWith("/") ? words[i].substring(1) : words[i];
         if (!(name.equals("summon") || name.equals("minecraft:summon")) || i + 1 >= words.length) {
            continue;
         }

         String type = words[i + 1].contains(":") ? words[i + 1] : "minecraft:" + words[i + 1];
         double[] player = {playerX, playerY, playerZ};
         if (i + 4 >= words.length) {
            return new SummonCommand(type, i == 0 && words.length == 2 ? player : null);
         }

         double[] pos = new double[3];
         for (int axis = 0; axis < 3; axis++) {
            String word = words[i + 2 + axis];
            boolean relative = word.startsWith("~");
            // Behind execute, ~ is relative to something this parser does not follow.
            if (word.startsWith("^") || relative && i > 0) {
               return new SummonCommand(type, null);
            }

            String number = relative ? word.substring(1) : word;
            try {
               double value = number.isEmpty() ? 0 : Double.parseDouble(number);
               pos[axis] = relative ? player[axis] + value : value;
            } catch (NumberFormatException e) {
               return new SummonCommand(type, null);
            }
         }

         return new SummonCommand(type, pos);
      }

      return null;
   }

   /** Whether an entity that appeared can be the one this command made. */
   public boolean matches(String entityType, double x, double y, double z) {
      if (!this.type.equals(entityType)) {
         return false;
      }

      return this.pos == null
         || Math.abs(x - this.pos[0]) <= 2.5 && Math.abs(y - this.pos[1]) <= 4 && Math.abs(z - this.pos[2]) <= 2.5;
   }
}
