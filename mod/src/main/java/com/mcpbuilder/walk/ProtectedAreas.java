package com.mcpbuilder.walk;

import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Cells that later builds must leave open: stair headroom, doorways, corridors. Kept per world and
 * dimension in a JSON file so they survive a game restart. All access happens on the client thread.
 */
public final class ProtectedAreas {
   /** Either a box (from/to, whole cells) or single cells given as {x, y, z, clearPercent}. */
   public static final class Zone {
      public String name;
      public int[] from;
      public int[] to;
      public List<int[]> cells;
      /** Undo entry of this game session that created the zone; forgotten on restart. */
      public transient int undoId = -1;

      public static Zone box(String name, int[] a, int[] b) {
         Zone z = new Zone();
         z.name = name;
         z.from = new int[]{Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.min(a[2], b[2])};
         z.to = new int[]{Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.max(a[2], b[2])};
         return z;
      }

      public static Zone cells(String name, List<int[]> cells) {
         Zone z = new Zone();
         z.name = name;
         z.cells = cells;
         return z;
      }

      public long size() {
         return this.cells != null
            ? this.cells.size()
            : (long)(this.to[0] - this.from[0] + 1) * (this.to[1] - this.from[1] + 1) * (this.to[2] - this.from[2] + 1);
      }

      private double clearAt(int x, int y, int z) {
         if (this.from != null) {
            return x >= this.from[0] && x <= this.to[0] && y >= this.from[1] && y <= this.to[1] && z >= this.from[2] && z <= this.to[2] ? 1.0 : 0.0;
         }

         double clear = 0.0;

         for (int[] c : this.cells) {
            if (c[0] == x && c[1] == y && c[2] == z) {
               clear = Math.max(clear, c[3] / 100.0);
            }
         }

         return clear;
      }
   }

   public record Need(String zone, double clear) {
   }

   private final Path file;
   private final Map<String, List<Zone>> worlds = new HashMap<>();

   public ProtectedAreas(Path file) {
      this.file = file;
      if (file != null && Files.isRegularFile(file)) {
         try {
            Map<String, List<Zone>> loaded = new Gson()
               .fromJson(Files.readString(file, StandardCharsets.UTF_8), new TypeToken<Map<String, List<Zone>>>() {}.getType());
            if (loaded != null) {
               loaded.forEach((key, zones) -> this.worlds.put(key, new ArrayList<>(zones)));
            }
         } catch (IOException | RuntimeException e) {
            // Keep the unreadable file for the user instead of overwriting it with an empty one.
            try {
               Files.move(file, file.resolveSibling(file.getFileName() + ".broken"), StandardCopyOption.REPLACE_EXISTING);
            } catch (IOException ignored) {
               // Nothing else to do; the next save replaces it.
            }
         }
      }
   }

   public List<Zone> zones(String world) {
      return this.worlds.getOrDefault(world, List.of());
   }

   /** Adds a zone, replacing one with the same name. */
   public void add(String world, Zone zone) {
      List<Zone> zones = this.worlds.computeIfAbsent(world, k -> new ArrayList<>());
      zones.removeIf(z -> z.name.equals(zone.name));
      zones.add(zone);
      this.save();
   }

   public int remove(String world, String name) {
      return this.removeIf(world, z -> z.name.equals(name));
   }

   public int removeByUndo(String world, int undoId) {
      return this.removeIf(world, z -> z.undoId == undoId);
   }

   public int clear(String world) {
      return this.removeIf(world, z -> true);
   }

   private int removeIf(String world, java.util.function.Predicate<Zone> which) {
      List<Zone> zones = this.worlds.get(world);
      if (zones == null) {
         return 0;
      }

      int before = zones.size();
      zones.removeIf(which);
      if (zones.size() != before) {
         this.save();
      }

      return before - zones.size();
   }

   /** Returns a lookup for many positions; built once per plan so large builds stay fast. */
   public Lookup lookup(String world) {
      Map<String, Need> cells = new HashMap<>();
      List<Zone> boxes = new ArrayList<>();

      for (Zone zone : this.zones(world)) {
         if (zone.from != null) {
            boxes.add(zone);
         } else {
            for (int[] c : zone.cells) {
               String key = c[0] + "," + c[1] + "," + c[2];
               Need old = cells.get(key);
               if (old == null || c[3] / 100.0 > old.clear()) {
                  cells.put(key, new Need(zone.name, c[3] / 100.0));
               }
            }
         }
      }

      return (x, y, z) -> {
         for (Zone box : boxes) {
            if (box.clearAt(x, y, z) > 0) {
               return new Need(box.name, 1.0);
            }
         }

         return cells.isEmpty() ? null : cells.get(x + "," + y + "," + z);
      };
   }

   public interface Lookup {
      Need at(int x, int y, int z);
   }

   private void save() {
      if (this.file == null) {
         return;
      }

      try {
         Files.createDirectories(this.file.getParent());
         Path temp = this.file.resolveSibling(this.file.getFileName() + ".tmp");
         Files.writeString(temp, new Gson().toJson(this.worlds), StandardCharsets.UTF_8);
         Files.move(temp, this.file, StandardCopyOption.REPLACE_EXISTING);
      } catch (IOException e) {
         throw new IllegalStateException("Could not save protected areas to " + this.file + ": " + e.getMessage(), e);
      }
   }
}
