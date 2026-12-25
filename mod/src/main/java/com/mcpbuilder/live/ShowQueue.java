package com.mcpbuilder.live;

import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Decorative commands waiting for their turn. There is one shared limit per tick for everything the mod sends by
 * itself: a decorative command takes the place of a build command, it is never sent on top. During a build at most
 * one goes out every {@link #BUILD_INTERVAL} ticks, so decoration costs a build a few percent at most.
 *
 * <p>Each command has a slot. A newer command for the same slot replaces the waiting one, so progress that is
 * already out of date is never sent, and the queue cannot grow without limit.
 */
public final class ShowQueue {
   public static final int BUILD_INTERVAL = 10;
   /** Between builds there is nothing to slow down, but the server still counts packets. */
   public static final int IDLE_INTERVAL = 2;
   public static final int CAPACITY = 32;
   private final Map<String, Item> waiting = new LinkedHashMap<>();
   private long nextAt;

   /** @param essential cleaning up, e.g. taking the boss bar away: never dropped and sent first */
   public record Item(String slot, String command, long expiresAt, boolean essential) {
   }

   /** Returns false when the queue is full and the command was dropped. */
   public boolean offer(String slot, String command, long expiresAt) {
      return this.put(new Item(slot, command, expiresAt, false));
   }

   public void offerEssential(String slot, String command) {
      this.put(new Item(slot, command, Long.MAX_VALUE, true));
   }

   private boolean put(Item item) {
      if (!item.essential() && !this.waiting.containsKey(item.slot()) && this.waiting.size() >= CAPACITY) {
         return false;
      }

      this.waiting.put(item.slot(), item);
      return true;
   }

   /** Drops what waits in slots that start with this. */
   public void drop(String slotPrefix) {
      this.waiting.keySet().removeIf(slot -> slot.startsWith(slotPrefix));
   }

   public void clear() {
      this.waiting.clear();
      this.nextAt = 0;
   }

   public int size() {
      return this.waiting.size();
   }

   /**
    * The decorative command to send this tick, or null.
    *
    * @param building build commands are waiting too
    */
   public Item poll(long tick, boolean building) {
      this.waiting.values().removeIf(item -> item.expiresAt() < tick);
      if (this.waiting.isEmpty() || tick < this.nextAt) {
         return null;
      }

      Item chosen = null;
      for (Item item : this.waiting.values()) {
         if (chosen == null || item.essential() && !chosen.essential()) {
            chosen = item;
         }
      }

      this.waiting.remove(chosen.slot());
      this.nextAt = tick + (building ? BUILD_INTERVAL : IDLE_INTERVAL);
      return chosen;
   }

   /** How many build commands may go out in a tick in which this many decorative ones did. */
   public static int buildAllowance(int commandsPerTick, int decorative) {
      return Math.max(0, commandsPerTick - decorative);
   }

   @Override
   public String toString() {
      StringBuilder out = new StringBuilder();
      Iterator<Item> it = this.waiting.values().iterator();
      while (it.hasNext()) {
         out.append(it.next().slot()).append(it.hasNext() ? ", " : "");
      }

      return out.toString();
   }
}
