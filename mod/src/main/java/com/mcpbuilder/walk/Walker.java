package com.mcpbuilder.walk;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * A virtual survival player (0.6 wide, 1.8 tall) searching for a way through collision boxes.
 *
 * <p>It moves in quarter block steps. It can walk up 0.6 without jumping, optionally jump up 1.25,
 * drop a few blocks, and move vertically in climbable blocks and water. Stepping up needs free room above
 * the old position as well, which is why a ceiling over a staircase blocks it.
 *
 * <p>Sneaking, crawling, sprint jumps over gaps and swimming currents are not modelled. This class has no
 * game dependencies so it can be tested on its own.
 */
public final class Walker {
   public static final double HALF_WIDTH = 0.3;
   public static final double HEIGHT = 1.8;
   public static final double STEP = 0.6;
   public static final double JUMP = 1.25;
   private static final double GRID = 0.25;
   private static final double EPS = 1.0E-4;
   private static final int[][] MOVES = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};

   /** One block cell. Boxes are {minX, minY, minZ, maxX, maxY, maxZ} relative to the cell; y may exceed 1. */
   public record Cell(double[][] boxes, boolean climbable, boolean water, boolean hazard, boolean loaded, String name) {
      public static final Cell AIR = new Cell(new double[0][], false, false, false, true, "air");
      public static final Cell UNLOADED = new Cell(new double[][]{{0, 0, 0, 1, 1, 1}}, false, false, false, false, "unloaded chunk");
   }

   public interface Grid {
      Cell cell(int x, int y, int z);
   }

   public record Bounds(int minX, int minY, int minZ, int maxX, int maxY, int maxZ) {
      boolean contains(double x, double y, double z) {
         return x >= this.minX && x < this.maxX + 1 && y >= this.minY && y < this.maxY + 1 && z >= this.minZ && z < this.maxZ + 1;
      }
   }

   public static final class Settings {
      public boolean allowJump;
      /** A normal passage goes down by slabs or single blocks, never by falling. */
      public double maxFall = 1.0;
      public int maxNodes = 600_000;
   }

   /** A move that failed: the block in the way (or the edge of a drop) and why. */
   public record Blocker(int x, int y, int z, String block, String reason, double distance, boolean towardGoal) {
   }

   /** path holds feet block positions; blockers are filled only when the goal was not reached. */
   public record Result(boolean reached, int jumps, double biggestDrop, List<int[]> path, List<Blocker> blockers, int[] closest, String problem) {
   }

   private final Grid grid;
   private final Bounds bounds;
   private final Settings settings;

   public Walker(Grid grid, Bounds bounds, Settings settings) {
      this.grid = grid;
      this.bounds = bounds;
      this.settings = settings;
   }

   private static final class Node {
      final int ix;
      final int iz;
      final double y;
      final Node parent;
      final boolean jumped;
      final double drop;

      Node(int ix, int iz, double y, Node parent, boolean jumped, double drop) {
         this.ix = ix;
         this.iz = iz;
         this.y = y;
         this.parent = parent;
         this.jumped = jumped;
         this.drop = drop;
      }

      double x() {
         return this.ix * GRID;
      }

      double z() {
         return this.iz * GRID;
      }
   }

   private record Hit(int x, int y, int z, Cell cell, double bottom, double top) {
   }

   /** Searches from one feet block position to another. */
   public Result find(int[] from, int[] to) {
      Node start = this.stand(from);
      if (start == null) {
         Hit hit = this.collision(from[0] + 0.5, from[1], from[2] + 0.5);
         List<Blocker> why = new ArrayList<>();
         if (hit != null) {
            why.add(new Blocker(hit.x, hit.y, hit.z, hit.cell.name, "occupies the start position", 0, true));
         }

         return new Result(false, 0, 0, List.of(), why, from, "nobody can stand at the start position (no floor within 1.5 blocks, or no room)");
      }

      Deque<Node> open = new ArrayDeque<>();
      Deque<Node> jumps = new ArrayDeque<>();
      Map<Key, Node> seen = new HashMap<>();
      Map<Long, Blocker> blockers = new LinkedHashMap<>();
      open.add(start);
      seen.put(key(start), start);
      Node best = start;
      double bestDistance = distance(start, to);
      int visited = 0;

      // Walking is exhausted before a jump is taken, so a reported jump is one that is needed.
      while (!open.isEmpty() || !jumps.isEmpty()) {
         Node node = !open.isEmpty() ? open.poll() : jumps.poll();
         if (++visited > this.settings.maxNodes) {
            return this.failed(best, blockers, "search limit reached; use closer targets or a smaller area");
         }

         if (arrived(node, to)) {
            return reached(node);
         }

         double d = distance(node, to);
         if (d < bestDistance) {
            bestDistance = d;
            best = node;
         }

         for (int[] move : MOVES) {
            Node next = this.move(node, move[0], move[1], to, blockers);
            if (next != null && seen.putIfAbsent(key(next), next) == null) {
               (next.jumped ? jumps : open).add(next);
            }
         }

         for (int direction : new int[]{1, -1}) {
            Node next = this.climb(node, direction);
            if (next != null && seen.putIfAbsent(key(next), next) == null) {
               open.add(next);
            }
         }
      }

      return this.failed(best, blockers, "no walkable route");
   }

   private Result failed(Node best, Map<Long, Blocker> blockers, String problem) {
      List<Blocker> list = new ArrayList<>(blockers.values());
      // Side walls also stop moves; what stands between the player and the goal matters most.
      list.sort(Comparator.<Blocker, Boolean>comparing(b -> !b.towardGoal)
         .thenComparingDouble(b -> Math.floor(b.distance))
         .thenComparing(b -> !b.reason.contains("head"))
         .thenComparingDouble(b -> b.distance));
      if (list.size() > 6) {
         list = new ArrayList<>(list.subList(0, 6));
      }

      return new Result(false, 0, 0, List.of(), list, feet(best), problem);
   }

   private static Result reached(Node node) {
      List<int[]> path = new ArrayList<>();
      int jumps = 0;
      double drop = 0;

      for (Node n = node; n != null; n = n.parent) {
         int[] f = feet(n);
         if (path.isEmpty() || !java.util.Arrays.equals(path.get(path.size() - 1), f)) {
            path.add(f);
         }

         if (n.jumped) {
            jumps++;
         }

         drop = Math.max(drop, n.drop);
      }

      Collections.reverse(path);
      return new Result(true, jumps, drop, path, List.of(), feet(node), null);
   }

   private static int[] feet(Node n) {
      return new int[]{(int)Math.floor(n.x()), (int)Math.floor(n.y + EPS), (int)Math.floor(n.z())};
   }

   private static boolean arrived(Node n, int[] to) {
      return (int)Math.floor(n.x()) == to[0] && (int)Math.floor(n.z()) == to[2] && Math.abs(n.y - to[1]) <= STEP + EPS;
   }

   private static double distance(Node n, int[] to) {
      return distance(n.x(), n.y, n.z(), to);
   }

   private static double distance(double x, double y, double z, int[] to) {
      double dx = x - (to[0] + 0.5);
      double dy = y - to[1];
      double dz = z - (to[2] + 0.5);
      return Math.sqrt(dx * dx + dy * dy + dz * dz);
   }

   private record Key(int ix, int iz, int y) {
   }

   private static Key key(Node n) {
      return new Key(n.ix, n.iz, (int)Math.round(n.y * 16.0));
   }

   /** A place a walking player can fall from: standing at edge, one step on there are depth blocks of air. */
   public record Drop(int x, int y, int z, double depth) {
   }

   /**
    * Everywhere reachable from a start, the unguarded edges: spots where one more step falls at least
    * minDepth blocks. A walk to a target can succeed right past such a hole, so it is reported separately.
    * Edges within two blocks of each other are listed once.
    */
   public List<Drop> openDrops(int[] from, double minDepth, int limit) {
      Node start = this.stand(from);
      if (start == null) {
         return List.of();
      }

      Deque<Node> open = new ArrayDeque<>();
      Map<Key, Node> seen = new HashMap<>();
      List<Drop> found = new ArrayList<>();
      Map<Long, Blocker> ignored = new LinkedHashMap<>();
      open.add(start);
      seen.put(key(start), start);
      int visited = 0;

      while (!open.isEmpty() && ++visited <= this.settings.maxNodes && found.size() < limit) {
         Node node = open.poll();

         for (int[] move : MOVES) {
            double x = (node.ix + move[0]) * GRID;
            double z = (node.iz + move[1]) * GRID;
            if (this.bounds.contains(x, node.y, z) && this.collision(x, node.y, z) == null && !this.canFloat(x, node.y, z)) {
               Double floor = this.floorUnder(x, z, node.y, node.y - 24);
               double depth = floor == null ? 24 : node.y - floor;
               if (depth >= minDepth - EPS) {
                  int[] feet = feet(node);
                  if (found.stream().noneMatch(d -> Math.abs(d.x - feet[0]) + Math.abs(d.z - feet[2]) <= 2 && d.y == feet[1])) {
                     found.add(new Drop(feet[0], feet[1], feet[2], depth));
                  }
               }
            }

            Node next = this.move(node, move[0], move[1], from, ignored);
            if (next != null && seen.putIfAbsent(key(next), next) == null) {
               open.add(next);
            }
         }

         for (int direction : new int[]{1, -1}) {
            Node next = this.climb(node, direction);
            if (next != null && seen.putIfAbsent(key(next), next) == null) {
               open.add(next);
            }
         }
      }

      return found;
   }

   /** Puts the player on the floor at a requested feet position, trying the middle of the block first. */
   private Node stand(int[] p) {
      double[] offsets = {0.5, 0.25, 0.75};

      for (double ox : offsets) {
         for (double oz : offsets) {
            double x = p[0] + ox;
            double z = p[2] + oz;
            Double floor = this.floorUnder(x, z, p[1] + STEP, p[1] - 1.5);
            if (floor == null && this.canFloat(x, p[1], z)) {
               floor = (double)p[1];
            }

            if (floor != null && this.collision(x, floor, z) == null && !this.touchesHazard(x, floor, z)) {
               return new Node((int)Math.round(x / GRID), (int)Math.round(z / GRID), floor, null, false, 0);
            }
         }
      }

      return null;
   }

   private Node move(Node node, int dx, int dz, int[] goal, Map<Long, Blocker> blockers) {
      int ix = node.ix + dx;
      int iz = node.iz + dz;
      double x = ix * GRID;
      double z = iz * GRID;
      double y = node.y;
      if (!this.bounds.contains(x, y, z)) {
         return null;
      }

      boolean toward = distance(x, y, z, goal) < distance(node.x(), y, node.z(), goal) - EPS;
      Hit wall = this.collision(x, y, z);
      if (wall == null) {
         Double floor = this.floorUnder(x, z, y, y - this.settings.maxFall);
         if (floor == null) {
            if (this.canFloat(x, y, z)) {
               return this.arrive(node, ix, iz, y, false, 0, goal, blockers);
            }

            this.note(blockers, node, goal, toward, (int)Math.floor(x), (int)Math.floor(y) - 1, (int)Math.floor(z),
               "gap or drop", "no floor within the allowed fall");
            return null;
         }

         return this.arrive(node, ix, iz, floor, false, y - floor, goal, blockers);
      }

      // Something is in the way: look for a floor on top of it that can be stepped or jumped onto.
      double limit = this.settings.allowJump ? JUMP : STEP;
      Hit ceiling = null;

      for (double top : this.tops(x, z, y, y + JUMP)) {
         // Raising the body needs room above the old position as well as at the new one.
         Hit above = this.collision(node.x(), top, node.z());
         if (above == null) {
            above = this.collision(x, top, z);
         }

         if (above != null) {
            if (top - y <= limit + EPS && ceiling == null && above.bottom >= top + 0.5) {
               ceiling = above;
            }

            continue;
         }

         if (top - y > limit + EPS) {
            this.note(blockers, node, goal, toward, wall.x, wall.y, wall.z, wall.cell.name, "too high to step up (needs a jump)");
            return null;
         }

         return this.arrive(node, ix, iz, top, top - y > STEP + EPS, 0, goal, blockers);
      }

      if (ceiling != null) {
         this.note(blockers, node, goal, toward, ceiling.x, ceiling.y, ceiling.z, ceiling.cell.name, "no headroom to step up here");
      } else {
         String reason = !wall.cell.loaded ? "outside the loaded area" : wall.bottom - y >= 0.9 ? "blocks the head" : "blocks the way";
         this.note(blockers, node, goal, toward, wall.x, wall.y, wall.z, wall.cell.name, reason);
      }

      return null;
   }

   private Node arrive(Node from, int ix, int iz, double y, boolean jumped, double drop, int[] goal, Map<Long, Blocker> blockers) {
      if (!this.bounds.contains(ix * GRID, y, iz * GRID)) {
         return null;
      }

      if (this.touchesHazard(ix * GRID, y, iz * GRID)) {
         this.note(blockers, from, goal, true, (int)Math.floor(ix * GRID), (int)Math.floor(y), (int)Math.floor(iz * GRID), "hazard", "would step into something harmful");
         return null;
      }

      return new Node(ix, iz, y, from, jumped, drop);
   }

   private Node climb(Node node, int direction) {
      double x = node.x();
      double z = node.z();
      if (!this.canFloat(x, node.y, z) && !(direction < 0 && this.canFloat(x, node.y - GRID, z))) {
         return null;
      }

      double y = node.y + direction * GRID;
      if (!this.bounds.contains(x, y, z) || this.collision(x, y, z) != null || this.touchesHazard(x, y, z)) {
         return null;
      }

      return new Node(node.ix, node.iz, y, node, false, 0);
   }

   private boolean canFloat(double x, double y, double z) {
      Cell cell = this.grid.cell((int)Math.floor(x), (int)Math.floor(y + EPS), (int)Math.floor(z));
      return cell.climbable || cell.water;
   }

   private void note(Map<Long, Blocker> blockers, Node from, int[] goal, boolean toward, int x, int y, int z, String block, String reason) {
      long key = ((long)(x & 0xFFFFFF) << 40) | ((long)(z & 0xFFFFFF) << 16) | (y & 0xFFFFL);
      double d = distance(from, goal);
      Blocker old = blockers.get(key);
      if (old == null || toward && !old.towardGoal || toward == old.towardGoal && d < old.distance) {
         blockers.put(key, new Blocker(x, y, z, block, reason, d, toward));
      }
   }

   private interface BoxVisitor {
      void visit(int x, int y, int z, Cell cell, double[] box);
   }

   /** All boxes under the player's footprint whose cells lie between two heights. */
   private void forFootprint(double x, double z, double lowY, double highY, BoxVisitor visitor) {
      int x0 = (int)Math.floor(x - HALF_WIDTH + EPS);
      int x1 = (int)Math.floor(x + HALF_WIDTH - EPS);
      int z0 = (int)Math.floor(z - HALF_WIDTH + EPS);
      int z1 = (int)Math.floor(z + HALF_WIDTH - EPS);
      // One cell lower than needed: fences and walls reach into the cell above.
      int y0 = (int)Math.floor(lowY) - 1;
      int y1 = (int)Math.floor(highY);

      for (int by = y0; by <= y1; by++) {
         for (int bz = z0; bz <= z1; bz++) {
            for (int bx = x0; bx <= x1; bx++) {
               Cell cell = this.grid.cell(bx, by, bz);

               for (double[] b : cell.boxes) {
                  if (bx + b[0] < x + HALF_WIDTH - EPS && bx + b[3] > x - HALF_WIDTH + EPS
                     && bz + b[2] < z + HALF_WIDTH - EPS && bz + b[5] > z - HALF_WIDTH + EPS) {
                     visitor.visit(bx, by, bz, cell, b);
                  }
               }
            }
         }
      }
   }

   /** The lowest box that intersects the player standing at (x, y, z), or null if there is room. */
   private Hit collision(double x, double y, double z) {
      Hit[] found = new Hit[1];
      this.forFootprint(x, z, y, y + HEIGHT - EPS, (bx, by, bz, cell, b) -> {
         double bottom = by + b[1];
         double top = by + b[4];
         if (bottom < y + HEIGHT - EPS && top > y + EPS && (found[0] == null || bottom < found[0].bottom)) {
            found[0] = new Hit(bx, by, bz, cell, bottom, top);
         }
      });
      return found[0];
   }

   /** The highest surface under the footprint in [minY, maxY]. */
   private Double floorUnder(double x, double z, double maxY, double minY) {
      Double[] best = new Double[1];
      this.forFootprint(x, z, minY, maxY, (bx, by, bz, cell, b) -> {
         double top = by + b[4];
         if (cell.loaded && top <= maxY + EPS && top >= minY - EPS && (best[0] == null || top > best[0])) {
            best[0] = top;
         }
      });
      return best[0];
   }

   /** Surfaces above fromY and at most toY, lowest first. */
   private List<Double> tops(double x, double z, double fromY, double toY) {
      List<Double> tops = new ArrayList<>();
      this.forFootprint(x, z, fromY, toY, (bx, by, bz, cell, b) -> {
         double top = by + b[4];
         if (cell.loaded && top > fromY + EPS && top <= toY + EPS && !tops.contains(top)) {
            tops.add(top);
         }
      });
      Collections.sort(tops);
      return tops;
   }

   private boolean touchesHazard(double x, double y, double z) {
      int x0 = (int)Math.floor(x - HALF_WIDTH + EPS);
      int x1 = (int)Math.floor(x + HALF_WIDTH - EPS);
      int z0 = (int)Math.floor(z - HALF_WIDTH + EPS);
      int z1 = (int)Math.floor(z + HALF_WIDTH - EPS);

      // Includes the block just under the feet (magma, campfire).
      for (int by = (int)Math.floor(y - 0.01); by <= (int)Math.floor(y + HEIGHT - EPS); by++) {
         for (int bz = z0; bz <= z1; bz++) {
            for (int bx = x0; bx <= x1; bx++) {
               if (this.grid.cell(bx, by, bz).hazard) {
                  return true;
               }
            }
         }
      }

      return false;
   }
}
