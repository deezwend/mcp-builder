package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.Reader;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.IntSupplier;
import java.util.stream.Stream;
import java.util.zip.GZIPInputStream;
import java.util.zip.GZIPOutputStream;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.level.block.state.BlockState;

/**
 * What the builds changed, newest first. An entry belongs to one world (server and dimension): the same
 * coordinates somewhere else are different blocks. With a folder, every entry is also a file there and the
 * history is still there after the game was closed.
 */
public final class UndoHistory {
   /** Summons that follow each other within this time are one step, so a hundred of them do not push out the builds. */
   public static final long SUMMON_MERGE_MILLIS = 120_000L;
   private static final String SUFFIX = ".json.gz";

   private final Deque<UndoHistory.Entry> entries = new ArrayDeque<>();
   private final IntSupplier capacity;
   private final Path folder;
   /** Files are written one after another, off the game thread. */
   private final ExecutorService disk;
   private int nextId = 1;

   public UndoHistory(IntSupplier capacity) {
      this(capacity, null);
   }

   public UndoHistory(IntSupplier capacity, Path folder) {
      this.capacity = capacity;
      this.folder = folder;
      this.disk = folder == null ? null : Executors.newSingleThreadExecutor(task -> {
         Thread thread = new Thread(task, "mcpbuilder-undo");
         thread.setDaemon(true);
         return thread;
      });
      if (folder != null) {
         this.load();
      }
   }

   public int push(String label, String world, Map<BlockPos, BlockState> previous, Map<BlockPos, BlockState> placed,
                   Map<BlockPos, String> data) {
      return this.push(label, world, previous, placed, data, Map.of(), List.of(), Map.of());
   }

   /**
    * @param previous   what stood at each position before
    * @param placed     what the build put there, to notice later that somebody else changed it
    * @param data       block entity data (SNBT) to give back together with the old blocks
    * @param placedData block entity data the operation itself put into the world; undoing it loses nothing
    * @param entities   entities the operation created; undo removes them
    * @param moved      entities the operation moved, with the place they came from; undo sends them back
    */
   public int push(String label, String world, Map<BlockPos, BlockState> previous, Map<BlockPos, BlockState> placed,
                   Map<BlockPos, String> data, Map<BlockPos, String> placedData, List<UUID> entities, Map<UUID, double[]> moved) {
      return this.add(new UndoHistory.Entry(this.nextId, label, world, previous, placed, data, placedData, new ArrayList<>(entities),
         moved, System.currentTimeMillis()));
   }

   /** Records entities a summon created. Returns the undo id, or -1 with the history switched off. */
   public int pushEntities(String world, List<UUID> entities, long now) {
      UndoHistory.Entry top = this.entries.peek();
      if (top != null && top.label().startsWith("summon (") && top.world().equals(world) && now - top.at() < SUMMON_MERGE_MILLIS) {
         List<UUID> all = new ArrayList<>(top.entities());
         all.addAll(entities);
         UndoHistory.Entry merged = new UndoHistory.Entry(top.id(), "summon (" + all.size() + ")", world, Map.of(), Map.of(), Map.of(),
            Map.of(), all, Map.of(), now);
         this.entries.pop();
         this.entries.push(merged);
         this.save(merged);
         return top.id();
      }

      return this.add(new UndoHistory.Entry(this.nextId, "summon (" + entities.size() + ")", world, Map.of(), Map.of(), Map.of(), Map.of(),
         new ArrayList<>(entities), Map.of(), now));
   }

   private int add(UndoHistory.Entry entry) {
      if (this.capacity.getAsInt() <= 0) {
         return -1;
      }

      this.nextId++;
      this.entries.push(entry);
      this.save(entry);

      while (this.entries.size() > this.capacity.getAsInt()) {
         this.delete(this.entries.removeLast());
      }

      return entry.id();
   }

   /** Whether a build still in the history changed this position. */
   public boolean placed(String world, BlockPos pos) {
      for (UndoHistory.Entry e : this.entries) {
         if (e.world().equals(world) && e.previous().containsKey(pos)) {
            return true;
         }
      }

      return false;
   }

   /** The newest entries without removing them: everything that can refuse an undo is checked on these first. */
   public List<UndoHistory.Entry> peek(int count) {
      List<UndoHistory.Entry> out = new ArrayList<>();
      Iterator<UndoHistory.Entry> it = this.entries.iterator();

      while (it.hasNext() && out.size() < count) {
         out.add(it.next());
      }

      return out;
   }

   public UndoHistory.Entry find(int id) {
      for (UndoHistory.Entry e : this.entries) {
         if (e.id() == id) {
            return e;
         }
      }

      return null;
   }

   /** Newer entries in the same world that changed some of the same blocks: they have to be undone first. */
   public List<UndoHistory.Entry> newerTouching(UndoHistory.Entry entry) {
      List<UndoHistory.Entry> out = new ArrayList<>();

      for (UndoHistory.Entry e : this.entries) {
         if (e.id() == entry.id()) {
            break;
         }

         if (e.world().equals(entry.world()) && e.previous().keySet().stream().anyMatch(entry.previous()::containsKey)) {
            out.add(e);
         }
      }

      return out;
   }

   public void remove(UndoHistory.Entry entry) {
      this.entries.removeIf(e -> e.id() == entry.id());
      this.delete(entry);
   }

   /** Puts back an entry whose undo did not run to the end, in its old place. */
   public void restore(UndoHistory.Entry entry) {
      List<UndoHistory.Entry> all = new ArrayList<>(this.entries);
      all.removeIf(e -> e.id() == entry.id());
      int at = 0;

      while (at < all.size() && all.get(at).id() > entry.id()) {
         at++;
      }

      all.add(at, entry);
      this.entries.clear();
      this.entries.addAll(all);
      this.save(entry);
   }

   public JsonArray list() {
      JsonArray arr = new JsonArray();
      DateTimeFormatter clock = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm").withZone(ZoneId.systemDefault());

      for (UndoHistory.Entry e : this.entries) {
         JsonObject o = new JsonObject();
         o.addProperty("undo_id", e.id());
         o.addProperty("label", e.label());
         o.addProperty("dimension", e.world().substring(e.world().lastIndexOf('|') + 1));
         o.addProperty("blocks", e.previous().size());
         if (!e.entities().isEmpty() || !e.moved().isEmpty()) {
            o.addProperty("entities", e.entities().size() + e.moved().size());
         }

         o.addProperty("when", clock.format(Instant.ofEpochMilli(e.at())));
         BlockPos first = e.previous().keySet().stream().findFirst().orElse(null);
         if (first != null) {
            o.addProperty("at", first.getX() + " " + first.getY() + " " + first.getZ());
         }

         arr.add(o);
      }

      return arr;
   }

   /** Waits until everything handed to the disk so far is written. For tests. */
   public void flush() throws Exception {
      if (this.disk != null) {
         this.disk.submit(() -> {
         }).get();
      }
   }

   private Path file(int id) {
      return this.folder.resolve(id + SUFFIX);
   }

   private void save(UndoHistory.Entry entry) {
      if (this.folder == null) {
         return;
      }

      this.disk.execute(() -> {
         try {
            Files.createDirectories(this.folder);
            Path part = this.folder.resolve(entry.id() + ".part");
            try (Writer out = new OutputStreamWriter(new GZIPOutputStream(Files.newOutputStream(part)), StandardCharsets.UTF_8)) {
               out.write(toJson(entry).toString());
            }

            Files.move(part, this.file(entry.id()), StandardCopyOption.REPLACE_EXISTING);
         } catch (IOException | RuntimeException e) {
            // The entry still works until the game is closed.
            System.err.println("MCP Builder: could not save undo entry " + entry.id() + ": " + e);
         }
      });
   }

   private void delete(UndoHistory.Entry entry) {
      if (this.folder == null) {
         return;
      }

      this.disk.execute(() -> {
         try {
            Files.deleteIfExists(this.file(entry.id()));
         } catch (IOException e) {
            System.err.println("MCP Builder: could not delete undo entry " + entry.id() + ": " + e);
         }
      });
   }

   private void load() {
      if (!Files.isDirectory(this.folder)) {
         return;
      }

      List<UndoHistory.Entry> found = new ArrayList<>();
      try (Stream<Path> files = Files.list(this.folder)) {
         for (Path path : files.filter(p -> p.getFileName().toString().endsWith(SUFFIX)).toList()) {
            try (Reader in = new InputStreamReader(new GZIPInputStream(Files.newInputStream(path)), StandardCharsets.UTF_8)) {
               found.add(fromJson(JsonParser.parseReader(in).getAsJsonObject()));
            } catch (IOException | RuntimeException | CommandSyntaxException e) {
               // A damaged file, or blocks this version of the game no longer knows. Left where it is.
               System.err.println("MCP Builder: could not read undo entry " + path + ": " + e);
            }
         }
      } catch (IOException e) {
         System.err.println("MCP Builder: could not read the undo history: " + e);
      }

      found.sort(Comparator.comparingInt(UndoHistory.Entry::id).reversed());
      this.entries.addAll(found);
      this.nextId = found.isEmpty() ? 1 : found.get(0).id() + 1;
   }

   private static JsonObject toJson(UndoHistory.Entry entry) {
      JsonObject o = new JsonObject();
      o.addProperty("id", entry.id());
      o.addProperty("label", entry.label());
      o.addProperty("world", entry.world());
      o.addProperty("at", entry.at());
      Map<BlockState, Integer> palette = new LinkedHashMap<>();
      o.add("previous", states(entry.previous(), palette));
      o.add("placed", states(entry.placed(), palette));
      JsonArray names = new JsonArray();
      palette.keySet().forEach(state -> names.add(BlockStateParser.serialize(state)));
      o.add("palette", names);
      o.add("data", texts(entry.data()));
      o.add("placed_data", texts(entry.placedData()));
      JsonArray entities = new JsonArray();
      entry.entities().forEach(id -> entities.add(id.toString()));
      o.add("entities", entities);
      JsonObject moved = new JsonObject();
      entry.moved().forEach((id, from) -> {
         JsonArray at = new JsonArray();
         for (double v : from) {
            at.add(v);
         }

         moved.add(id.toString(), at);
      });
      o.add("moved", moved);
      return o;
   }

   /** x, y, z, palette index, four numbers per block. */
   private static JsonArray states(Map<BlockPos, BlockState> blocks, Map<BlockState, Integer> palette) {
      JsonArray out = new JsonArray();
      blocks.forEach((pos, state) -> {
         out.add(pos.getX());
         out.add(pos.getY());
         out.add(pos.getZ());
         out.add(palette.computeIfAbsent(state, s -> palette.size()));
      });
      return out;
   }

   private static JsonArray texts(Map<BlockPos, String> values) {
      JsonArray out = new JsonArray();
      values.forEach((pos, text) -> {
         JsonArray row = new JsonArray();
         row.add(pos.getX());
         row.add(pos.getY());
         row.add(pos.getZ());
         row.add(text);
         out.add(row);
      });
      return out;
   }

   private static UndoHistory.Entry fromJson(JsonObject o) throws CommandSyntaxException {
      List<BlockState> palette = new ArrayList<>();
      for (JsonElement name : o.getAsJsonArray("palette")) {
         palette.add(BlockStateParser.parseForBlock(BuiltInRegistries.BLOCK, name.getAsString(), false).blockState());
      }

      List<UUID> entities = new ArrayList<>();
      o.getAsJsonArray("entities").forEach(id -> entities.add(UUID.fromString(id.getAsString())));
      Map<UUID, double[]> moved = new LinkedHashMap<>();
      o.getAsJsonObject("moved").entrySet().forEach(e -> {
         JsonArray at = e.getValue().getAsJsonArray();
         double[] vals = new double[at.size()];
         for (int j = 0; j < at.size(); j++) {
            vals[j] = at.get(j).getAsDouble();
         }
         moved.put(UUID.fromString(e.getKey()), vals);
      });
      return new UndoHistory.Entry(o.get("id").getAsInt(), o.get("label").getAsString(), o.get("world").getAsString(),
         states(o.getAsJsonArray("previous"), palette), states(o.getAsJsonArray("placed"), palette),
         texts(o.getAsJsonArray("data")), texts(o.getAsJsonArray("placed_data")), entities, moved, o.get("at").getAsLong());
   }

   private static Map<BlockPos, BlockState> states(JsonArray flat, List<BlockState> palette) {
      Map<BlockPos, BlockState> out = new LinkedHashMap<>();
      for (int i = 0; i < flat.size(); i += 4) {
         out.put(new BlockPos(flat.get(i).getAsInt(), flat.get(i + 1).getAsInt(), flat.get(i + 2).getAsInt()),
            palette.get(flat.get(i + 3).getAsInt()));
      }

      return out;
   }

   private static Map<BlockPos, String> texts(JsonArray rows) {
      Map<BlockPos, String> out = new HashMap<>();
      for (JsonElement e : rows) {
         JsonArray row = e.getAsJsonArray();
         out.put(new BlockPos(row.get(0).getAsInt(), row.get(1).getAsInt(), row.get(2).getAsInt()), row.get(3).getAsString());
      }

      return out;
   }

   public record Entry(int id, String label, String world, Map<BlockPos, BlockState> previous, Map<BlockPos, BlockState> placed,
                       Map<BlockPos, String> data, Map<BlockPos, String> placedData, List<UUID> entities, Map<UUID, double[]> moved,
                       long at) {
   }
}
