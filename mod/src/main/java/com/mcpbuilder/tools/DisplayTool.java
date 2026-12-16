package com.mcpbuilder.tools;

import static com.mcpbuilder.tools.BuilderTools.*;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.client.BuildQueue;
import com.mcpbuilder.mcp.Tool;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.world.Describe;
import com.mcpbuilder.world.Displays;
import com.mcpbuilder.world.UndoHistory;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.Entity;

/** The build_display tool: text, block and item displays from a description instead of summon NBT. */
final class DisplayTool {
   private static final int MAX_DISPLAYS = 512;

   private DisplayTool() {
   }

   static void register(List<Tool> tools, UndoHistory undo) {
      tools.add(new Tool("build_display",
         "Create text, block or item display entities: displays is a list of {kind, text|block|item, wall+face or at, height|size, ...}. "
            + "Or remove_tag to delete the display entities carrying a tag. Created displays are one undo step.",
         Schema.object()
            .prop("displays", Schema.array("What to create.", Schema.anyObject("One display.")), false)
            .prop("tag", Schema.string("Scoreboard tag for all of them."), false)
            .prop("remove_tag", Schema.string("Remove the display entities with this tag instead."), false)
            .build(),
         json -> run(new Args(json), undo)));
   }

   private static String tag(Args args, String key) {
      if (!args.has(key)) {
         return null;
      }

      String tag = args.string(key);
      if (!tag.matches("[A-Za-z0-9_.-]{1,40}")) {
         throw new ToolException("'" + key + "' may use letters, digits, _ . and - and be at most 40 characters");
      }

      return tag;
   }

   private static JsonElement run(Args args, UndoHistory undo) throws Exception {
      String remove = tag(args, "remove_tag");
      if (remove != null) {
         if (args.has("displays")) {
            throw new ToolException("Give displays or remove_tag, not both");
         }

         return waitFor(onClient(() -> {
            level();
            requireCommand("kill");
            String kill = hasCommand("minecraft:kill") ? "minecraft:kill" : "kill";
            List<String> commands = new ArrayList<>();
            for (String kind : new String[]{"text", "block", "item"}) {
               commands.add(kill + " @e[type=minecraft:" + kind + "_display,tag=" + remove + "]");
            }

            return BuildQueue.enqueue("remove displays " + remove, commands, new JsonObject());
         }), 30);
      }

      String tag = tag(args, "tag");
      JsonArray specs = args.array("displays");
      if (specs.isEmpty() || specs.size() > MAX_DISPLAYS) {
         throw new ToolException("'displays' needs 1.." + MAX_DISPLAYS + " entries");
      }

      List<Displays.Planned> planned = new ArrayList<>();
      BuildQueue.Job job = onClient(() -> {
         ClientLevel level = level();
         requireCommand("summon");
         requireCommand("data");
         Displays.Measure measure = (line, bold) -> Minecraft.getInstance().font
            .width(bold ? Component.literal(line).withStyle(ChatFormatting.BOLD) : Component.literal(line));
         List<String> commands = new ArrayList<>();
         List<UUID> ids = new ArrayList<>();
         // Everything is worked out before the first command, so a mistake in entry 40 creates nothing.
         for (int i = 0; i < specs.size(); i++) {
            try {
               Displays.Planned one = Displays.plan(specs.get(i).getAsJsonObject(), tag, UUID.randomUUID(), measure);
               planned.add(one);
               ids.add(one.id());
               commands.addAll(one.commands());
            } catch (ToolException e) {
               throw new ToolException("displays[" + i + "]: " + e.getMessage() + "\nNothing was created.");
            }
         }

         JsonObject info = new JsonObject();
         int undoId = undo.push("display (" + ids.size() + ")" + (tag == null ? "" : " " + tag), worldKey(level),
            Map.of(), Map.of(), Map.of(), Map.of(), ids, Map.of());
         if (undoId >= 0) {
            info.addProperty("undo_id", undoId);
         }

         return BuildQueue.enqueue("display (" + ids.size() + ")", commands, info);
      });
      JsonObject result = waitFor(job, 100).getAsJsonObject();
      JsonArray list = new JsonArray();
      for (Displays.Planned one : planned) {
         JsonObject o = new JsonObject();
         o.addProperty("kind", one.kind());
         o.addProperty("uuid", one.id().toString());
         o.add("pos", position(one));
         o.addProperty("width", one.width());
         o.addProperty("height", one.height());
         list.add(o);
      }

      result.add("displays", list);
      if ("done".equals(result.has("state") ? result.get("state").getAsString() : null)) {
         JsonArray missing = notSeen(planned);
         if (!missing.isEmpty()) {
            List<String> repairs = airFallbackCommands(planned);
            if (!repairs.isEmpty()) {
               waitFor(onClient(() -> BuildQueue.enqueue("display block_state fallback", repairs, new JsonObject())), 45);
               missing = notSeen(planned);
            }
         }
         if (!missing.isEmpty()) {
            result.add("not_seen", missing);
         }
      }

      return result;
   }

   private static List<String> airFallbackCommands(List<Displays.Planned> planned) throws Exception {
      return onClient(() -> {
         Map<UUID, Entity> seen = new HashMap<>();
         for (Entity e : level().entitiesForRendering()) {
            seen.put(e.getUUID(), e);
         }

         List<String> repairs = new ArrayList<>();
         for (Displays.Planned one : planned) {
            if ("block".equals(one.kind()) && one.fallbackBlockCommand() != null) {
               Entity e = seen.get(one.id());
               if (e != null && Diagnostics.display(e).toString().contains("minecraft:air")) {
                  repairs.add(one.fallbackBlockCommand());
               }
            }
         }
         return repairs;
      });
   }

   private static JsonArray position(Displays.Planned one) {
      JsonArray pos = new JsonArray();
      pos.add(one.x());
      pos.add(one.y());
      pos.add(one.z());
      return pos;
   }

   /** What should be in the world now and is not, after giving the server a moment to send it. */
   private static JsonArray notSeen(List<Displays.Planned> planned) throws Exception {
      JsonArray missing = new JsonArray();

      for (int attempt = 0; attempt < 6; attempt++) {
         Thread.sleep(400L);
         missing = onClient(() -> {
            Map<UUID, Entity> seen = new HashMap<>();
            for (Entity e : level().entitiesForRendering()) {
               seen.put(e.getUUID(), e);
            }

            JsonArray out = new JsonArray();
            for (Displays.Planned one : planned) {
               Entity e = seen.get(one.id());
               String where = one.kind() + " at " + one.x() + " " + one.y() + " " + one.z();
               if (e == null) {
                  out.add(where + ": no such entity (refused by the server, or too far away to see)");
               } else if (one.kind().equals("block") && Diagnostics.display(e).toString().contains("minecraft:air")) {
                  out.add(where + ": the entity is there but shows air");
               }
            }

            return out;
         });
         if (missing.isEmpty()) {
            break;
         }
      }

      return missing;
   }
}
