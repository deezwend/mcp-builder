package com.mcpbuilder.walk;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Whether a player who turns toward a point and holds W gets there. Unlike {@link Walker} this never looks for a
 * detour: it follows the straight line the traversal controller will actually walk, and stops at the first reason
 * not to. Doors count as they stand (a closed door blocks), because nothing is opened on the way.
 *
 * <p>No game dependencies; the same probe checks a whole leg before the run and the next step during it.
 */
public final class StraightWalk {
   public static final double HALF_WIDTH = 0.3;
   public static final double HEIGHT = 1.8;
   public static final double STEP = 0.6;
   public static final double JUMP = 1.25;
   /** Ground has to be under this part of the feet: an edge is noticed before the whole body is over it. */
   private static final double CORE = 0.1;
   /** Lava or a cactus this close beside the body already stops the run. */
   private static final double HAZARD_MARGIN = 0.15;
   private static final double SAMPLE = 0.1;
   private static final double EPS = 1.0E-4;

   public enum Risk { NONE, HAZARD, FLUID, TRIGGER, SLIPPERY, UNLOADED }

   /** Boxes are {minX, minY, minZ, maxX, maxY, maxZ} relative to the cell; y may exceed 1. */
   public record Cell(double[][] boxes, Risk risk, String name) {
      public static final Cell AIR = new Cell(new double[0][], Risk.NONE, "air");
      public static final Cell UNLOADED = new Cell(new double[0][], Risk.UNLOADED, "unloaded chunk");
   }

   public interface Grid {
      Cell cell(int x, int y, int z);
   }

   /** The first thing that speaks against going on, and how far along the line it was found. */
   public record Problem(String reason, int x, int y, int z, String block, double distance) {
   }

   /**
    * @param endY   feet height at the end of the probed part
    * @param jumpAt distance to the first step that needs a jump, or -1
    */
   public record Probe(Problem problem, double endY, int jumps, double jumpAt) {
   }

   private record Hit(int x, int y, int z, Cell cell) {
   }

   private final Grid grid;

   private StraightWalk(Grid grid) {
      this.grid = grid;
   }

   public static Probe probe(Grid grid, double x, double y, double z, double toX, double toZ, double maxDistance,
                             double maxDrop, boolean allowJump) {
      return new StraightWalk(grid).run(x, y, z, toX, toZ, maxDistance, maxDrop, allowJump);
   }

   private Probe run(double x, double y, double z, double toX, double toZ, double maxDistance, double maxDrop, boolean allowJump) {
      double length = Math.hypot(toX - x, toZ - z);
      double run = Math.min(length, maxDistance);
      Problem here = this.riskAt(x, y, z, 0);
      if (here != null) {
         return new Probe(here, y, 0, -1);
      }

      double feet = y;
      double px = x;
      double pz = z;
      int jumps = 0;
      double jumpAt = -1;
      int samples = (int)Math.ceil(run / SAMPLE - EPS);

      for (int i = 1; i <= samples; i++) {
         double d = Math.min(i * SAMPLE, run);
         double nx = x + (toX - x) / length * d;
         double nz = z + (toZ - z) / length * d;
         Hit unloaded = this.unloaded(nx, feet, nz);
         if (unloaded != null) {
            return new Probe(new Problem("unloaded", unloaded.x, unloaded.y, unloaded.z, unloaded.cell.name, d), feet, jumps, jumpAt);
         }

         Hit wall = this.collision(nx, feet, nz);
         if (wall != null) {
            double limit = allowJump ? JUMP : STEP;
            Double up = null;
            boolean jumpWouldDo = false;
            for (double top : this.tops(nx, nz, feet, feet + JUMP)) {
               // Raising the body needs room above the old place as well as at the new one.
               if (this.collision(nx, top, nz) == null && this.collision(px, top, pz) == null) {
                  if (top - feet <= limit + EPS) {
                     up = top;
                  } else {
                     jumpWouldDo = true;
                  }
                  break;
               }
            }

            if (up == null) {
               return new Probe(new Problem(jumpWouldDo ? "needs_jump" : "blocked", wall.x, wall.y, wall.z, wall.cell.name, d),
                  feet, jumps, jumpAt);
            }

            if (up - feet > STEP + EPS) {
               jumps++;
               if (jumpAt < 0) {
                  jumpAt = d;
               }
            }

            feet = up;
         } else {
            // While the edge of the feet still rests on the last step, the middle may already be over the lower one.
            Double core = this.floorUnder(nx, nz, feet, feet - Math.max(maxDrop, allowJump ? JUMP : STEP), CORE);
            Double wide = this.floorUnder(nx, nz, feet, feet - maxDrop, HALF_WIDTH);
            if (core == null || wide == null) {
               Double ground = this.floorUnder(nx, nz, feet, feet - 24, CORE);
               String depth = ground == null ? "drop of 24+ blocks" : "drop of " + Math.round((feet - ground) * 10) / 10.0 + " blocks";
               return new Probe(new Problem("drop", floor(nx), floor(feet - EPS), floor(nz), depth, d), feet, jumps, jumpAt);
            }

            feet = wide;
         }

         Problem risk = this.riskAt(nx, feet, nz, d);
         if (risk != null) {
            return new Probe(risk, feet, jumps, jumpAt);
         }

         px = nx;
         pz = nz;
      }

      return new Probe(null, feet, jumps, jumpAt);
   }

   private Problem riskAt(double x, double y, double z, double distance) {
      int low = floor(y - 0.01);
      int high = floor(y + HEIGHT - EPS);
      double wide = HALF_WIDTH + HAZARD_MARGIN;

      for (int by = low; by <= high; by++) {
         for (int bz = floor(z - wide); bz <= floor(z + wide - EPS); bz++) {
            for (int bx = floor(x - wide); bx <= floor(x + wide - EPS); bx++) {
               Cell cell = this.grid.cell(bx, by, bz);
               boolean body = bx >= floor(x - HALF_WIDTH + EPS) && bx <= floor(x + HALF_WIDTH - EPS)
                  && bz >= floor(z - HALF_WIDTH + EPS) && bz <= floor(z + HALF_WIDTH - EPS);
               String reason = switch (cell.risk) {
                  case UNLOADED -> body ? "unloaded" : null;
                  case HAZARD -> "hazard";
                  case FLUID -> body && by >= floor(y + EPS) ? "fluid" : null;
                  case TRIGGER -> body ? "trigger" : null;
                  case NONE, SLIPPERY -> null;
               };
               if (reason != null) {
                  return new Problem(reason, bx, by, bz, cell.name, distance);
               }
            }
         }
      }

      // The block the game takes friction from.
      int below = floor(y - 0.500001);
      for (int by : new int[]{low, below}) {
         Cell cell = this.grid.cell(floor(x), by, floor(z));
         if (cell.risk == Risk.SLIPPERY) {
            return new Problem("slippery", floor(x), by, floor(z), cell.name, distance);
         }
      }

      return null;
   }

   private Hit unloaded(double x, double y, double z) {
      for (int bz = floor(z - HALF_WIDTH); bz <= floor(z + HALF_WIDTH); bz++) {
         for (int bx = floor(x - HALF_WIDTH); bx <= floor(x + HALF_WIDTH); bx++) {
            Cell cell = this.grid.cell(bx, floor(y), bz);
            if (cell.risk == Risk.UNLOADED) {
               return new Hit(bx, floor(y), bz, cell);
            }
         }
      }

      return null;
   }

   private interface BoxVisitor {
      void visit(int x, int y, int z, Cell cell, double[] box);
   }

   private void boxes(double x, double z, double halfWidth, double lowY, double highY, BoxVisitor visitor) {
      // One cell lower than asked for: fences and walls reach into the cell above.
      for (int by = floor(lowY) - 1; by <= floor(highY); by++) {
         for (int bz = floor(z - halfWidth + EPS); bz <= floor(z + halfWidth - EPS); bz++) {
            for (int bx = floor(x - halfWidth + EPS); bx <= floor(x + halfWidth - EPS); bx++) {
               Cell cell = this.grid.cell(bx, by, bz);
               for (double[] b : cell.boxes) {
                  if (bx + b[0] < x + halfWidth - EPS && bx + b[3] > x - halfWidth + EPS
                     && bz + b[2] < z + halfWidth - EPS && bz + b[5] > z - halfWidth + EPS) {
                     visitor.visit(bx, by, bz, cell, b);
                  }
               }
            }
         }
      }
   }

   private Hit collision(double x, double y, double z) {
      Hit[] found = new Hit[1];
      double[] lowest = {Double.MAX_VALUE};
      this.boxes(x, z, HALF_WIDTH, y, y + HEIGHT - EPS, (bx, by, bz, cell, b) -> {
         double bottom = by + b[1];
         if (bottom < y + HEIGHT - EPS && by + b[4] > y + EPS && bottom < lowest[0]) {
            lowest[0] = bottom;
            found[0] = new Hit(bx, by, bz, cell);
         }
      });
      return found[0];
   }

   private Double floorUnder(double x, double z, double maxY, double minY, double halfWidth) {
      Double[] best = new Double[1];
      this.boxes(x, z, halfWidth, minY, maxY, (bx, by, bz, cell, b) -> {
         double top = by + b[4];
         if (top <= maxY + EPS && top >= minY - EPS && (best[0] == null || top > best[0])) {
            best[0] = top;
         }
      });
      return best[0];
   }

   private List<Double> tops(double x, double z, double fromY, double toY) {
      List<Double> tops = new ArrayList<>();
      this.boxes(x, z, HALF_WIDTH, fromY, toY, (bx, by, bz, cell, b) -> {
         double top = by + b[4];
         if (top > fromY + EPS && top <= toY + EPS && !tops.contains(top)) {
            tops.add(top);
         }
      });
      Collections.sort(tops);
      return tops;
   }

   private static int floor(double v) {
      return (int)Math.floor(v);
   }
}
