package com.mcpbuilder.world;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

/**
 * Circles that thin blocks can stand on: every cell shares a side with the next one, never only a corner,
 * and the ring is mirror symmetric. Bearings are compass degrees: 0 north, 90 east, clockwise.
 */
public final class Rings {
   public record Cell(int x, int z, double bearing) {
   }

   private Rings() {
   }

   /** The cells around the centre, in order from north, clockwise. */
   public static List<Cell> ring(int radius) {
      List<Cell> cells = new ArrayList<>();

      for (int x = -radius; x <= radius; x++) {
         for (int z = -radius; z <= radius; z++) {
            if (inside(radius, x, z) && onEdge(radius, x, z)) {
               cells.add(new Cell(x, z, bearing(x, z)));
            }
         }
      }

      cells.sort(Comparator.comparingDouble(Cell::bearing));
      return cells;
   }

   /** The part of the ring from one bearing clockwise to the other; equal bearings give the whole ring. */
   public static List<Cell> arc(int radius, double from, double to) {
      double span = turn(from, to);
      if (span < 1.0E-6) {
         return ring(radius);
      }

      List<Cell> cells = new ArrayList<>(ring(radius).stream().filter(c -> turn(from, c.bearing()) <= span + 1.0E-6).toList());
      cells.sort(Comparator.comparingDouble(c -> turn(from, c.bearing())));
      return cells;
   }

   /** 'X' or 'Z' when the ring runs straight through the cell, which is where a gate fits; 0 at a bend. */
   public static char straight(List<Cell> cells, int x, int z) {
      boolean alongX = has(cells, x - 1, z) && has(cells, x + 1, z);
      boolean alongZ = has(cells, x, z - 1) && has(cells, x, z + 1);
      if (alongX == alongZ) {
         return 0;
      }

      return alongX ? 'X' : 'Z';
   }

   public static double bearing(int x, int z) {
      return (Math.toDegrees(Math.atan2(x, -z)) + 360.0) % 360.0;
   }

   private static double turn(double from, double to) {
      return ((to - from) % 360.0 + 360.0) % 360.0;
   }

   private static boolean has(List<Cell> cells, int x, int z) {
      return cells.stream().anyMatch(c -> c.x() == x && c.z() == z);
   }

   private static boolean inside(int radius, int x, int z) {
      return x * x + z * z <= (radius + 0.5) * (radius + 0.5);
   }

   /** Touching the outside even diagonally: that keeps the corner cells which make the ring continuous. */
   private static boolean onEdge(int radius, int x, int z) {
      for (int dx = -1; dx <= 1; dx++) {
         for (int dz = -1; dz <= 1; dz++) {
            if (!inside(radius, x + dx, z + dz)) {
               return true;
            }
         }
      }

      return false;
   }
}
