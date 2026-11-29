package com.mcpbuilder.walk;

/**
 * What a block may do inside a kept-clear cell.
 *
 * <p>A cell asks for the part of it below {@code clear} (0..1) to be free: 1 means the whole cell, and
 * 0.8 is the top cell of a stair clearance, where something that starts higher up cannot be hit.
 */
public final class Passage {
   private static final double EPS = 1.0E-4;
   private static final double CARPET = 0.0625;

   private Passage() {
   }

   public static boolean allows(double[][] boxes, double clear) {
      for (double[] box : boxes) {
         boolean carpet = box[4] <= CARPET + EPS;
         if (!carpet && box[1] < clear - EPS) {
            return false;
         }
      }

      return true;
   }
}
