package com.mcpbuilder.live;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.function.Predicate;

/**
 * Sends a build so that it rises layer by layer, with exactly the same blocks at the end.
 *
 * <p>Commands are only exchanged where the order provably does not matter:
 * <ul>
 * <li>plain full blocks (see {@link Predicate} inert) sent directly one after another: they neither react to a neighbour nor
 *     change one, so each command is just "these cells become this";</li>
 * <li>commands in strict mode sent directly one after another: the game does no block updates for them at all.</li>
 * </ul>
 * In both cases only if no two of them touch the same cell. Everything else (air, torches, lanterns, doors, chests, unknown
 * commands) stays exactly where it was between those runs, so whatever stood when it was placed stands again. Only
 * a plain {@code fill} of such blocks is cut into layers; {@code hollow}, {@code outline} and the like are never touched.
 */
public final class CinematicOrder {
   /** More cells than this are not checked for overlaps, and then nothing is moved. */
   private static final long MAX_CELLS = 400_000;
   /** Cutting a tall fill into layers costs commands; this many more at most. */
   private static final int MAX_EXTRA_COMMANDS = 1000;
   /** All waiting between layers together stays below a minute, however tall the build is. */
   public static final int MAX_WAIT_TICKS = 1200;

   private CinematicOrder() {
   }

   /** @param layerStarts indexes of the commands that begin a higher layer, where the sender waits a moment */
   public record Result(List<String> commands, List<Integer> layerStarts) {
      /** How long to stay on a layer so that the whole does not take too long. */
      public int ticksPerLayer(int wanted) {
         return this.layerStarts.isEmpty() ? 0 : Math.min(wanted, Math.max(1, MAX_WAIT_TICKS / this.layerStarts.size()));
      }
   }

   private enum Kind {
      INERT,
      STRICT,
      FIXED
   }

   /** @param box null for commands that are not a plain setblock or fill */
   private record Cmd(String raw, Box box, String state, Kind kind) {
   }

   /** @param inert whether the block this box is filled with is a plain full block; asked only for commands without strict */
   public static Result arrange(List<String> commands, Predicate<Box> inert) {
      List<Cmd> parsed = new ArrayList<>(commands.size());
      for (String command : commands) {
         parsed.add(parse(command, inert));
      }

      List<Cmd> out = new ArrayList<>(commands.size());
      int extraLeft = MAX_EXTRA_COMMANDS;
      for (int i = 0; i < parsed.size(); ) {
         Kind kind = parsed.get(i).kind();
         int end = i + 1;
         while (end < parsed.size() && parsed.get(end).kind() == kind) {
            end++;
         }

         List<Cmd> run = parsed.subList(i, end);
         if (kind == Kind.FIXED || !disjoint(run)) {
            out.addAll(run);
         } else {
            List<Cmd> layers = new ArrayList<>();
            for (Cmd cmd : run) {
               int height = cmd.box().maxY() - cmd.box().minY();
               if (height > 0 && height <= extraLeft) {
                  extraLeft -= height;
                  slice(cmd, layers);
               } else {
                  layers.add(cmd);
               }
            }

            layers.sort(Comparator.comparingInt(c -> c.box().minY()));
            out.addAll(layers);
         }

         i = end;
      }

      List<String> result = new ArrayList<>(out.size());
      List<Integer> starts = new ArrayList<>();
      Cmd before = null;
      for (Cmd cmd : out) {
         if (before != null && before.box() != null && cmd.box() != null && !air(cmd) && !air(before)
            && cmd.box().minY() > before.box().minY()) {
            starts.add(result.size());
         }

         before = cmd;
         result.add(cmd.raw());
      }

      return new Result(result, starts);
   }

   private static boolean air(Cmd cmd) {
      return cmd.state().equals("minecraft:air") || cmd.state().equals("air");
   }

   private static Cmd parse(String raw, Predicate<Box> inert) {
      String[] t = raw.split(" ", -1);
      boolean fill = t[0].equals("fill");
      int coordinates = fill ? 6 : 3;
      boolean strict = t.length == coordinates + 3 && t[t.length - 1].equals("strict");
      if (!fill && !t[0].equals("setblock") || t.length != coordinates + 2 && !strict) {
         return new Cmd(raw, null, "", Kind.FIXED);
      }

      int[] n = new int[6];
      try {
         for (int i = 0; i < 6; i++) {
            n[i] = Integer.parseInt(t[1 + i % coordinates]);
         }
      } catch (NumberFormatException e) {
         return new Cmd(raw, null, "", Kind.FIXED);
      }

      String state = t[1 + coordinates];
      Box box = new Box(Math.min(n[0], n[3]), Math.min(n[1], n[4]), Math.min(n[2], n[5]),
         Math.max(n[0], n[3]), Math.max(n[1], n[4]), Math.max(n[2], n[5]));
      return new Cmd(raw, box, state, strict ? Kind.STRICT : inert.test(box) ? Kind.INERT : Kind.FIXED);
   }

   private static void slice(Cmd cmd, List<Cmd> out) {
      Box b = cmd.box();
      String tail = " " + cmd.state() + (cmd.kind() == Kind.STRICT ? " strict" : "");
      for (int y = b.minY(); y <= b.maxY(); y++) {
         String raw = b.minX() == b.maxX() && b.minZ() == b.maxZ()
            ? "setblock " + b.minX() + " " + y + " " + b.minZ() + tail
            : "fill " + b.minX() + " " + y + " " + b.minZ() + " " + b.maxX() + " " + y + " " + b.maxZ() + tail;
         out.add(new Cmd(raw, new Box(b.minX(), y, b.minZ(), b.maxX(), y, b.maxZ()), cmd.state(), cmd.kind()));
      }
   }

   private static boolean disjoint(List<Cmd> run) {
      long cells = 0;
      for (Cmd cmd : run) {
         cells += cmd.box().volume();
      }

      if (cells > MAX_CELLS) {
         return false;
      }

      Set<Cell> seen = new HashSet<>((int)(cells * 1.4));
      for (Cmd cmd : run) {
         Box b = cmd.box();
         for (int y = b.minY(); y <= b.maxY(); y++) {
            for (int z = b.minZ(); z <= b.maxZ(); z++) {
               for (int x = b.minX(); x <= b.maxX(); x++) {
                  if (!seen.add(new Cell(x, y, z))) {
                     return false;
                  }
               }
            }
         }
      }

      return true;
   }

   private record Cell(int x, int y, int z) {
   }
}
