package com.mcpbuilder.world;

import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/** Whether undoing a cell would throw away something that was put there after the build. */
public final class UndoRules {
   private static final Set<String> SOIL = Set.of("dirt", "grass_block", "mycelium", "podzol", "farmland", "dirt_path");

   private UndoRules() {
   }

   /**
    * @param now    what stands there now
    * @param placed what the build put there
    * @param before what undo would put back
    */
   public static boolean changedByOthers(BlockState now, BlockState placed, BlockState before) {
      Block block = now.getBlock();
      // The same block in another state is a door somebody opened or a fence that connected.
      if (block == placed.getBlock() || block == before.getBlock()) {
         return false;
      }

      // Broken, burnt, washed over or grown over with grass: nothing of anybody's is lost by restoring.
      if (now.isAir() || now.canBeReplaced()) {
         return false;
      }

      return !sameMaterial(block, placed.getBlock());
   }

   /** Two blocks the game itself turns into each other: grass and dirt, copper as it oxidizes or is waxed. */
   static boolean sameMaterial(Block one, Block other) {
      String a = path(one);
      String b = path(other);
      return SOIL.contains(a) && SOIL.contains(b) || unaged(a).equals(unaged(b));
   }

   private static String path(Block block) {
      return BuiltInRegistries.BLOCK.getKey(block).getPath();
   }

   private static String unaged(String path) {
      String s = path;
      for (String prefix : new String[]{"waxed_", "exposed_", "weathered_", "oxidized_"}) {
         if (s.startsWith(prefix)) {
            s = s.substring(prefix.length());
         }
      }

      return s.equals("copper") ? "copper_block" : s;
   }
}
