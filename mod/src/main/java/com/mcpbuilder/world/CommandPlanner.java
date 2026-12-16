package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mcpbuilder.mcp.ToolException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.Map.Entry;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.TransparentBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BedPart;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.Fluids;

public final class CommandPlanner {
   private static final int MAX_FILL_VOLUME = 32768;
   private static final int MAX_COMMAND_LENGTH = 256;
   private static final int PHASE_CONNECTED = 3;

   private CommandPlanner() {
   }

   public static CommandPlanner.Plan plan(WorldView world, Map<BlockPos, CommandPlanner.Target> wanted, CommandPlanner.Options opt) {
      Map<BlockPos, CommandPlanner.Target> work = new LinkedHashMap<>(wanted);
      int addedParts = 0;
      if (opt.multipart) {
         Map<BlockPos, CommandPlanner.Target> extra = new LinkedHashMap<>();

         for (Entry<BlockPos, CommandPlanner.Target> e : work.entrySet()) {
            BlockState state = e.getValue().state();
            BlockPos partPos = otherPartPos(e.getKey(), state);
            if (partPos == null) {
               continue;
            }

            // Air written into the second cell (a '.' above a door in a blueprint) is room for the other half, not
            // a wish for half a door: the game keeps a lone half that a command put there.
            CommandPlanner.Target there = work.get(partPos);
            if (there == null || there.state().isAir()) {
               extra.put(partPos, otherPart(e.getValue()));
            }
         }

         addedParts = extra.size();
         work.putAll(extra);
      }

      if (work.size() > opt.maxBlocks) {
         throw new ToolException("Too many blocks in one call: " + work.size() + " (limit " + opt.maxBlocks + "). Split the build into several calls.");
      }

      int skippedFilter = 0;
      int skippedUnloaded = 0;
      int unchanged = 0;
      Map<BlockPos, CommandPlanner.Target> filtered = new LinkedHashMap<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : work.entrySet()) {
         BlockPos pos = e.getKey();
         if (world.isLoaded(pos)) {
            BlockState existing = world.get(pos);
            if (opt.replaceFilter != null && !opt.replaceFilter.test(existing)) {
               skippedFilter++;
            } else {
               CommandPlanner.Target target = e.getValue();
               if (!opt.autoConnect) {
                  target = new CommandPlanner.Target(target.state(), null);
               }

               if (opt.autoWaterlog && target.state().hasProperty(BlockStateProperties.WATERLOGGED) && existing.getFluidState().isSourceOfType(Fluids.WATER)) {
                  target = new CommandPlanner.Target((BlockState)target.state().setValue(BlockStateProperties.WATERLOGGED, true), target.explicit())
                     .withProperty(BlockStateProperties.WATERLOGGED.getName());
               }

               filtered.put(pos, target);
            }
         } else {
            skippedUnloaded++;
         }
      }

      List<String> incomplete = opt.multipart ? incompleteParts(world, filtered) : List.of();

      // Before connecting: a wall beside a slab that turns double has to see the double slab.
      GapRules.Outcome gaps = GapRules.apply(world, filtered, opt.gapFix, opt.ownedByUs, opt.replaceFilter);

      List<DoorRules.Fix> doors = opt.autoConnect ? DoorRules.apply(world, filtered) : List.of();

      // After the doors and gaps: a step is judged against the floors and doorways as they will be.
      List<StairRules.Fix> stairs = opt.autoConnect && opt.stairFix ? StairRules.apply(world, filtered) : List.of();

      // What this build itself places. Connecting also adds neighbours whose shape changes, and the rules
      // below must not treat those as theirs to rework.
      Set<BlockPos> own = new LinkedHashSet<>(filtered.keySet());
      Map<BlockPos, CommandPlanner.Target> written = new HashMap<>(filtered);
      if (opt.autoConnect) {
         // A replace filter limits which blocks get replaced; neighbours still have to connect to the new ones.
         AutoConnector.resolve(world, filtered, true);
      }

      Set<BlockPos> beforeGlazing = new HashSet<>(filtered.keySet());
      List<GlazingRules.Fix> glazing = opt.autoConnect && opt.glazingFix != GlazingRules.Mode.OFF
         ? GlazingRules.apply(world, filtered, opt.glazingFix, opt.replaceFilter)
         : List.of();
      filtered.keySet().stream().filter(pos -> !beforeGlazing.contains(pos)).forEach(own::add);
      if (!glazing.isEmpty() && opt.autoConnect) {
         reconnect(world, filtered, written);
      }

      // After the windows: only what is still thin beside a door is changed. Corners come last, because a
      // block that turns solid over a door already joins what meets there.
      List<DoorwayRules.Fix> doorways = opt.autoConnect && opt.doorwayFix
         ? DoorwayRules.apply(world, filtered, own, opt.ownedByUs, opt.replaceFilter)
         : List.of();
      List<CornerRules.Fix> corners = opt.autoConnect && opt.cornerFix
         ? CornerRules.apply(world, filtered, own, opt.ownedByUs, opt.replaceFilter, opt.reserved)
         : List.of();
      if (!doorways.isEmpty() || !corners.isEmpty()) {
         reconnect(world, filtered, written);
      }

      Map<BlockPos, BlockState> previous = new LinkedHashMap<>();
      Map<BlockPos, CommandPlanner.Target> toPlace = new LinkedHashMap<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         BlockPos pos = e.getKey();
         BlockState existing = world.get(pos);
         CommandPlanner.Target target = e.getValue();
         if (matches(existing, target)) {
            unchanged++;
         } else {
            previous.put(pos, existing);
            toPlace.put(pos, target);
         }
      }

      int changed = toPlace.size();
      Set<BlockPos> neighbourUpdates = new HashSet<>(toPlace.keySet());
      neighbourUpdates.removeAll(work.keySet());
      if (opt.strict) {
         resendBesideChanges(world, filtered, previous, toPlace);
      }

      List<String> commands = toCommands(toPlace, opt.strict);
      Map<BlockPos, BlockState> finished = new HashMap<>();
      toPlace.forEach((pos, target) -> finished.put(pos, target.state()));
      List<String> seats = StairRules.seats(AutoConnector.reader(world, finished), filtered.keySet());
      return new CommandPlanner.Plan(
         commands, previous, changed, unchanged, skippedFilter, skippedUnloaded, addedParts, toPlace, neighbourUpdates, gaps.fixes(), doors,
         incomplete, stairs, seats, glazing, doorways, corners
      );
   }

   /**
    * Computes connections again after a rule changed blocks. The first pass marks what it computed as set, so
    * that it ends up in the command; here only what was written by hand may stay as it is.
    */
   private static void reconnect(
      WorldView world, Map<BlockPos, CommandPlanner.Target> filtered, Map<BlockPos, CommandPlanner.Target> written
   ) {
      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         CommandPlanner.Target before = written.get(e.getKey());
         if (before != null && before.state().getBlock() == e.getValue().state().getBlock()) {
            e.setValue(new CommandPlanner.Target(e.getValue().state(), before.explicit()));
         }
      }

      AutoConnector.resolve(world, filtered, true);
   }

   /**
    * Ordinary commands run while the surroundings are half built, and each one recomputes the shapes next
    * to it. A connected block that should not change can be left wrong by such a moment, and an authored
    * value can be overwritten. So every connected block beside a change is sent again in the final strict
    * pass. A wall also follows the wall above it, so the walls below are included as well.
    */
   private static void resendBesideChanges(
      WorldView world, Map<BlockPos, CommandPlanner.Target> filtered, Map<BlockPos, BlockState> previous,
      Map<BlockPos, CommandPlanner.Target> toPlace
   ) {
      Deque<BlockPos> open = new ArrayDeque<>();

      for (BlockPos pos : toPlace.keySet()) {
         for (Direction dir : Direction.values()) {
            open.add(pos.relative(dir));
         }
      }

      while (!open.isEmpty()) {
         BlockPos pos = open.poll();
         if (toPlace.containsKey(pos) || !world.isLoaded(pos)) {
            continue;
         }

         BlockState existing = world.get(pos);
         CommandPlanner.Target planned = filtered.get(pos);
         CommandPlanner.Target target = planned != null ? planned : new CommandPlanner.Target(existing, null);
         if (!AutoConnector.isConnectable(target.state().getBlock())) {
            continue;
         }

         // A planned block that was left alone already matches; resend exactly what is there now.
         if (planned != null) {
            target = new CommandPlanner.Target(existing, null);
         }

         previous.put(pos, existing);
         toPlace.put(pos, target);
         if (target.state().getBlock() instanceof WallBlock) {
            open.add(pos.below());
         }
      }
   }

   public static List<String> restoreCommands(Map<BlockPos, BlockState> states, boolean strict) {
      Map<BlockPos, CommandPlanner.Target> targets = new LinkedHashMap<>();
      states.forEach((pos, state) -> targets.put(pos, new CommandPlanner.Target(state, null)));
      return toCommands(targets, strict);
   }

   /**
    * Commands that put exactly these states into the world, for blocks that already stood somewhere like this. With
    * strict none of them causes a block update, so nothing pops off while its neighbours are still on the way.
    */
   public static List<String> exactCommands(Map<BlockPos, BlockState> states, boolean strict) {
      List<String> commands = restoreCommands(states, strict);
      if (!strict) {
         return commands;
      }

      return commands.stream().map(command -> command.endsWith(" strict") ? command : command + " strict").toList();
   }

   private static boolean matches(BlockState existing, CommandPlanner.Target target) {
      if (target.explicit() == null) {
         return existing == target.state();
      }

      if (existing.getBlock() != target.state().getBlock()) {
         return false;
      }

      for (Property<?> p : target.state().getProperties()) {
         if (target.explicit().contains(p.getName()) && !existing.getValue(p).equals(target.state().getValue(p))) {
            return false;
         }
      }

      return true;
   }

   private static List<String> toCommands(Map<BlockPos, CommandPlanner.Target> targets, boolean strict) {
      Map<String, List<BlockPos>> groups = new LinkedHashMap<>();
      Map<String, Integer> phases = new LinkedHashMap<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : targets.entrySet()) {
         BlockState state = e.getValue().state();
         int phase = phase(state, strict);
         // strict places the state exactly as written, so every property has to be spelled out.
         String s = Describe.stateString(state, phase == PHASE_CONNECTED ? null : e.getValue().explicit());
         if (phase == PHASE_CONNECTED) {
            s += " strict";
         }

         groups.computeIfAbsent(s, k -> new ArrayList<>()).add(e.getKey());
         phases.putIfAbsent(s, phase);
      }

      List<CommandPlanner.Box> boxes = new ArrayList<>();

      for (Entry<String, List<BlockPos>> g : groups.entrySet()) {
         boxes.addAll(merge(g.getValue(), g.getKey(), phases.get(g.getKey())));
      }

      boxes.sort(Comparator.comparingInt(CommandPlanner.Box::phase).thenComparingInt(bx -> bx.phase() == 0 ? -bx.maxY() : bx.minY()));
      List<String> commands = new ArrayList<>(boxes.size());

      for (CommandPlanner.Box b : boxes) {
         String cmd = b.minX() == b.maxX() && b.minY() == b.maxY() && b.minZ() == b.maxZ()
            ? "setblock " + b.minX() + " " + b.minY() + " " + b.minZ() + " " + b.state()
            : "fill " + b.minX() + " " + b.minY() + " " + b.minZ() + " " + b.maxX() + " " + b.maxY() + " " + b.maxZ() + " " + b.state();
         if (cmd.length() > MAX_COMMAND_LENGTH) {
            throw new ToolException("Block state is too long for a command (" + cmd.length() + " chars): " + b.state());
         }

         commands.add(cmd);
      }

      return commands;
   }

   /**
    * Send order: air (top down), solid, the rest, then connected shapes with strict so that nothing sent
    * later can recompute them. Falling blocks come last because their support may be one of those.
    */
   private static int phase(BlockState state, boolean strict) {
      if (state.isAir()) {
         return 0;
      } else if (strict && AutoConnector.isConnectable(state.getBlock())) {
         return PHASE_CONNECTED;
      } else if (strict && state.getBlock() instanceof FallingBlock) {
         return 4;
      } else {
         return state.isSolid() || state.getBlock() instanceof TransparentBlock ? 1 : 2;
      }
   }

   private static List<CommandPlanner.Box> merge(List<BlockPos> positions, String state, int phase) {
      Set<Long> remaining = new HashSet<>();

      for (BlockPos p : positions) {
         remaining.add(p.asLong());
      }

      List<BlockPos> sorted = new ArrayList<>(positions);
      sorted.sort(Comparator.<BlockPos>comparingInt(p -> p.getY()).thenComparingInt(p -> p.getZ()).thenComparingInt(p -> p.getX()));
      List<CommandPlanner.Box> boxes = new ArrayList<>();

      for (BlockPos start : sorted) {
         if (remaining.contains(start.asLong())) {
            int x0 = start.getX();
            int y0 = start.getY();
            int z0 = start.getZ();
            int x1 = x0;
            int y1 = y0;
            int z1 = z0;

            while (x1 - x0 + 2 <= 32768 && remaining.contains(BlockPos.asLong(x1 + 1, y0, z0))) {
               x1++;
            }

            while ((long)(x1 - x0 + 1) * (z1 - z0 + 2) <= 32768L && rowFree(remaining, x0, x1, y0, z1 + 1)) {
               z1++;
            }

            while ((long)(x1 - x0 + 1) * (z1 - z0 + 1) * (y1 - y0 + 2) <= 32768L && layerFree(remaining, x0, x1, z0, z1, y1 + 1)) {
               y1++;
            }

            for (int y = y0; y <= y1; y++) {
               for (int z = z0; z <= z1; z++) {
                  for (int x = x0; x <= x1; x++) {
                     remaining.remove(BlockPos.asLong(x, y, z));
                  }
               }
            }

            boxes.add(new CommandPlanner.Box(x0, y0, z0, x1, y1, z1, state, phase));
         }
      }

      return boxes;
   }

   private static boolean rowFree(Set<Long> set, int x0, int x1, int y, int z) {
      for (int x = x0; x <= x1; x++) {
         if (!set.contains(BlockPos.asLong(x, y, z))) {
            return false;
         }
      }

      return true;
   }

   private static boolean layerFree(Set<Long> set, int x0, int x1, int z0, int z1, int y) {
      for (int z = z0; z <= z1; z++) {
         if (!rowFree(set, x0, x1, y, z)) {
            return false;
         }
      }

      return true;
   }

   /** Planned doors, tall plants and beds whose other half will not be there: its cell is taken or filtered out. */
   private static List<String> incompleteParts(WorldView world, Map<BlockPos, CommandPlanner.Target> filtered) {
      List<String> out = new ArrayList<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         BlockState state = e.getValue().state();
         BlockPos partPos = otherPartPos(e.getKey(), state);
         if (partPos == null || !world.isLoaded(partPos)) {
            continue;
         }

         CommandPlanner.Target planned = filtered.get(partPos);
         BlockState other = planned != null ? planned.state() : world.get(partPos);
         if (!Parts.matches(state, other)) {
            BlockPos p = e.getKey();
            out.add("[" + p.getX() + ", " + p.getY() + ", " + p.getZ() + "] " + state.typeHolder().getRegisteredName()
               + " gets no other half: [" + partPos.getX() + ", " + partPos.getY() + ", " + partPos.getZ() + "] will be "
               + other.typeHolder().getRegisteredName());
         }
      }

      return out;
   }

   private static BlockPos otherPartPos(BlockPos pos, BlockState state) {
      if (state.hasProperty(BlockStateProperties.DOUBLE_BLOCK_HALF)) {
         return state.getValue(BlockStateProperties.DOUBLE_BLOCK_HALF) == DoubleBlockHalf.LOWER ? pos.above() : null;
      } else if (state.hasProperty(BlockStateProperties.BED_PART)
         && state.hasProperty(BlockStateProperties.HORIZONTAL_FACING)
         && state.getValue(BlockStateProperties.BED_PART) == BedPart.FOOT) {
         Direction facing = (Direction)state.getValue(BlockStateProperties.HORIZONTAL_FACING);
         return pos.relative(facing);
      } else {
         return null;
      }
   }

   private static CommandPlanner.Target otherPart(CommandPlanner.Target lower) {
      BlockState s = lower.state();
      return s.hasProperty(BlockStateProperties.DOUBLE_BLOCK_HALF)
         ? new CommandPlanner.Target((BlockState)s.setValue(BlockStateProperties.DOUBLE_BLOCK_HALF, DoubleBlockHalf.UPPER), lower.explicit())
            .withProperty(BlockStateProperties.DOUBLE_BLOCK_HALF.getName())
         : new CommandPlanner.Target((BlockState)s.setValue(BlockStateProperties.BED_PART, BedPart.HEAD), lower.explicit())
            .withProperty(BlockStateProperties.BED_PART.getName())
            .withProperty(BlockStateProperties.HORIZONTAL_FACING.getName());
   }

   private record Box(int minX, int minY, int minZ, int maxX, int maxY, int maxZ, String state, int phase) {
   }

   public static final class Options {
      public boolean autoWaterlog = true;
      public boolean autoConnect = true;
      public boolean multipart = true;
      /** Turn stairs that can only be backwards; see StairRules. Off with autoConnect. */
      public boolean stairFix = true;
      /** Send connected shapes with the strict setblock/fill mode. The server has to offer it. */
      public boolean strict;
      /** Close the slits half blocks leave under and over things; see GapRules. */
      public GapRules.Mode gapFix = GapRules.Mode.PLANNED;
      /** Seal arched-window holes by placing a backing glass layer when unambiguous; see GlazingRules. */
      public GlazingRules.Mode glazingFix = GlazingRules.Mode.AUTO;
      /** Replace thin blocks over and beside doors; see DoorwayRules. Off with autoConnect. */
      public boolean doorwayFix = true;
      /** Close fences, walls, bars and panes that only touch at a corner; see CornerRules. Off with autoConnect. */
      public boolean cornerFix = true;
      /** Cells nothing may be added to: protected passages. */
      public Predicate<BlockPos> reserved = pos -> false;
      /** Positions an earlier build of this session placed; their slabs may still be adjusted. */
      public Predicate<BlockPos> ownedByUs = pos -> false;
      public Predicate<BlockState> replaceFilter;
      public int maxBlocks = Integer.MAX_VALUE;
   }

   public record Plan(
      List<String> commands, Map<BlockPos, BlockState> previous, int blocks, int unchanged, int skippedByFilter, int skippedUnloaded, int addedParts,
      Map<BlockPos, CommandPlanner.Target> toPlace, Set<BlockPos> neighbourUpdates, List<GapRules.Fix> gapFixes,
      List<DoorRules.Fix> doorFixes, List<String> incompleteParts, List<StairRules.Fix> stairFixes, List<String> seats,
      List<GlazingRules.Fix> glazingFixes, List<DoorwayRules.Fix> doorwayFixes, List<CornerRules.Fix> cornerFixes
   ) {
      public JsonObject toJson() {
         JsonObject o = new JsonObject();
         o.addProperty("blocks_to_change", this.blocks);
         o.addProperty("commands", this.commands.size());
         if (!this.gapFixes.isEmpty()) {
            JsonArray list = new JsonArray();
            this.gapFixes.stream().limit(25).forEach(fix -> {
               BlockPos p = fix.pos();
               list.add("[" + p.getX() + ", " + p.getY() + ", " + p.getZ() + "] "
                  + fix.from().typeHolder().getRegisteredName() + " " + fix.from().getValue(SlabBlock.TYPE).getSerializedName()
                  + " -> double (" + (fix.kind() == GapRules.Kind.HOVER ? "something stood above a gap" : "gap under it")
                  + (fix.existing() ? ", block was already there" : "") + ")");
            });
            o.addProperty("gap_fix_count", this.gapFixes.size());
            o.add("gap_fixes", list);
         }

         if (!this.glazingFixes.isEmpty()) {
            JsonArray list = new JsonArray();
            this.glazingFixes.stream().limit(25).forEach(fix -> {
               BlockPos p = fix.anchor();
               list.add("[" + p.getX() + ", " + p.getY() + ", " + p.getZ() + "] " + fix.why()
                  + " (" + fix.addedBacking() + " backing " + fix.glassUsed().typeHolder().getRegisteredName()
                  + (fix.clearedFront() > 0 ? ", " + fix.clearedFront() + " front cleared" : "") + ")");
            });
            o.addProperty("glazing_fix_count", this.glazingFixes.size());
            o.add("glazing_fixes", list);
         }

         if (!this.doorwayFixes.isEmpty()) {
            JsonArray list = new JsonArray();
            this.doorwayFixes.stream().limit(25).forEach(fix -> list.add(
               "[" + fix.pos().getX() + ", " + fix.pos().getY() + ", " + fix.pos().getZ() + "] "
                  + fix.from().typeHolder().getRegisteredName() + " at a door -> " + fix.to().typeHolder().getRegisteredName()
            ));
            o.addProperty("doorway_fix_count", this.doorwayFixes.size());
            o.add("doorway_fixes", list);
         }

         if (!this.cornerFixes.isEmpty()) {
            JsonArray list = new JsonArray();
            this.cornerFixes.stream().limit(25).forEach(fix -> list.add(
               "[" + fix.pos().getX() + ", " + fix.pos().getY() + ", " + fix.pos().getZ() + "] added "
                  + fix.state().typeHolder().getRegisteredName() + " to join a diagonal step"
            ));
            o.addProperty("corner_fix_count", this.cornerFixes.size());
            o.add("corner_fixes", list);
         }

         if (!this.doorFixes.isEmpty()) {
            JsonArray list = new JsonArray();
            this.doorFixes.stream().limit(25).forEach(fix -> list.add(
               "[" + fix.pos().getX() + ", " + fix.pos().getY() + ", " + fix.pos().getZ() + "] double door hinge -> "
                  + fix.to().getSerializedName()
            ));
            o.add("door_fixes", list);
         }

         if (!this.stairFixes.isEmpty()) {
            JsonArray list = new JsonArray();
            this.stairFixes.stream().limit(25).forEach(fix -> list.add(
               "[" + fix.pos().getX() + ", " + fix.pos().getY() + ", " + fix.pos().getZ() + "] stair facing "
                  + fix.from().getSerializedName() + " -> " + fix.to().getSerializedName() + " (" + fix.why() + ")"
            ));
            o.addProperty("stair_fix_count", this.stairFixes.size());
            o.add("stair_fixes", list);
         }

         if (!this.seats.isEmpty()) {
            JsonArray list = new JsonArray();
            this.seats.stream().limit(40).forEach(list::add);
            o.addProperty("seat_row_count", this.seats.size());
            o.add("seats", list);
         }

         if (!this.incompleteParts.isEmpty()) {
            JsonArray list = new JsonArray();
            this.incompleteParts.stream().limit(25).forEach(list::add);
            o.add("incomplete_parts", list);
         }

         if (!this.neighbourUpdates.isEmpty()) {
            o.addProperty("neighbour_updates", this.neighbourUpdates.size());
         }

         if (this.unchanged > 0) {
            o.addProperty("already_correct", this.unchanged);
         }

         if (this.skippedByFilter > 0) {
            o.addProperty("skipped_by_replace_filter", this.skippedByFilter);
         }

         if (this.skippedUnloaded > 0) {
            o.addProperty("skipped_unloaded_or_out_of_world", this.skippedUnloaded);
         }

         if (this.addedParts > 0) {
            o.addProperty("auto_added_parts", this.addedParts);
         }

         return o;
      }
   }

   public record Target(BlockState state, Set<String> explicit) {
      public CommandPlanner.Target withProperty(String name) {
         if (this.explicit == null) {
            return this;
         }

         Set<String> more = new HashSet<>(this.explicit);
         more.add(name);
         return new CommandPlanner.Target(this.state, more);
      }
   }
}
