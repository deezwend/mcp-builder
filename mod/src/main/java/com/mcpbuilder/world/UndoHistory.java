package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Map;
import java.util.function.IntSupplier;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;

public final class UndoHistory {
   private final Deque<UndoHistory.Entry> entries = new ArrayDeque<>();
   private final IntSupplier capacity;
   private int nextId = 1;

   public UndoHistory(IntSupplier capacity) {
      this.capacity = capacity;
   }

   public int push(String label, ResourceKey<Level> dimension, Map<BlockPos, BlockState> previous) {
      if (this.capacity.getAsInt() <= 0) {
         return -1;
      }

      UndoHistory.Entry entry = new UndoHistory.Entry(this.nextId++, label, dimension, previous);
      this.entries.push(entry);

      while (this.entries.size() > this.capacity.getAsInt()) {
         this.entries.removeLast();
      }

      return entry.id();
   }

   /** Whether a build still in the history changed this position. */
   public boolean placed(ResourceKey<Level> dimension, BlockPos pos) {
      for (UndoHistory.Entry e : this.entries) {
         if (e.dimension().equals(dimension) && e.previous().containsKey(pos)) {
            return true;
         }
      }

      return false;
   }

   public UndoHistory.Entry pop() {
      return this.entries.poll();
   }

   public JsonArray list() {
      JsonArray arr = new JsonArray();

      for (UndoHistory.Entry e : this.entries) {
         JsonObject o = new JsonObject();
         o.addProperty("undo_id", e.id());
         o.addProperty("label", e.label());
         o.addProperty("dimension", e.dimension().identifier().toString());
         o.addProperty("blocks", e.previous().size());
         arr.add(o);
      }

      return arr;
   }

   public record Entry(int id, String label, ResourceKey<Level> dimension, Map<BlockPos, BlockState> previous) {
   }
}
