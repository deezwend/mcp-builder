package com.mcpbuilder.tools;

/** Where a fence run gets its in-between posts. */
public final class PostSpacing {
   private PostSpacing() {
   }

   /**
    * Counted from the start of each straight segment, so every side of a fence is spaced alike. A post that
    * would stand right beside the next corner is left out; corners and ends get their own posts anyway.
    */
   public static boolean isIntervalPost(int index, int segmentLength, int interval) {
      if (interval <= 0 || index % interval != 0) {
         return false;
      }

      return interval < 2 || segmentLength - 1 - index >= 2;
   }
}
