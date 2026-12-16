package com.mcpbuilder.tools;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.walk.Walker;
import com.mcpbuilder.world.Describe;
import com.mcpbuilder.world.WalkWorld;
import com.mcpbuilder.world.WorldView;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;

/** Turns a walk request into virtual player searches and a JSON report. */
final class WalkChecks {
   private static final long MAX_AREA = 600_000L;
   private static final int MAX_TARGETS = 40;

   private WalkChecks() {
   }

   private record Target(String name, int[] pos) {
   }

   record Prepared(WalkWorld world, Walker.Bounds bounds, Walker.Settings settings, int[] start, List<Target> targets, boolean bothWays) {
      /** Pure computation on the captured data; call it off the client thread. */
      JsonObject run() {
         Walker walker = new Walker(this.world, this.bounds, this.settings);
         JsonArray results = new JsonArray();
         boolean all = true;

         for (Target target : this.targets) {
            all &= add(results, walker, target.name, "there", this.start, target.pos);
            if (this.bothWays) {
               all &= add(results, walker, target.name, "back", target.pos, this.start);
            }
         }

         JsonObject o = new JsonObject();
         o.addProperty("all_reached", all);
         o.addProperty("jumping_allowed", this.settings.allowJump);
         o.add("results", results);
         JsonArray drops = new JsonArray();

         for (Walker.Drop drop : walker.openDrops(this.start, 2.0, 12)) {
            JsonObject entry = new JsonObject();
            entry.add("edge", xyz(new int[]{drop.x(), drop.y(), drop.z()}));
            entry.addProperty("depth", Math.round(drop.depth() * 10) / 10.0);
            drops.add(entry);
         }

         if (!drops.isEmpty()) {
            o.add("open_drops", drops);
         }

         return o;
      }

      private static boolean add(JsonArray results, Walker walker, String name, String direction, int[] from, int[] to) {
         Walker.Result r = walker.find(from, to);
         JsonObject o = new JsonObject();
         o.addProperty("target", name);
         o.addProperty("direction", direction);
         o.add("from", xyz(from));
         o.add("to", xyz(to));
         o.addProperty("reached", r.reached());
         if (r.reached()) {
            o.addProperty("path_blocks", r.path().size());
            if (r.jumps() > 0) {
               o.addProperty("jumps", r.jumps());
            }

            if (r.biggestDrop() > Walker.STEP) {
               o.addProperty("biggest_drop", Math.round(r.biggestDrop() * 100) / 100.0);
            }
         } else {
            o.addProperty("problem", r.problem());
            o.add("closest_reached", xyz(r.closest()));
            JsonArray blockers = new JsonArray();

            for (Walker.Blocker b : r.blockers()) {
               JsonObject entry = new JsonObject();
               entry.add("pos", xyz(new int[]{b.x(), b.y(), b.z()}));
               entry.addProperty("block", b.block());
               entry.addProperty("reason", b.reason());
               blockers.add(entry);
            }

            o.add("blockers", blockers);
         }

         results.add(o);
         return r.reached();
      }
   }

   private static JsonArray xyz(int[] p) {
      return Describe.pos(new BlockPos(p[0], p[1], p[2]));
   }

   /** Reads the request and copies the area. Must run on the client thread. */
   static Prepared prepare(JsonObject json, BuilderTools.Frame frame, WorldView world, Map<BlockPos, BlockState> overlay) {
      Args args = new Args(json);
      BlockPos start = frame.toWorld(args.pos("start"));
      JsonArray raw = args.array("targets");
      if (raw.isEmpty() || raw.size() > MAX_TARGETS) {
         throw new ToolException("'targets' needs 1.." + MAX_TARGETS + " positions");
      }

      List<Target> targets = new ArrayList<>();
      int[] min = {start.getX(), start.getY(), start.getZ()};
      int[] max = min.clone();

      for (int i = 0; i < raw.size(); i++) {
         JsonElement e = raw.get(i);
         String name = "target " + (i + 1);
         BlockPos local;
         if (e.isJsonObject()) {
            JsonObject obj = e.getAsJsonObject();
            if (!obj.has("pos")) {
               throw new ToolException("targets[" + i + "] needs 'pos'");
            }

            local = Args.pos(obj.get("pos"), "targets[" + i + "].pos");
            if (obj.has("name")) {
               name = obj.get("name").getAsString();
            }
         } else {
            local = Args.pos(e, "targets[" + i + "]");
         }

         BlockPos p = frame.toWorld(local);
         int[] at = {p.getX(), p.getY(), p.getZ()};
         targets.add(new Target(name, at));

         for (int k = 0; k < 3; k++) {
            min[k] = Math.min(min[k], at[k]);
            max[k] = Math.max(max[k], at[k]);
         }
      }

      Walker.Bounds bounds;
      if (args.has("from") && args.has("to")) {
         BlockPos a = frame.toWorld(args.pos("from"));
         BlockPos b = frame.toWorld(args.pos("to"));
         bounds = new Walker.Bounds(
            Math.min(a.getX(), b.getX()), Math.min(a.getY(), b.getY()), Math.min(a.getZ(), b.getZ()),
            Math.max(a.getX(), b.getX()), Math.max(a.getY(), b.getY()), Math.max(a.getZ(), b.getZ())
         );
      } else {
         int margin = Math.max(1, Math.min(32, args.integer("margin", 6)));
         bounds = new Walker.Bounds(min[0] - margin, min[1] - 4, min[2] - margin, max[0] + margin, max[1] + 6, max[2] + margin);
      }

      Walker.Bounds area = new Walker.Bounds(
         bounds.minX() - 1, bounds.minY() - 5, bounds.minZ() - 1, bounds.maxX() + 1, bounds.maxY() + 3, bounds.maxZ() + 1
      );
      long volume = (long)(area.maxX() - area.minX() + 1) * (area.maxY() - area.minY() + 1) * (area.maxZ() - area.minZ() + 1);
      if (volume > MAX_AREA) {
         throw new ToolException("Walk area is " + volume + " blocks, the limit is " + MAX_AREA
            + ". Use a smaller margin, give 'from'/'to', or check in several parts.");
      }

      Walker.Settings settings = new Walker.Settings();
      settings.allowJump = args.bool("allow_jump", false);
      settings.maxFall = Math.max(0, Math.min(10, args.number("max_fall", 1)));
      WalkWorld captured = WalkWorld.capture(world, overlay, area);
      if (world.level() != null) {
         var box = new net.minecraft.world.phys.AABB(area.minX(), area.minY(), area.minZ(), area.maxX() + 1, area.maxY() + 1, area.maxZ() + 1);
         for (var entity : world.level().getEntities((net.minecraft.world.entity.Entity)null, box,
            e -> !(e instanceof net.minecraft.world.entity.player.Player) && e.canBeCollidedWith(null))) {
            captured.addSolid(entity.getBoundingBox(),
               net.minecraft.core.registries.BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()) + " (entity)");
         }
      }

      return new Prepared(
         captured, bounds, settings,
         new int[]{start.getX(), start.getY(), start.getZ()}, targets, args.bool("both_ways", true)
      );
   }
}
