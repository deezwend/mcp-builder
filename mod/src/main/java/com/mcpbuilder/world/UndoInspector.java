package com.mcpbuilder.world;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;

/**
 * What undoing history entries would meet in the world, without undoing anything. The walk over the entries is the
 * one the undo tool makes: newest first, older entries judged against the world as the newer ones will have left it.
 */
public final class UndoInspector {
   private UndoInspector() {
   }

   public enum Kind {
      /** Still what the operation placed. */
      UNCHANGED,
      /** Already what undo would put back. */
      ALREADY_RESTORED,
      /** Somebody's block: undo refuses unless told to keep or overwrite. */
      FOREIGN,
      /** Same block as placed, other properties (opened, turned, connected). Undo overwrites it without asking. */
      SAME_BLOCK_STATE_CHANGED,
      /** Same block as before the operation, but neither the old nor the placed state. Overwritten without asking. */
      PREVIOUS_BLOCK_STATE_CHANGED,
      /** A block the game turns the placed one into (grass to dirt, copper oxidizing). Overwritten without asking. */
      SAME_MATERIAL,
      /** Broken since. Undo puts the old block there. */
      REMOVED_SINCE,
      /** Water, grass or something else that counts as replaceable is there now. Overwritten without asking. */
      REPLACEABLE_SINCE,
      /** The history has no record of what was placed, so a later change cannot be recognised. */
      UNKNOWN_PLACED,
      /** Not loaded on this client: nothing can be said, and undo would still send its command. */
      UNLOADED
   }

   /**
    * @param now        null when unloaded
    * @param restored   undo would set this cell
    * @param firstTouch no newer entry of this undo restores the cell first, so now is what stands in the world
    */
   public record Cell(BlockPos pos, Kind kind, BlockState now, BlockState placed, BlockState before, boolean restored, boolean firstTouch) {
   }

   public record EntryReport(UndoHistory.Entry entry, List<Cell> cells) {
   }

   public static Kind classify(BlockState now, BlockState placed, BlockState before) {
      if (now == null) {
         return Kind.UNLOADED;
      }

      if (now == before) {
         return Kind.ALREADY_RESTORED;
      }

      if (placed == null) {
         return Kind.UNKNOWN_PLACED;
      }

      if (now == placed) {
         return Kind.UNCHANGED;
      }

      if (UndoRules.changedByOthers(now, placed, before)) {
         return Kind.FOREIGN;
      }

      if (now.getBlock() == placed.getBlock()) {
         return Kind.SAME_BLOCK_STATE_CHANGED;
      }

      if (now.getBlock() == before.getBlock()) {
         return Kind.PREVIOUS_BLOCK_STATE_CHANGED;
      }

      if (now.isAir()) {
         return Kind.REMOVED_SINCE;
      }

      return now.canBeReplaced() ? Kind.REPLACEABLE_SINCE : Kind.SAME_MATERIAL;
   }

   /**
    * @param entries   newest first, as UndoHistory.peek returns them
    * @param overwrite as with changed=overwrite: foreign blocks are restored too
    */
   public static List<EntryReport> inspect(List<UndoHistory.Entry> entries, WorldView world, boolean overwrite) {
      Map<BlockPos, BlockState> after = new HashMap<>();
      List<EntryReport> out = new ArrayList<>();

      for (UndoHistory.Entry entry : entries) {
         List<Cell> cells = new ArrayList<>(entry.previous().size());
         entry.previous().forEach((pos, before) -> {
            boolean first = !after.containsKey(pos);
            BlockState now = !first ? after.get(pos) : world.isLoaded(pos) ? world.get(pos) : null;
            BlockState placed = entry.placed().get(pos);
            Kind kind = classify(now, placed, before);
            // The same test as the undo tool, which also asks it of a cell that already looks restored.
            boolean foreign = now != null && placed != null && UndoRules.changedByOthers(now, placed, before);
            boolean restored = !foreign || overwrite;
            cells.add(new Cell(pos, kind, now, placed, before, restored, first));
            if (restored) {
               after.put(pos, before);
            }
         });
         out.add(new EntryReport(entry, cells));
      }

      return out;
   }

   public enum ContainerFate {
      /** Nothing in a container can be lost here. */
      NONE,
      /** The container goes away; the undo tool asks the server what is in it and refuses if it holds items. */
      GUARDED
   }

   /** A state-only turn retains inventory, but replaying recorded data clears even an identical block. */
   public static boolean resetsInventory(UndoHistory.Entry entry, BlockPos pos, BlockState now, BlockState before) {
      return now != null && (now.getBlock() != before.getBlock()
         || entry.placedData().containsKey(pos) || entry.data().containsKey(pos));
   }

   public static ContainerFate containerFate(Cell cell, UndoHistory.Entry entry, boolean holdsItems) {
      return holdsItems && cell.restored && resetsInventory(entry, cell.pos, cell.now, cell.before)
         ? ContainerFate.GUARDED : ContainerFate.NONE;
   }

   /** "open: true -> false" for every property two states of the same block differ in; empty for different blocks. */
   public static List<String> propertyChanges(BlockState from, BlockState to) {
      if (from == null || to == null || from.getBlock() != to.getBlock()) {
         return List.of();
      }

      List<String> out = new ArrayList<>();
      Set<Property<?>> properties = new HashSet<>(from.getProperties());
      for (Property<?> p : properties) {
         String a = value(from, p);
         String b = value(to, p);
         if (!a.equals(b)) {
            out.add(p.getName() + ": " + a + " -> " + b);
         }
      }

      out.sort(null);
      return out;
   }

   private static <T extends Comparable<T>> String value(BlockState state, Property<T> property) {
      return property.getName(state.getValue(property));
   }
}
