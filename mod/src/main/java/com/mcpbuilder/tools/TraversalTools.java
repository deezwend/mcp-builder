package com.mcpbuilder.tools;

import static com.mcpbuilder.tools.BuilderTools.*;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.client.BuildQueue;
import com.mcpbuilder.client.TraversalDriver;
import com.mcpbuilder.mcp.Tool;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.walk.StraightWalk;
import com.mcpbuilder.walk.TraversalRun;
import com.mcpbuilder.world.BlockData;
import com.mcpbuilder.world.TraversalGrid;
import com.mcpbuilder.world.UndoHistory;
import com.mcpbuilder.world.UndoInspector;
import com.mcpbuilder.world.UndoInspector.Kind;
import com.mcpbuilder.world.WorldView;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.TagParser;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.decoration.HangingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/** test_traversal (moves the player only with execute=true) and the read-only preview_undo and undo_conflict_report. */
public final class TraversalTools {
   private static final int MAX_SERVER_QUERIES = 32;
   private static final int MAX_ENTITY_CELLS = 4096;

   private TraversalTools() {
   }

   public static void register(List<Tool> tools, UndoHistory undo) {
      JsonObject changed = Schema.enumOf("What the undo would be told about blocks changed by somebody (default refuse).", "refuse", "keep", "overwrite");
      tools.add(new Tool("test_traversal",
         "Check whether the player can walk straight from where they stand along waypoints (feet positions). "
            + "Default is a dry run that moves nothing. execute=true takes the movement controls, walks the real player and gives the controls back; "
            + "it stops on any user input, risk (drop, lava, fluid, pressure plate, hostile mob, damage), block or world change, being stuck or a timeout.",
         Schema.object()
            .prop("waypoints", Schema.array("1.." + TraversalRun.MAX_WAYPOINTS + " feet positions, walked in order in straight lines. Legs up to 24 blocks, 128 in total.", Schema.xyz("Feet position [x,y,z].")), true)
            .prop("execute", Schema.bool("Actually move the player (default false). Only with the user's permission."), false)
            .prop("allow_jump", Schema.bool("May jump up full blocks (default false)."), false)
            .prop("max_drop", Schema.number("Deepest step down, 0..3 blocks (default 1)."), false)
            .prop("timeout_seconds", Schema.integer("Whole run, 1..60 (default from the path length)."), false)
            .prop("stuck_seconds", Schema.integer("Give up after this long without progress, 1..10 (default 2)."), false)
            .prop("hostile_radius", Schema.number("Do not walk with a hostile mob this close, 0..32 (default 6, 0 off)."), false)
            .build(),
         json -> traverse(new Args(json))));
      tools.add(new Tool("preview_undo",
         "Read-only. What undo would do right now: per history entry the blocks it would set, keep or refuse on, and the entities it would remove or send back. Changes nothing.",
         Schema.object()
            .prop("steps", Schema.integer("Newest entries to preview, as in undo (default 1)."), false)
            .prop("id", Schema.integer("Preview this one entry instead, as in undo id=."), false)
            .prop("changed", changed, false)
            .prop("max_listed", Schema.integer("Example cells listed per entry, 0..200 (default 20)."), false)
            .build(),
         json -> previewUndo(new Args(json), undo)));
      tools.add(new Tool("undo_conflict_report",
         "Read-only. Risks of running undo right now: blocks changed by others, same block in another state, sign and container data, "
            + "entities that would be killed, moved, buried or lose their wall, newer entries on the same blocks. Changes nothing.",
         Schema.object()
            .prop("steps", Schema.integer("Newest entries to check, as in undo (default 1)."), false)
            .prop("id", Schema.integer("Check this one entry instead, as in undo id=."), false)
            .prop("changed", changed, false)
            .prop("max_listed", Schema.integer("Examples per risk, 0..200 (default 20)."), false)
            .prop("server_nbt", Schema.bool("Ask the server (read-only debug query) what the containers that would go away hold (default true)."), false)
            .build(),
         json -> conflictReport(new Args(json), undo)));
   }

   // test_traversal

   private record Prepared(JsonObject report, CompletableFuture<JsonObject> run) {
   }

   private static JsonElement traverse(Args args) throws Exception {
      boolean execute = strictBool(args, "execute", false);
      boolean allowJump = strictBool(args, "allow_jump", false);
      double maxDrop = bounded(args, "max_drop", 1, 0, 3);
      double hostileRadius = bounded(args, "hostile_radius", 6, 0, 32);
      int stuckTicks = (int)bounded(args, "stuck_seconds", 2, 1, 10) * 20;
      Integer timeoutArg = args.has("timeout_seconds") ? (int)bounded(args, "timeout_seconds", 0, 1, 60) : null;
      List<int[]> waypoints = waypoints(args);

      Prepared prepared = onClient(() -> {
         var player = self();
         ClientLevel level = level();
         double x = player.getX();
         double y = player.getY();
         double z = player.getZ();
         String invalid = TraversalRun.validate(x, y, z, waypoints);
         if (invalid != null) {
            throw new ToolException(invalid);
         }

         double length = 0;
         double px = x;
         double pz = z;
         for (int[] p : waypoints) {
            length += Math.hypot(p[0] + 0.5 - px, p[2] + 0.5 - pz);
            px = p[0] + 0.5;
            pz = p[2] + 0.5;
         }

         int timeout = timeoutArg != null ? timeoutArg : (int)Math.min(60, Math.ceil(length / 3) + 5);
         TraversalRun.Limits limits = new TraversalRun.Limits(maxDrop, allowJump, timeout * 20, stuckTicks);
         // Every block the check looks at is what the run relies on: if one changes, the run is over.
         TraversalGrid grid = new TraversalGrid(WorldView.of(level));
         Map<BlockPos, BlockState> watched = new LinkedHashMap<>();
         StraightWalk.Grid recording = (bx, by, bz) -> {
            BlockPos pos = new BlockPos(bx, by, bz);
            if (WorldView.loaded(level, pos)) {
               watched.putIfAbsent(pos, level.getBlockState(pos));
            }

            return grid.cell(bx, by, bz);
         };
         List<TraversalRun.Leg> legs = TraversalRun.plan(recording, x, y, z, waypoints, limits);
         boolean pathOk = legs.size() == waypoints.size() && legs.get(legs.size() - 1).problem() == null;
         List<String> blockers = TraversalDriver.startBlockers(hostileRadius);

         JsonObject out = new JsonObject();
         out.add("start", numbers(round(x), round(y), round(z)));
         out.addProperty("path_ok", pathOk);
         out.addProperty("length", round(length));
         out.addProperty("timeout_seconds", timeout);
         JsonArray legRows = new JsonArray();
         for (TraversalRun.Leg leg : legs) {
            JsonObject row = new JsonObject();
            row.add("to", numbers(leg.to()[0], leg.to()[1], leg.to()[2]));
            row.addProperty("length", round(leg.length()));
            row.addProperty("ok", leg.problem() == null);
            if (leg.jumps() > 0) {
               row.addProperty("jumps", leg.jumps());
            }

            if (leg.problem() != null) {
               row.add("problem", problem(leg.problem()));
            }

            legRows.add(row);
         }

         out.add("legs", legRows);
         JsonArray blockerRows = new JsonArray();
         blockers.forEach(blockerRows::add);
         out.add("execute_blockers", blockerRows);
         if (!execute) {
            out.addProperty("status", "dry_run");
            out.addProperty("executed", false);
            return new Prepared(out, null);
         }

         if (!pathOk || !blockers.isEmpty()) {
            out.addProperty("status", "refused");
            out.addProperty("executed", false);
            return new Prepared(out, null);
         }

         return new Prepared(out, TraversalDriver.start(waypoints, limits, hostileRadius, watched));
      });

      if (prepared.run == null) {
         return prepared.report;
      }

      int wait = prepared.report.get("timeout_seconds").getAsInt() + 10;
      try {
         return prepared.run.get(wait, TimeUnit.SECONDS);
      } catch (TimeoutException e) {
         onClient(() -> {
            TraversalDriver.abort("timeout", "the game did not report back in time");
            return true;
         });
         return prepared.run.get(2, TimeUnit.SECONDS);
      } catch (InterruptedException e) {
         net.minecraft.client.Minecraft.getInstance().execute(() -> TraversalDriver.abort("error", "the request was interrupted"));
         Thread.currentThread().interrupt();
         throw new ToolException("The request was interrupted; the traversal was told to stop.");
      }
   }

   private static List<int[]> waypoints(Args args) {
      JsonArray raw = args.array("waypoints");
      if (raw.isEmpty() || raw.size() > TraversalRun.MAX_WAYPOINTS) {
         throw new ToolException("waypoints needs 1.." + TraversalRun.MAX_WAYPOINTS + " feet positions [x,y,z]");
      }

      List<int[]> out = new ArrayList<>();
      for (JsonElement e : raw) {
         if (!e.isJsonArray() || e.getAsJsonArray().size() != 3) {
            throw new ToolException("every waypoint must be [x, y, z]");
         }

         int[] p = new int[3];
         for (int i = 0; i < 3; i++) {
            JsonElement v = e.getAsJsonArray().get(i);
            if (!v.isJsonPrimitive() || !v.getAsJsonPrimitive().isNumber() || v.getAsDouble() != Math.rint(v.getAsDouble())
               || Math.abs(v.getAsDouble()) > 3.0E7) {
               throw new ToolException("waypoint coordinates must be whole numbers");
            }

            p[i] = v.getAsInt();
         }

         out.add(p);
      }

      return out;
   }

   private static JsonObject problem(StraightWalk.Problem p) {
      JsonObject o = new JsonObject();
      o.addProperty("reason", p.reason());
      o.addProperty("block", p.block());
      o.add("pos", numbers(p.x(), p.y(), p.z()));
      o.addProperty("after_blocks", round(p.distance()));
      return o;
   }

   private static boolean strictBool(Args args, String key, boolean fallback) {
      if (!args.has(key)) {
         return fallback;
      }

      JsonElement e = args.raw(key);
      if (!e.isJsonPrimitive() || !e.getAsJsonPrimitive().isBoolean()) {
         throw new ToolException(key + " must be a boolean");
      }

      return e.getAsBoolean();
   }

   private static double bounded(Args args, String key, double fallback, double min, double max) {
      if (!args.has(key)) {
         return fallback;
      }

      JsonElement e = args.raw(key);
      double v = e.isJsonPrimitive() && e.getAsJsonPrimitive().isNumber() ? e.getAsDouble() : Double.NaN;
      if (!(v >= min && v <= max)) {
         throw new ToolException(key + " must be a number from " + (int)min + " to " + (int)max);
      }

      return v;
   }

   private static JsonArray numbers(Number... values) {
      JsonArray out = new JsonArray();
      for (Number v : values) {
         out.add(v);
      }

      return out;
   }

   private static double round(double v) {
      return Math.round(v * 100) / 100.0;
   }

   // preview_undo, undo_conflict_report: nothing below sends a command or touches the history.

   private record Selection(List<UndoHistory.Entry> entries, List<String> refusals) {
   }

   private static Selection select(Args args, UndoHistory undo, String here) {
      if (args.has("id") && args.has("steps")) {
         throw new ToolException("Give id or steps, not both");
      }

      List<String> refusals = new ArrayList<>();
      List<UndoHistory.Entry> entries;
      if (args.has("id")) {
         int id = args.integer("id", 0);
         UndoHistory.Entry entry = undo.find(id);
         if (entry == null) {
            throw new ToolException("There is no undo entry " + id + ". Use undo with list=true.");
         }

         List<UndoHistory.Entry> newer = undo.newerTouching(entry);
         if (!newer.isEmpty()) {
            refusals.add("newer entries changed some of the same blocks and have to be undone first: "
               + newer.stream().map(e -> e.id() + " (" + e.label() + ")").toList());
         }

         entries = List.of(entry);
      } else {
         entries = undo.peek((int)bounded(args, "steps", 1, 1, 1000));
         if (entries.isEmpty()) {
            refusals.add("the undo history is empty");
         }
      }

      for (UndoHistory.Entry entry : entries) {
         if (!entry.world().equals(here)) {
            refusals.add("entry " + entry.id() + " (" + entry.label() + ") belongs to " + entry.world() + " and the player is in " + here);
         }
      }

      if (!hasCommand("setblock")) {
         refusals.add("the player may not use /setblock here");
      }

      return new Selection(entries, refusals);
   }

   private static String changedMode(Args args) {
      String changed = args.string("changed", "refuse");
      if (!changed.equals("refuse") && !changed.equals("keep") && !changed.equals("overwrite")) {
         throw new ToolException("changed must be refuse, keep or overwrite");
      }

      return changed;
   }

   private static JsonElement previewUndo(Args args, UndoHistory undo) throws Exception {
      String changed = changedMode(args);
      int listed = (int)bounded(args, "max_listed", 20, 0, 200);
      return onClient(() -> {
         ClientLevel level = level();
         String here = worldKey(level);
         Selection selection = select(args, undo, here);
         // Blocks of another world are at coordinates that mean something else here: they are not compared.
         List<UndoHistory.Entry> readable = selection.entries.stream().filter(e -> e.world().equals(here)).toList();
         List<UndoInspector.EntryReport> reports = UndoInspector.inspect(readable, WorldView.of(level), changed.equals("overwrite"));
         List<String> refusals = new ArrayList<>(selection.refusals);
         JsonArray rows = new JsonArray();
         int foreign = 0;

         for (UndoInspector.EntryReport report : reports) {
            UndoHistory.Entry entry = report.entry();
            Map<Kind, Integer> kinds = new EnumMap<>(Kind.class);
            JsonArray examples = new JsonArray();
            int restore = 0;
            int alreadyThere = 0;
            for (UndoInspector.Cell cell : report.cells()) {
               kinds.merge(cell.kind(), 1, Integer::sum);
               if (cell.kind() == Kind.FOREIGN) {
                  foreign++;
               }

               if (!cell.restored()) {
                  continue;
               }

               if (cell.now() == cell.before()) {
                  alreadyThere++;
               } else {
                  restore++;
                  if (examples.size() < listed) {
                     examples.add(cellJson(cell));
                  }
               }
            }

            JsonObject row = header(entry);
            row.addProperty("blocks_recorded", report.cells().size());
            row.addProperty("blocks_to_change", restore);
            row.addProperty("blocks_already_as_before", alreadyThere);
            row.addProperty("blocks_left_alone", report.cells().size() - restore - alreadyThere);
            JsonObject counts = new JsonObject();
            kinds.forEach((kind, n) -> counts.addProperty(kind.name().toLowerCase(java.util.Locale.ROOT), n));
            row.add("found", counts);
            row.add("examples", examples);
            row.addProperty("block_data_to_restore", entry.data().size());
            row.addProperty("entities_to_remove", entry.entities().size());
            row.addProperty("entities_to_send_back", entry.moved().size());
            rows.add(row);
         }

         if (foreign > 0 && changed.equals("refuse")) {
            refusals.add(foreign + " block(s) were changed by somebody since (changed=keep or overwrite decides about them)");
         }

         JsonObject out = new JsonObject();
         out.addProperty("read_only", true);
         out.addProperty("world", here);
         out.addProperty("changed", changed);
         out.add("would_refuse", strings(refusals));
         out.add("entries", rows);
         out.addProperty("scope", "Client view of loaded blocks now. Run undo_conflict_report for data and entity risks.");
         return out;
      });
   }

   /** One kind of risk with a count and the first few places. */
   private static final class Risks {
      private final Map<String, JsonObject> byKind = new LinkedHashMap<>();
      private final int listed;

      Risks(int listed) {
         this.listed = listed;
      }

      void add(String severity, String kind, String meaning, JsonElement example) {
         JsonObject risk = this.byKind.computeIfAbsent(kind, k -> {
            JsonObject o = new JsonObject();
            o.addProperty("kind", k);
            o.addProperty("severity", severity);
            o.addProperty("meaning", meaning);
            o.addProperty("count", 0);
            o.add("examples", new JsonArray());
            return o;
         });
         risk.addProperty("count", risk.get("count").getAsInt() + 1);
         if (risk.getAsJsonArray("examples").size() < this.listed) {
            risk.getAsJsonArray("examples").add(example);
         }
      }

      JsonArray sorted() {
         List<JsonObject> all = new ArrayList<>(this.byKind.values());
         all.sort(java.util.Comparator.comparingInt(o -> order(o.get("severity").getAsString())));
         JsonArray out = new JsonArray();
         all.forEach(out::add);
         return out;
      }

      static int order(String severity) {
         return List.of("blocking", "data_loss", "overwrite", "unknown", "info").indexOf(severity);
      }
   }

   private record ContainerAt(int undoId, BlockPos pos, String state, String ours) {
   }

   private record Gathered(ClientLevel level, JsonObject out, Risks risks, List<ContainerAt> containers) {
   }

   private static JsonElement conflictReport(Args args, UndoHistory undo) throws Exception {
      String changed = changedMode(args);
      int listed = (int)bounded(args, "max_listed", 20, 0, 200);
      boolean serverNbt = strictBool(args, "server_nbt", true);
      Gathered gathered = onClient(() -> gather(args, undo, changed, listed));

      // Server replies are waited for off the client thread.
      int asked = 0;
      boolean answering = serverNbt;
      for (ContainerAt c : gathered.containers) {
         CompoundTag tag = null;
         if (answering && asked < MAX_SERVER_QUERIES) {
            asked++;
            tag = Diagnostics.blockEntityTag(c.pos);
            answering = tag != null;
         }

         JsonObject example = new JsonObject();
         example.addProperty("undo_id", c.undoId);
         example.add("pos", numbers(c.pos.getX(), c.pos.getY(), c.pos.getZ()));
         example.addProperty("now", c.state);
         if (tag == null) {
            gathered.risks.add("unknown", "container_contents_unknown",
               "Undo cannot read the contents and refuses unless allow_container_loss=true.", example);
         } else if (!BlockData.hasContents(tag)) {
            gathered.risks.add("info", "empty_container", "Undo removes or resets this container; the server says it is empty.", example);
         } else {
            if (tag.get("Items") instanceof ListTag items) {
               example.addProperty("item_stacks", items.size());
            }

            if (BlockData.sameItems(tag, c.ours)) {
               gathered.risks.add("info", "container_as_placed", "The container still holds exactly what the operation put in it.", example);
            } else {
               gathered.risks.add("blocking", "container_with_items", "Undo would destroy these items and refuses unless allow_container_loss=true.", example);
            }
         }
      }

      JsonObject out = gathered.out;
      JsonArray risks = gathered.risks.sorted();
      String worst = risks.isEmpty() ? "none" : risks.get(0).getAsJsonObject().get("severity").getAsString();
      if (!out.getAsJsonArray("would_refuse").isEmpty()) {
         worst = "blocking";
      }

      out.addProperty("worst", worst);
      out.add("risks", risks);
      return out;
   }

   private static Gathered gather(Args args, UndoHistory undo, String changed, int listed) {
      ClientLevel level = level();
      String here = worldKey(level);
      Selection selection = select(args, undo, here);
      List<UndoHistory.Entry> readable = selection.entries.stream().filter(e -> e.world().equals(here)).toList();
      WorldView world = WorldView.of(level);
      List<UndoInspector.EntryReport> reports = UndoInspector.inspect(readable, world, changed.equals("overwrite"));
      Risks risks = new Risks(listed);
      List<ContainerAt> containers = new ArrayList<>();
      var inspected = new java.util.HashSet<BlockPos>();
      Map<BlockPos, BlockState> solidAfter = new HashMap<>();
      Map<BlockPos, BlockState> openAfter = new HashMap<>();
      net.minecraft.world.level.BlockGetter reader = level;

      for (UndoInspector.EntryReport report : reports) {
         UndoHistory.Entry entry = report.entry();
         for (UndoInspector.Cell cell : report.cells()) {
            JsonObject example = cellJson(cell);
            example.addProperty("undo_id", entry.id());
            switch (cell.kind()) {
               case FOREIGN -> risks.add(changed.equals("refuse") ? "blocking" : changed.equals("keep") ? "info" : "data_loss", "changed_by_others",
                  changed.equals("refuse") ? "Somebody put another block here; undo refuses as a whole."
                     : changed.equals("keep") ? "Somebody put another block here; with changed=keep it stays."
                     : "Somebody put another block here; with changed=overwrite it is destroyed.", example);
               case SAME_BLOCK_STATE_CHANGED -> risks.add("overwrite", "same_block_state_changed",
                  "Still the placed block, but opened, turned or otherwise changed since. Undo does not treat this as a conflict.", example);
               case PREVIOUS_BLOCK_STATE_CHANGED -> risks.add("overwrite", "previous_block_state_changed",
                  "The kind of block that stood here before the operation is back in another state. Undo does not treat this as a conflict.", example);
               case SAME_MATERIAL -> risks.add("overwrite", "same_material_changed",
                  "A variant of the placed block (soil, copper age or wax). Undo does not treat this as a conflict, even if a player made the change.", example);
               case REPLACEABLE_SINCE -> risks.add("overwrite", "replaceable_since",
                  "Water, plants, snow or another replaceable block is here now. Undo overwrites it, also if a player placed it.", example);
               case REMOVED_SINCE -> risks.add("info", "removed_since", "The placed block was broken; undo puts the old block here.", example);
               case UNKNOWN_PLACED -> risks.add("unknown", "no_placed_record", "The history does not say what was placed here, so changes by others cannot be recognised.", example);
               case UNLOADED -> risks.add("unknown", "unloaded", "Not loaded on this client. Undo would still send its command, unchecked.", example);
               case UNCHANGED, ALREADY_RESTORED -> {
               }
            }

            if (!cell.restored() || cell.now() == null) continue;
            BlockPos pos = cell.pos();
            if (!inspected.contains(pos) && UndoInspector.containerFate(cell, entry, holdsItems(level, pos)) != UndoInspector.ContainerFate.NONE) {
               inspected.add(pos);
               containers.add(new ContainerAt(entry.id(), pos, state(world.get(pos)), entry.placedData().get(pos)));
            }
            if (!cell.firstTouch()) continue;

            dataRisk(level, entry, cell, risks);
            if (cell.now() != cell.before()) {
               boolean solidNow = !cell.now().getCollisionShape(reader, pos).isEmpty();
               boolean solidThen = !cell.before().getCollisionShape(reader, pos).isEmpty();
               if (solidThen && !solidNow) {
                  solidAfter.put(pos, cell.before());
               } else if (solidNow && !solidThen) {
                  openAfter.put(pos, cell.before());
               }
            }
         }

         entityRisks(level, entry, world, risks);
      }

      nearbyEntityRisks(level, solidAfter, openAfter, reader, risks);
      JsonObject out = new JsonObject();
      out.addProperty("read_only", true);
      out.addProperty("world", here);
      out.addProperty("changed", changed);
      JsonArray entries = new JsonArray();
      selection.entries.forEach(e -> entries.add(header(e)));
      out.add("entries", entries);
      out.add("would_refuse", strings(selection.refusals));
      if (BuildQueue.status().get("queued_jobs").getAsInt() > 0 || !BuildQueue.status().get("current").isJsonNull()) {
         out.addProperty("note", "A build job is still running: blocks are changing under this report.");
      }

      return new Gathered(level, out, risks, containers);
   }

   private static void dataRisk(ClientLevel level, UndoHistory.Entry entry, UndoInspector.Cell cell, Risks risks) {
      BlockPos pos = cell.pos();
      String current = visibleData(level, pos);
      String recorded = entry.data().get(pos);
      if (current == null) {
         if (recorded != null && !holdsItems(level, pos)) {
            JsonObject example = cellJson(cell);
            example.addProperty("restores", clip(recorded));
            risks.add("info", "block_data_restored", "Undo also writes recorded block data back (sign text, patterns, contents).", example);
         }

         return;
      }

      if (sameData(current, recorded) || sameData(current, entry.placedData().get(pos))) {
         return;
      }

      boolean replaced = cell.now().getBlock() != cell.before().getBlock();
      if (!replaced && recorded == null) {
         return;
      }

      JsonObject example = cellJson(cell);
      example.addProperty("current", clip(current));
      if (recorded != null) {
         example.addProperty("restores", clip(recorded));
      }

      risks.add("data_loss", replaced ? "block_data_destroyed" : "block_data_overwritten",
         replaced ? "This sign, banner, head or pot goes away with what is written or stored on it now."
            : "Undo writes older text or data over what this sign, banner, head or pot shows now.", example);
   }

   private static boolean sameData(String current, String other) {
      if (other == null) {
         return false;
      }

      try {
         return TagParser.parseCompoundFully(current).equals(TagParser.parseCompoundFully(other));
      } catch (com.mojang.brigadier.exceptions.CommandSyntaxException e) {
         return current.equals(other);
      }
   }

   private static void entityRisks(ClientLevel level, UndoHistory.Entry entry, WorldView world, Risks risks) {
      if (entry.entities().isEmpty() && entry.moved().isEmpty()) {
         return;
      }

      Map<UUID, Entity> tracked = new HashMap<>();
      for (Entity e : level.entitiesForRendering()) {
         tracked.put(e.getUUID(), e);
      }

      for (UUID id : entry.entities()) {
         Entity e = tracked.get(id);
         JsonObject example = entityJson(id, e);
         example.addProperty("undo_id", entry.id());
         if (e == null) {
            risks.add("unknown", "created_entity_not_tracked", "Undo sends /kill for it, but it is not tracked here: already gone, or too far away to tell.", example);
         } else if (e.hasCustomName() || !e.getPassengers().isEmpty() || e.isPassenger()) {
            risks.add("data_loss", "created_entity_in_use", "Undo kills this entity, and since it was created it has been named, mounted or given a rider.", example);
         } else {
            risks.add("info", "created_entity_removed", "Undo kills this entity; anything it holds or was given goes with it.", example);
         }
      }

      if (entry.entities().size() > 1 && entry.label().startsWith("summon (")) {
         JsonObject example = new JsonObject();
         example.addProperty("undo_id", entry.id());
         example.addProperty("entities", entry.entities().size());
         risks.add("info", "merged_summons", "Summons made shortly after each other are one history entry: one undo removes all of them.", example);
      }

      entry.moved().forEach((id, from) -> {
         Entity e = tracked.get(id);
         JsonObject example = entityJson(id, e);
         example.addProperty("undo_id", entry.id());
         example.add("sent_back_to", numbers(round(from[0]), round(from[1]), round(from[2])));
         if (e == null) {
            risks.add("unknown", "moved_entity_not_tracked", "Undo teleports it back, but it is not tracked here: gone, or too far away to tell.", example);
         } else if (!world.isLoaded(BlockPos.containing(from[0], from[1], from[2]))) {
            risks.add("unknown", "moved_entity_target_unloaded", "Undo teleports it to a place that is not loaded on this client.", example);
         } else {
            risks.add("info", "moved_entity_returns", "Undo teleports this entity back, wherever it has been put since.", example);
         }
      });
   }

   private static void nearbyEntityRisks(ClientLevel level, Map<BlockPos, BlockState> solidAfter, Map<BlockPos, BlockState> openAfter,
                                         net.minecraft.world.level.BlockGetter reader, Risks risks) {
      if (solidAfter.isEmpty() && openAfter.isEmpty()) {
         return;
      }

      for (Entity e : level.entitiesForRendering()) {
         AABB box = e.getBoundingBox();
         boolean hanging = e instanceof HangingEntity;
         AABB probe = box.inflate(hanging ? 0.1 : -0.01);
         long cells = (long)(Math.floor(probe.maxX) - Math.floor(probe.minX) + 1) * (long)(Math.floor(probe.maxY) - Math.floor(probe.minY) + 1)
            * (long)(Math.floor(probe.maxZ) - Math.floor(probe.minZ) + 1);
         if (cells > MAX_ENTITY_CELLS) {
            continue;
         }

         for (BlockPos pos : BlockPos.betweenClosed(BlockPos.containing(probe.minX, probe.minY, probe.minZ), BlockPos.containing(probe.maxX, probe.maxY, probe.maxZ))) {
            if (hanging && openAfter.containsKey(pos)) {
               JsonObject example = entityJson(e.getUUID(), e);
               example.add("block", numbers(pos.getX(), pos.getY(), pos.getZ()));
               risks.add("data_loss", "attached_entity_may_drop", "An item frame or painting touches a block that undo takes away; it may break off.", example);
               break;
            }

            BlockState then = hanging ? null : solidAfter.get(pos);
            if (then != null && then.getCollisionShape(reader, pos).toAabbs().stream().anyMatch(b -> b.move(pos).intersects(box))) {
               JsonObject example = entityJson(e.getUUID(), e);
               example.add("block", numbers(pos.getX(), pos.getY(), pos.getZ()));
               example.addProperty("restores", state(then));
               risks.add(e instanceof Player ? "data_loss" : "overwrite", e instanceof Player ? "player_would_be_buried" : "entity_would_be_buried",
                  "Undo puts a solid block back where this " + (e instanceof Player ? "player" : "entity") + " is standing now.", example);
               break;
            }
         }
      }
   }

   private static JsonObject entityJson(UUID id, Entity e) {
      JsonObject o = new JsonObject();
      o.addProperty("uuid", id.toString());
      if (e != null) {
         o.addProperty("type", BuiltInRegistries.ENTITY_TYPE.getKey(e.getType()).toString());
         o.add("pos", numbers(round(e.getX()), round(e.getY()), round(e.getZ())));
         if (e.hasCustomName()) {
            o.addProperty("name", e.getCustomName().getString());
         }

         if (!e.getPassengers().isEmpty()) {
            o.addProperty("passengers", e.getPassengers().size());
         }
      }

      return o;
   }

   private static JsonObject header(UndoHistory.Entry entry) {
      JsonObject o = new JsonObject();
      o.addProperty("undo_id", entry.id());
      o.addProperty("label", entry.label());
      o.addProperty("dimension", entry.world().substring(entry.world().lastIndexOf('|') + 1));
      return o;
   }

   private static JsonObject cellJson(UndoInspector.Cell cell) {
      JsonObject o = new JsonObject();
      o.add("pos", numbers(cell.pos().getX(), cell.pos().getY(), cell.pos().getZ()));
      if (cell.now() != null) {
         o.addProperty("now", state(cell.now()));
      }

      if (cell.placed() != null && cell.placed() != cell.now()) {
         o.addProperty("placed", state(cell.placed()));
         List<String> diff = UndoInspector.propertyChanges(cell.placed(), cell.now());
         if (!diff.isEmpty()) {
            o.add("changed_since", strings(diff));
         }
      }

      o.addProperty("undo_sets", state(cell.before()));
      return o;
   }

   private static String state(BlockState state) {
      return BlockStateParser.serialize(state);
   }

   private static String clip(String text) {
      return text.length() <= 300 ? text : text.substring(0, 300) + "...";
   }

   private static JsonArray strings(List<String> values) {
      JsonArray out = new JsonArray();
      values.forEach(out::add);
      return out;
   }
}
