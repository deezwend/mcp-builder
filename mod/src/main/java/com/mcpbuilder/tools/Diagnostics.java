package com.mcpbuilder.tools;

import com.google.gson.*;
import com.mcpbuilder.Config;
import com.mcpbuilder.mcp.Tool;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.world.Describe;
import com.mcpbuilder.world.WorldView;
import java.util.*;
import java.util.concurrent.*;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.*;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.*;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ProblemReporter;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.*;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.storage.TagValueOutput;
import net.minecraft.world.phys.*;
import net.neoforged.neoforge.client.event.ClientTickEvent;

import static com.mcpbuilder.tools.BuilderTools.*;

public final class Diagnostics {
   private Diagnostics() {}

   static void register(List<Tool> tools) {
      var pos = Schema.xyz("World block position");
      tools.add(new Tool("inspect_nbt", "Server debug query, requires permission. Provide pos or uuid.",
         Schema.object().prop("pos", pos, false).prop("uuid", Schema.string("Tracked entity UUID"), false).build(),
         json -> query(new Args(json))));
      tools.add(new Tool("trace_redstone", "Sample one position each client tick.",
         Schema.object().prop("pos", pos, true).prop("ticks", Schema.integer("1..400"), false).build(),
         json -> trace(new Args(json))));
      tools.add(new Tool("test_interaction", "Check current player aim and reach. Optional empty-hand use.",
         Schema.object().prop("pos", pos, true).prop("execute", Schema.bool("Actually use the targeted block"), false).build(),
         json -> onClient(() -> interact(new Args(json)))));
      tools.add(new Tool("survey_cells", "Measure collision, light, fluid flow and optional spawn space at cells.",
         Schema.object().prop("positions", Schema.array("Up to 1024 cells", pos), true)
            .prop("mob", Schema.string("Entity id"), false).build(), json -> onClient(() -> survey(new Args(json)))));
      tools.add(new Tool("client_metrics", "FPS, ping and client world tick.", Schema.object().build(),
         json -> onClient(() -> {
            var out = new JsonObject();
            var info = self().connection.getPlayerInfo(self().getUUID());
            if (info != null) out.addProperty("ping_ms", info.getLatency());
            out.addProperty("fps", Minecraft.getInstance().getFps());
            out.addProperty("game_time", level().getGameTime());
            return out;
         })));
   }

   // Vanilla supports only one pending debug query. Never fall back to empty client inventory data.
   private static synchronized JsonObject query(Args args) throws Exception {
      if (args.has("pos") == args.has("uuid")) throw new ToolException("Specify exactly one of pos, uuid");
      var result = new CompletableFuture<CompoundTag>();
      onClient(() -> {
         var handler = self().connection.getDebugQueryHandler();
         if (args.has("pos")) {
            var p = args.pos("pos");
            requireLoaded(level(), p);
            handler.queryBlockEntityTag(p, result::complete);
         } else {
            var id = UUID.fromString(args.string("uuid"));
            for (var e : level().entitiesForRendering()) {
               if (e.getUUID().equals(id)) {
                  handler.queryEntityTag(e.getId(), result::complete);
                  return true;
               }
            }
            throw new ToolException("Entity not tracked");
         }
         return true;
      });
      try {
         var tag = result.get(3, TimeUnit.SECONDS);
         if (tag == null) throw new ToolException("No server NBT returned");
         var out = new JsonObject();
         out.add("nbt", NbtOps.INSTANCE.convertTo(com.mojang.serialization.JsonOps.INSTANCE, tag));
         return out;
      } catch (TimeoutException ex) {
         throw new ToolException("No NBT reply. Check server debug query permission.");
      }
   }

   /** Server NBT of the block entity at pos, or null when the server does not answer. Not on the client thread. */
   static synchronized CompoundTag blockEntityTag(BlockPos pos) throws Exception {
      var result = new CompletableFuture<CompoundTag>();
      onClient(() -> {
         self().connection.getDebugQueryHandler().queryBlockEntityTag(pos, tag -> result.complete(tag == null ? new CompoundTag() : tag));
         return true;
      });
      try {
         return result.get(3, TimeUnit.SECONDS);
      } catch (TimeoutException ex) {
         return null;
      }
   }

   /** Server NBT of an entity by its network id, or null when the server does not answer. Not on the client thread. */
   static synchronized CompoundTag entityTag(int id) throws Exception {
      var result = new CompletableFuture<CompoundTag>();
      onClient(() -> {
         self().connection.getDebugQueryHandler().queryEntityTag(id, tag -> result.complete(tag == null ? new CompoundTag() : tag));
         return true;
      });
      try {
         return result.get(3, TimeUnit.SECONDS);
      } catch (TimeoutException ex) {
         return null;
      }
   }

   static JsonElement display(Entity e) {
      var data = TagValueOutput.createWithContext(ProblemReporter.DISCARDING, e.registryAccess());
      e.saveWithoutId(data);
      return NbtOps.INSTANCE.convertTo(com.mojang.serialization.JsonOps.INSTANCE, data.buildResult());
   }

   private static JsonObject interact(Args args) {
      var p = args.pos("pos");
      var player = self();
      requireLoaded(level(), p);
      var mc = Minecraft.getInstance();
      var out = new JsonObject();
      var hit = mc.hitResult;
      boolean aimed = hit instanceof BlockHitResult b && b.getType() == HitResult.Type.BLOCK
         && b.getBlockPos().equals(p) && player.getEyePosition().distanceTo(b.getLocation()) <= player.blockInteractionRange();
      out.addProperty("aimed_in_reach", aimed);
      out.addProperty("executed", false);
      if (args.has("execute") && (!args.raw("execute").isJsonPrimitive() || !args.raw("execute").getAsJsonPrimitive().isBoolean()))
         throw new ToolException("execute must be a boolean");
      if (args.bool("execute", false)) {
         if (!Config.ALLOW_COMMANDS.getAsBoolean() || !aimed || mc.gui.screen() != null || mc.gameMode == null
            || !player.getMainHandItem().isEmpty() || !player.getOffhandItem().isEmpty())
            throw new ToolException("Need enabled actions, exact aim, empty hands and no open screen");
         var r = mc.gameMode.useItemOn(player, InteractionHand.MAIN_HAND, (BlockHitResult)hit);
         out.addProperty("executed", true);
         out.addProperty("client_consumed", r.consumesAction());
      }
      return out;
   }

   private static JsonArray survey(Args args) {
      var points = args.array("positions");
      if (points.size() > 1024) throw new ToolException("Max 1024 points");
      var world = level();
      var out = new JsonArray();
      var type = BuiltInRegistries.ENTITY_TYPE.getOptional(Identifier.parse(args.string("mob", "minecraft:zombie")))
         .orElseThrow(() -> new ToolException("Unknown entity type"));
      for (var el : points) {
         var p = Args.pos(el, "positions");
         var row = new JsonObject();
         out.add(row);
         row.add("pos", el);
         if (!WorldView.loaded(world, p)) continue;
         // Avoid casting rays through arbitrarily long stretches of unloaded terrain.
         boolean nearby = self().getEyePosition().distanceToSqr(Vec3.atCenterOf(p))
            <= Math.pow(self().blockInteractionRange() + 1, 2);
         if (args.has("mob")) {
            var box = type.getDimensions().makeBoundingBox(Vec3.atBottomCenterOf(p));
            if (!WorldView.loaded(world, p.below()) || !WorldView.loaded(world, BlockPos.containing(box.minX, box.minY, box.minZ))
               || !WorldView.loaded(world, BlockPos.containing(box.maxX, box.maxY - 1e-6, box.maxZ))) continue;
         }
         var state = world.getBlockState(p);
         var fluid = state.getFluidState();
         row.addProperty("state", BlockStateParser.serialize(state));
         row.addProperty("collision", !state.getCollisionShape(world, p).isEmpty());
         row.addProperty("light", world.getBrightness(net.minecraft.world.level.LightLayer.BLOCK, p));
         row.addProperty("sky", world.getBrightness(net.minecraft.world.level.LightLayer.SKY, p));
         if (!fluid.isEmpty()) {
            row.add("fluid", Describe.fluid(fluid, false));
            row.add("flow", Describe.vec(fluid.getFlow(world, p)));
         }
         if (args.has("mob")) {
            var box = type.getDimensions().makeBoundingBox(Vec3.atBottomCenterOf(p));
            row.addProperty("space", world.noCollision(box));
            row.addProperty("floor", world.getBlockState(p.below()).isValidSpawn(world, p.below(), type));
         }
         if (!nearby) {
            row.addProperty("visible_in_reach", false);
            continue;
         }
         var eye = self().getEyePosition();
         var hit = world.clip(new ClipContext(eye, Vec3.atCenterOf(p), ClipContext.Block.OUTLINE, ClipContext.Fluid.NONE, self()));
         row.addProperty("visible_in_reach", hit.getType() == HitResult.Type.BLOCK && hit.getBlockPos().equals(p)
            && eye.distanceTo(hit.getLocation()) <= self().blockInteractionRange());
      }
      return out;
   }

   private record Trace(ClientLevel world, BlockPos pos, int ticks, JsonArray rows, CompletableFuture<JsonArray> result) {}
   private static volatile Trace active;

   private static synchronized JsonArray trace(Args args) throws Exception {
      int count = args.integer("ticks", 40);
      if (count < 1 || count > 400) throw new ToolException("Expected 1..400 ticks");
      var task = onClient(() -> new Trace(level(), args.pos("pos"), count, new JsonArray(), new CompletableFuture<>()));
      active = task;
      try {
         return task.result.get(30, TimeUnit.SECONDS);
      } catch (TimeoutException ex) {
         throw new ToolException("Client tick sampling timed out");
      } finally {
         active = null;
      }
   }

   public static void tick(ClientTickEvent.Post event) {
      var t = active;
      if (t == null || t.result.isDone()) return;
      try {
         if (level() != t.world) throw new ToolException("World changed");
         requireLoaded(t.world, t.pos);
         var row = new JsonObject();
         row.addProperty("tick", t.rows.size());
         row.addProperty("game_time", t.world.getGameTime());
         row.addProperty("signal", t.world.getBestNeighborSignal(t.pos));
         row.addProperty("state", BlockStateParser.serialize(t.world.getBlockState(t.pos)));
         t.rows.add(row);
         if (t.rows.size() >= t.ticks) t.result.complete(t.rows);
      } catch (RuntimeException ex) {
         t.result.completeExceptionally(ex);
      }
   }
}
