package com.mcpbuilder.tools;

import static com.mcpbuilder.tools.BuilderTools.*;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.Config;
import com.mcpbuilder.client.BuildQueue;
import com.mcpbuilder.mcp.Tool;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.world.BlockData;
import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.Displays;
import com.mcpbuilder.world.RegionMove;
import com.mcpbuilder.world.UndoHistory;
import com.mcpbuilder.world.WorldView;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.BiFunction;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.TagParser;
import net.minecraft.world.entity.Display;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.state.BlockState;

/**
 * The move_region tool: a box of blocks goes somewhere else together with its block data and display entities, as
 * one job and one undo step.
 */
final class MoveTool {
   /** What a copied display entity takes from the original; position and identity are new. */
   private static final String[] DISPLAY_KEYS = {
      "transformation", "text", "block_state", "item", "item_display", "background", "brightness", "billboard", "view_range",
      "alignment", "line_width", "shadow", "see_through", "default_background", "text_opacity", "glow_color_override",
      "width", "height", "shadow_radius", "shadow_strength"
   };

   private MoveTool() {
   }

   /** violations: the protected passages that putting these blocks into the world would close. */
   static void register(List<Tool> tools, UndoHistory undo, BiFunction<ClientLevel, Map<BlockPos, BlockState>, List<String>> violations) {
      tools.add(new Tool("move_region",
         "Move or copy a box of blocks with sign text, container items and display entities. from/to is the box; dest is its "
            + "new lowest north-west corner, or offset is [dx,dy,dz]. Everything in the destination box is replaced.",
         Schema.object()
            .prop("from", Schema.xyz("One corner of the box."), true)
            .prop("to", Schema.xyz("Opposite corner."), true)
            .prop("dest", Schema.xyz("New position of the lowest north-west corner."), false)
            .prop("offset", Schema.xyz("Distance to move by, instead of dest."), false)
            .prop("mode", Schema.enumOf("move clears the old place (default), copy leaves it.", "move", "copy"), false)
            .prop("entities", Schema.bool("Take display entities along (default true)."), false)
            .prop("dry_run", Schema.bool("Change nothing; report what would happen."), false)
            .prop("allow_container_loss", Schema.bool("Go on although items in containers would be lost (default false)."), false)
            .build(),
         json -> run(new Args(json), undo, violations)));
   }

   private record DisplayAt(UUID id, int networkId, String type, double x, double y, double z, float yaw) {
   }

   private record Survey(ClientLevel level, RegionMove.Plan plan, BlockPos offset, List<BlockPos> sourceContainers,
                         List<BlockPos> destinationContainers, Map<BlockPos, String> sourceVisible, Map<BlockPos, String> oldVisible,
                         List<BlockPos> clear, List<DisplayAt> displays, List<String> violations, int replaced) {
   }

   private static JsonElement run(Args args, UndoHistory undo, BiFunction<ClientLevel, Map<BlockPos, BlockState>, List<String>> violations)
      throws Exception {
      String mode = args.string("mode", "move");
      if (!mode.equals("move") && !mode.equals("copy")) {
         throw new ToolException("mode must be move or copy");
      }

      boolean move = mode.equals("move");
      boolean allowLoss = args.bool("allow_container_loss", false);
      Survey survey = onClient(() -> survey(args, move, violations));
      List<String> notes = new ArrayList<>();
      if (!strictSupported()) {
         notes.add("this server has no strict setblock: torches and other attached blocks may drop as items on the way");
      }

      if (args.bool("dry_run", false)) {
         JsonObject out = new JsonObject();
         out.addProperty("dry_run", true);
         out.addProperty("blocks_to_change", survey.plan.changed().size());
         out.addProperty("destination_blocks_replaced", survey.replaced);
         out.addProperty("block_data", survey.sourceVisible.size() + survey.sourceContainers.size());
         out.addProperty("entities", survey.displays.size());
         if (!survey.destinationContainers.isEmpty()) {
            notes.add(survey.destinationContainers.size() + " container(s) at the destination would be replaced (refused if they hold items)");
         }

         survey.violations.stream().limit(10).forEach(v -> notes.add("PROTECTED PASSAGE: " + v));
         out.add("notes", strings(notes));
         return out;
      }

      if (!survey.violations.isEmpty()) {
         throw new ToolException("Nothing was " + verb(move) + ": " + survey.violations.size() + " block(s) would close a protected passage.\n"
            + String.join("\n", survey.violations.subList(0, Math.min(10, survey.violations.size()))));
      }

      // What is in the chests that travel, asked of the server before anything is touched.
      Map<BlockPos, String> contents = new HashMap<>();
      List<String> unreadable = new ArrayList<>();
      for (BlockPos pos : survey.sourceContainers) {
         CompoundTag tag = unreadable.isEmpty() ? Diagnostics.blockEntityTag(pos) : null;
         if (tag == null) {
            unreadable.add(pos.toShortString());
         } else if (BlockData.hasContents(tag)) {
            contents.put(pos, BlockData.withoutPosition(tag).toString());
         }
      }

      if (!unreadable.isEmpty()) {
         if (move && !allowLoss) {
            throw new ToolException("Nothing was moved: the server would not tell what is in the container(s) at "
               + String.join(" | ", unreadable.subList(0, Math.min(10, unreadable.size())))
               + ", so their items would be deleted on the way. Empty them first, or allow_container_loss=true (ask the user).");
         }

         notes.add(survey.sourceContainers.size() - contents.size() + " container(s) may arrive empty: the server would not tell what is in them");
      }

      Map<BlockPos, String> overwritten = guardContainers(survey.destinationContainers, allowLoss,
         "Nothing was " + verb(move));
      Map<UUID, CompoundTag> displayData = new HashMap<>();
      if (!move) {
         for (DisplayAt display : survey.displays) {
            CompoundTag tag = Diagnostics.entityTag(display.networkId);
            if (tag == null) {
               notes.add("display entities were not copied: the server would not tell what they look like");
               break;
            }

            displayData.put(display.id, tag);
         }
      }

      BuildQueue.Job job = onClient(() -> enqueue(survey, undo, move, contents, overwritten, displayData, notes));
      return waitFor(job, 150);
   }

   private static String verb(boolean move) {
      return move ? "moved" : "copied";
   }

   private static JsonArray strings(List<String> values) {
      JsonArray out = new JsonArray();
      values.forEach(out::add);
      return out;
   }

   private static Survey survey(Args args, boolean move, BiFunction<ClientLevel, Map<BlockPos, BlockState>, List<String>> violations) {
      ClientLevel level = level();
      requireCommand("setblock");
      BlockPos a = args.pos("from");
      BlockPos b = args.pos("to");
      BlockPos lo = new BlockPos(Math.min(a.getX(), b.getX()), Math.min(a.getY(), b.getY()), Math.min(a.getZ(), b.getZ()));
      BlockPos hi = new BlockPos(Math.max(a.getX(), b.getX()), Math.max(a.getY(), b.getY()), Math.max(a.getZ(), b.getZ()));
      if (args.has("dest") == args.has("offset")) {
         throw new ToolException("Give either dest or offset");
      }

      BlockPos offset = args.has("offset") ? args.pos("offset") : args.pos("dest").subtract(lo);
      if (offset.equals(BlockPos.ZERO)) {
         throw new ToolException("The destination is where the box already stands");
      }

      long volume = (long)(hi.getX() - lo.getX() + 1) * (hi.getY() - lo.getY() + 1) * (hi.getZ() - lo.getZ() + 1);
      if (volume * 2 > Config.MAX_BLOCKS_PER_CALL.getAsInt()) {
         throw new ToolException("The box has " + volume + " blocks; a move can take " + Config.MAX_BLOCKS_PER_CALL.getAsInt() / 2
            + " at once. Split it.");
      }

      WorldView world = WorldView.of(level);
      for (BlockPos pos : BlockPos.betweenClosed(lo, hi)) {
         if (!world.isLoaded(pos) || !world.isLoaded(pos.offset(offset))) {
            throw new ToolException("Nothing was " + verb(move) + ": " + (world.isLoaded(pos) ? "the destination at " + pos.offset(offset).toShortString()
               : "the box at " + pos.toShortString()) + " is not loaded or outside the world. Stand closer to both places.");
         }
      }

      RegionMove.Plan plan = RegionMove.plan(world, lo, hi, offset, move);
      List<BlockPos> sourceContainers = new ArrayList<>();
      Map<BlockPos, String> sourceVisible = new LinkedHashMap<>();
      for (BlockPos p : BlockPos.betweenClosed(lo, hi)) {
         BlockPos pos = p.immutable();
         if (holdsItems(level, pos)) {
            sourceContainers.add(pos);
         }

         String visible = visibleData(level, pos);
         if (visible != null) {
            sourceVisible.put(pos, visible);
         }
      }

      List<BlockPos> destinationContainers = new ArrayList<>();
      Map<BlockPos, String> oldVisible = new HashMap<>();
      List<BlockPos> clear = new ArrayList<>();
      int replaced = 0;
      for (BlockPos pos : plan.changed().keySet()) {
         boolean inSource = pos.getX() >= lo.getX() && pos.getX() <= hi.getX() && pos.getY() >= lo.getY() && pos.getY() <= hi.getY()
            && pos.getZ() >= lo.getZ() && pos.getZ() <= hi.getZ();
         if (holdsItems(level, pos) && !(move && inSource)) {
            destinationContainers.add(pos);
         }

         String visible = visibleData(level, pos);
         if (visible != null) {
            oldVisible.put(pos, visible);
         }

         if (world.get(pos).hasBlockEntity()) {
            clear.add(pos);
         }

         if (!inSource && !world.get(pos).isAir()) {
            replaced++;
         }
      }

      List<DisplayAt> displays = new ArrayList<>();
      if (args.bool("entities", true)) {
         for (Entity e : level.entitiesForRendering()) {
            if (e instanceof Display && e.getX() >= lo.getX() && e.getX() < hi.getX() + 1 && e.getY() >= lo.getY() && e.getY() < hi.getY() + 1
               && e.getZ() >= lo.getZ() && e.getZ() < hi.getZ() + 1) {
               displays.add(new DisplayAt(e.getUUID(), e.getId(), BuiltInRegistries.ENTITY_TYPE.getKey(e.getType()).toString(),
                  e.getX(), e.getY(), e.getZ(), e.getYRot()));
            }
         }
      }

      return new Survey(level, plan, offset, sourceContainers, destinationContainers, sourceVisible, oldVisible, clear, displays,
         violations.apply(level, plan.changed()), replaced);
   }

   private static BuildQueue.Job enqueue(Survey survey, UndoHistory undo, boolean move, Map<BlockPos, String> contents,
                                         Map<BlockPos, String> overwritten, Map<UUID, CompoundTag> displayData, List<String> notes) {
      ClientLevel level = level();
      if (level != survey.level) {
         throw new ToolException("Nothing was " + verb(move) + ": the player changed dimension or world.");
      }

      List<String> commands = new ArrayList<>();
      // A block with data is emptied first: set to the same state it would keep its old text or items.
      survey.clear.forEach(pos -> commands.add(clearCommand(pos)));
      commands.addAll(CommandPlanner.exactCommands(survey.plan.changed(), strictSupported()));
      Map<BlockPos, String> arriving = new LinkedHashMap<>(survey.sourceVisible);
      arriving.putAll(contents);
      if (!arriving.isEmpty()) {
         requireCommand("data");
      }

      JsonArray skipped = new JsonArray();
      Map<BlockPos, String> placedData = new HashMap<>();
      arriving.forEach((from, snbt) -> {
         BlockPos to = from.offset(survey.offset);
         try {
            BlockData.Commands data = BlockData.commands(to, TagParser.parseCompoundFully(snbt));
            commands.addAll(data.commands());
            data.skipped().forEach(skipped::add);
         } catch (CommandSyntaxException e) {
            skipped.add(to.toShortString() + ": " + e.getMessage());
         }

         if (contents.containsKey(from)) {
            placedData.put(to, snbt);
         }
      });

      List<UUID> created = new ArrayList<>();
      Map<UUID, double[]> moved = new LinkedHashMap<>();
      BlockPos o = survey.offset;
      for (DisplayAt display : survey.displays) {
         if (move) {
            commands.add(teleportCommand(display.id, display.x + o.getX(), display.y + o.getY(), display.z + o.getZ()));
            moved.put(display.id, new double[]{display.x, display.y, display.z});
         } else if (displayData.containsKey(display.id)) {
            UUID id = UUID.randomUUID();
            created.add(id);
            commands.add(Displays.summon(id, display.type, display.x + o.getX(), display.y + o.getY(), display.z + o.getZ(), display.yaw, null));
            CompoundTag original = displayData.get(display.id);
            for (String key : DISPLAY_KEYS) {
               if (!original.contains(key)) {
                  continue;
               }

               CompoundTag one = new CompoundTag();
               one.put(key, original.get(key).copy());
               String command = "data merge entity " + id + " " + one;
               if (command.length() <= BlockData.MAX_COMMAND_LENGTH) {
                  commands.add(command);
               } else {
                  skipped.add(display.type + " at " + Math.round(display.x) + " " + Math.round(display.y) + " " + Math.round(display.z)
                     + ": '" + key + "' is too long for one command");
               }
            }
         }
      }

      Map<BlockPos, String> data = new HashMap<>(survey.oldVisible);
      data.putAll(overwritten);
      if (move) {
         contents.forEach((pos, snbt) -> {
            if (survey.plan.changed().containsKey(pos)) {
               data.put(pos, snbt);
            }
         });
      }

      JsonObject info = new JsonObject();
      info.addProperty("world", worldKey(level));
      info.addProperty("blocks_to_change", survey.plan.changed().size());
      info.addProperty("block_data", arriving.size());
      info.addProperty("entities", move ? moved.size() : created.size());
      info.addProperty("destination_blocks_replaced", survey.replaced);
      if (!skipped.isEmpty()) {
         info.add("skipped", skipped);
      }

      if (!notes.isEmpty()) {
         info.add("notes", strings(notes));
      }

      int undoId = undo.push((move ? "move" : "copy") + " by " + o.getX() + " " + o.getY() + " " + o.getZ(), worldKey(level),
         survey.plan.previous(), survey.plan.changed(), data, placedData, created, moved);
      if (undoId >= 0) {
         info.addProperty("undo_id", undoId);
      }

      return BuildQueue.enqueue((move ? "move" : "copy") + " (" + survey.plan.changed().size() + ")", commands, info, survey.plan.changed());
   }
}
