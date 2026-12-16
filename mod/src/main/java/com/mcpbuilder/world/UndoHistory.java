package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.IntSupplier;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;

/**
 * What the builds of this session changed, newest first. An entry belongs to one world (server and dimension):
 * the same coordinates somewhere else are different blocks.
 */
public final class UndoHistory {
   /** Summons that follow each other within this time are one step, so a hundred of them do not push out the builds. */
   public static final long SUMMON_MERGE_MILLIS = 120_000L;

   private final Deque<UndoHistory.Entry> entries = new ArrayDeque<>();
   private final IntSupplier capacity;
   private int nextId = 1;

   public UndoHistory(IntSupplier capacity) {
      this.capacity = capacity;
   }

   /**
    * @param previous what stood at each position before
    * @param placed   what the build put there, to notice later that somebody else changed it
    * @param data     block entity data (SNBT) to give back together with the old blocks
    */
   public int push(String label, String world, Map<BlockPos, BlockState> previous, Map<BlockPos, BlockState> placed,
                   Map<BlockPos, String> data) {
      return this.add(new UndoHistory.Entry(this.nextId, label, world, previous, placed, data, new ArrayList<>(), 0L));
   }

   /** Records entities a summon created. Returns the undo id, or -1 with the history switched off. */
   public int pushEntities(String world, List<UUID> entities, long now) {
      UndoHistory.Entry top = this.entries.peek();
      if (top != null && top.previous().isEmpty() && !top.entities().isEmpty() && top.world().equals(world)
         && now - top.at() < SUMMON_MERGE_MILLIS) {
         List<UUID> all = new ArrayList<>(top.entities());
         all.addAll(entities);
         this.entries.pop();
         this.entries.push(new UndoHistory.Entry(top.id(), "summon (" + all.size() + ")", world, Map.of(), Map.of(), Map.of(), all, now));
         return top.id();
      }

      return this.add(new UndoHistory.Entry(this.nextId, "summon (" + entities.size() + ")", world, Map.of(), Map.of(), Map.of(),
         new ArrayList<>(entities), now));
   }

   private int add(UndoHistory.Entry entry) {
      if (this.capacity.getAsInt() <= 0) {
         return -1;
      }

      this.nextId++;
      this.entries.push(entry);

      while (this.entries.size() > this.capacity.getAsInt()) {
         this.entries.removeLast();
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

   public void remove(UndoHistory.Entry entry) {
      this.entries.removeIf(e -> e.id() == entry.id());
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
   }

   public JsonArray list() {
      JsonArray arr = new JsonArray();

      for (UndoHistory.Entry e : this.entries) {
         JsonObject o = new JsonObject();
         o.addProperty("undo_id", e.id());
         o.addProperty("label", e.label());
         o.addProperty("dimension", e.world().substring(e.world().lastIndexOf('|') + 1));
         o.addProperty("blocks", e.previous().size());
         if (!e.entities().isEmpty()) {
            o.addProperty("entities", e.entities().size());
         }

         arr.add(o);
      }

      return arr;
   }

   public record Entry(int id, String label, String world, Map<BlockPos, BlockState> previous, Map<BlockPos, BlockState> placed,
                       Map<BlockPos, String> data, List<UUID> entities, long at) {
   }
}
