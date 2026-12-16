package com.mcpbuilder.world;

import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.WallBlock;

/**
 * Raw setblock and fill skip every rule of this mod. For doors and thin blocks that is where the gaps come
 * from, so those have to go through the building tools.
 */
public final class RawCommands {
   private RawCommands() {
   }

   /** Why the command must not be sent, or null when it may. */
   public static String refusal(String command) {
      String[] words = command.trim().split("\\s+");

      for (int i = 0; i < words.length; i++) {
         // A command of its own, or the one an execute chain runs.
         if (i > 0 && !words[i - 1].equals("run")) {
            continue;
         }

         String name = words[i].startsWith("/") ? words[i].substring(1) : words[i];
         if (name.startsWith("minecraft:")) {
            name = name.substring("minecraft:".length());
         }

         int at = name.equals("setblock") ? i + 4 : name.equals("fill") ? i + 7 : -1;
         if (at < 0 || at >= words.length) {
            continue;
         }

         Block block = block(words[at]);
         if (block instanceof FenceBlock || block instanceof WallBlock || block instanceof IronBarsBlock
            || block instanceof FenceGateBlock || block instanceof DoorBlock) {
            return "Not sent: a raw " + name + " of " + words[at] + " skips the rules that keep doors, fences, walls, "
               + "panes and bars free of gaps. Use place_blocks (place), fill or build_fence (fence) instead.";
         }
      }

      return null;
   }

   /**
    * The box a raw setblock or fill writes to, as {x1, y1, z1, x2, y2, z2}, or null for other commands, relative
    * coordinates and boxes too large to look through.
    */
   public static int[] blockBox(String command) {
      String[] words = command.trim().split("\\s+");

      for (int i = 0; i < words.length; i++) {
         if (i > 0 && !words[i - 1].equals("run")) {
            continue;
         }

         String name = words[i].startsWith("/") ? words[i].substring(1) : words[i];
         if (name.startsWith("minecraft:")) {
            name = name.substring("minecraft:".length());
         }

         int count = name.equals("setblock") ? 3 : name.equals("fill") ? 6 : 0;
         if (count == 0 || i + count >= words.length) {
            continue;
         }

         int[] box = new int[6];
         try {
            for (int k = 0; k < 6; k++) {
               box[k] = Integer.parseInt(words[i + 1 + k % count]);
            }
         } catch (NumberFormatException relative) {
            return null;
         }

         long volume = (Math.abs((long)box[3] - box[0]) + 1) * (Math.abs((long)box[4] - box[1]) + 1) * (Math.abs((long)box[5] - box[2]) + 1);
         return volume <= 32768 ? box : null;
      }

      return null;
   }

   private static Block block(String argument) {
      int end = argument.length();
      for (char stop : new char[]{'[', '{'}) {
         int index = argument.indexOf(stop);
         if (index >= 0) {
            end = Math.min(end, index);
         }
      }

      Identifier id = Identifier.tryParse(argument.substring(0, end));
      return id == null ? null : BuiltInRegistries.BLOCK.getOptional(id).orElse(null);
   }
}
