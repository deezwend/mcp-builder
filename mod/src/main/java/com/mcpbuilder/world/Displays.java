package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.mcp.ToolException;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.Direction;
import net.minecraft.core.UUIDUtil;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.FloatTag;
import net.minecraft.nbt.IntArrayTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Turns "this text, this tall, on that wall" into summon and data commands for a display entity: the position, the
 * facing, the scale and the split into commands short enough for chat.
 */
public final class Displays {
   /** A font pixel at scale 1. */
   static final double PIXEL = 0.025;
   /** Height of a capital letter and of a whole line, in font pixels. */
   static final int CAPITAL = 7;
   static final int LINE = 10;
   /** How far in front of a wall face flat displays stand, so they do not flicker against it. */
   static final double CLEARANCE = 0.03;
   private static final int TEXT_CHUNK = 90;

   private Displays() {
   }

   /** Width of one line of text in font pixels. The game's font knows; tests use a fixed width. */
   public interface Measure {
      int width(String line, boolean bold);
   }

   public record Planned(UUID id, String kind, double x, double y, double z, double width, double height, List<String> commands) {
   }

   public static Planned plan(JsonObject spec, String tag, UUID id, Measure measure) {
      String kind = text(spec, "kind", null);
      if (kind == null) {
         throw new ToolException("Every display needs kind: text, block or item");
      }

      Direction face = face(spec);
      float yaw = face == null ? 0 : switch (face) {
         case WEST -> 90;
         case NORTH -> 180;
         case EAST -> -90;
         default -> 0;
      };
      double[] anchor = anchor(spec, face);
      CompoundTag data = new CompoundTag();
      List<String> textCommands = new ArrayList<>();
      double width;
      double height;
      double y = anchor[1];
      double out = 0;

      switch (kind) {
         case "text" -> {
            String content = text(spec, "text", null);
            if (content == null || content.isEmpty()) {
               throw new ToolException("A text display needs 'text'");
            }

            boolean bold = flag(spec, "bold");
            double letter = number(spec, "height", 0.5);
            positive(letter, "height");
            double scale = letter / (CAPITAL * PIXEL);
            String[] lines = content.split("\n", -1);
            int widest = 1;
            for (String line : lines) {
               widest = Math.max(widest, measure.width(line, bold));
            }

            if (spec.has("max_width")) {
               double max = number(spec, "max_width", 0);
               positive(max, "max_width");
               scale = Math.min(scale, max / (widest * PIXEL));
            }

            width = widest * PIXEL * scale;
            height = lines.length * LINE * PIXEL * scale;
            // The game hangs text above its position; the caller gives the middle.
            y -= height / 2;
            textCommands = textCommands(id, content, text(spec, "color", null), bold);
            data.put("transformation", transformation(0, 0, 0, scale, scale, scale));
            data.putInt("line_width", Math.max(200, widest + 10));
            String background = text(spec, "background", null);
            if (background != null) {
               data.putInt("background", argb(background));
            }
         }
         case "block" -> {
            String block = text(spec, "block", null);
            if (block == null) {
               throw new ToolException("A block display needs 'block'");
            }

            double[] size = size3(spec);
            width = size[0];
            height = size[1];
            if (spec.has("wall")) {
               out = size[2] / 2 - CLEARANCE;
               y -= height / 2;
            }

            data.put("block_state", BlockState.CODEC.encodeStart(NbtOps.INSTANCE, state(block)).getOrThrow());
            // The model runs from 0 to 1; centre it on the position so that the facing turns it in place.
            data.put("transformation", transformation(-size[0] / 2, 0, -size[2] / 2, size[0], size[1], size[2]));
         }
         case "item" -> {
            String item = text(spec, "item", null);
            if (item == null) {
               throw new ToolException("An item display needs 'item'");
            }

            Identifier key = Identifier.tryParse(item);
            if (key == null || !BuiltInRegistries.ITEM.containsKey(key)) {
               throw new ToolException("Unknown item: " + item);
            }

            double size = number(spec, "size", 0.5);
            positive(size, "size");
            width = size;
            height = size;
            CompoundTag stack = new CompoundTag();
            stack.putString("id", key.toString());
            stack.putInt("count", 1);
            data.put("item", stack);
            data.put("transformation", transformation(0, 0, 0, size, size, size));
         }
         default -> throw new ToolException("kind must be text, block or item, not '" + kind + "'");
      }

      double[] shift = vector(spec, "offset", new double[3]);
      Direction front = face == null ? Direction.SOUTH : face;
      // The reader looks at the face, so their right hand is counterclockwise from the way it points.
      Direction right = front.getCounterClockWise();
      double x = anchor[0] + right.getStepX() * shift[0] + front.getStepX() * (shift[2] + out);
      double z = anchor[2] + right.getStepZ() * shift[0] + front.getStepZ() * (shift[2] + out);
      y += shift[1];

      if (flag(spec, "billboard")) {
         data.putString("billboard", "center");
      }

      if (flag(spec, "glow")) {
         CompoundTag light = new CompoundTag();
         light.putInt("sky", 15);
         light.putInt("block", 15);
         data.put("brightness", light);
      }

      List<String> commands = new ArrayList<>();
      commands.add(summon(id, "minecraft:" + kind + "_display", x, y, z, yaw, tag));
      // One key per command: each value is complete, so the entity is valid after every step.
      for (String key : data.keySet()) {
         CompoundTag one = new CompoundTag();
         one.put(key, data.get(key));
         commands.add("data merge entity " + id + " " + one);
      }

      commands.addAll(textCommands);
      for (String command : commands) {
         String refused = CommandGuard.refusal(command);
         if (refused != null) {
            throw new ToolException(refused + "\nCommand: " + command);
         }
      }

      return new Planned(id, kind, round(x), round(y), round(z), round(width), round(height), commands);
   }

   public static String summon(UUID id, String type, double x, double y, double z, float yaw, String tag) {
      CompoundTag nbt = new CompoundTag();
      nbt.put("UUID", new IntArrayTag(UUIDUtil.uuidToIntArray(id)));
      if (yaw != 0) {
         ListTag rotation = new ListTag();
         rotation.add(FloatTag.valueOf(yaw));
         rotation.add(FloatTag.valueOf(0));
         nbt.put("Rotation", rotation);
      }

      if (tag != null) {
         ListTag tags = new ListTag();
         tags.add(StringTag.valueOf(tag));
         nbt.put("Tags", tags);
      }

      return "summon " + type + " " + coordinate(x) + " " + coordinate(y) + " " + coordinate(z) + " " + nbt;
   }

   /** The text goes in first as a short component and grows by pieces, so any length fits through chat. */
   static List<String> textCommands(UUID id, String content, String color, boolean bold) {
      CompoundTag head = new CompoundTag();
      head.putString("text", "");
      if (color != null) {
         head.putString("color", color.toLowerCase(Locale.ROOT));
      }

      if (bold) {
         head.putBoolean("bold", true);
      }

      List<String> out = new ArrayList<>();
      CompoundTag whole = head.copy();
      whole.putString("text", content);
      String direct = "data merge entity " + id + " {text:" + whole + "}";
      if (CommandGuard.refusal(direct) == null) {
         out.add(direct);
         return out;
      }

      out.add("data merge entity " + id + " {text:" + head + "}");
      String how = "set value [%s]";
      int from = 0;

      while (from < content.length()) {
         int to = Math.min(content.length(), from + TEXT_CHUNK);
         String command;
         // Escaped characters take more room than they look; shorten the piece until the command fits.
         while (true) {
            if (to < content.length() && Character.isHighSurrogate(content.charAt(to - 1))) {
               to--;
            }

            CompoundTag piece = new CompoundTag();
            piece.putString("text", content.substring(from, to));
            command = "data modify entity " + id + " text.extra " + String.format(how, piece);
            if (CommandGuard.refusal(command) == null || to - from <= 2) {
               break;
            }

            to = from + (to - from) / 2;
         }

         out.add(command);
         how = "append value %s";
         from = to;
      }

      return out;
   }

   private static CompoundTag transformation(double tx, double ty, double tz, double sx, double sy, double sz) {
      CompoundTag t = new CompoundTag();
      t.put("left_rotation", floats(0, 0, 0, 1));
      t.put("right_rotation", floats(0, 0, 0, 1));
      t.put("translation", floats(tx, ty, tz));
      t.put("scale", floats(sx, sy, sz));
      return t;
   }

   private static ListTag floats(double... values) {
      ListTag list = new ListTag();
      for (double v : values) {
         list.add(FloatTag.valueOf((float)(Math.round(v * 1000) / 1000.0)));
      }

      return list;
   }

   private static double[] anchor(JsonObject spec, Direction face) {
      if (spec.has("wall") == spec.has("at")) {
         throw new ToolException("A display needs either 'wall' (with face) or 'at'");
      }

      if (spec.has("at")) {
         return vector(spec, "at", null);
      }

      if (face == null) {
         throw new ToolException("'wall' needs 'face': the side of the wall the display is seen from");
      }

      double[] wall = vector(spec, "wall", null);
      return new double[]{
         Math.floor(wall[0]) + 0.5 + face.getStepX() * (0.5 + CLEARANCE),
         Math.floor(wall[1]) + 0.5,
         Math.floor(wall[2]) + 0.5 + face.getStepZ() * (0.5 + CLEARANCE)
      };
   }

   private static Direction face(JsonObject spec) {
      String name = text(spec, "face", null);
      if (name == null) {
         return null;
      }

      Direction face = Direction.byName(name);
      if (face == null || !face.getAxis().isHorizontal()) {
         throw new ToolException("'face' must be north, south, east or west");
      }

      return face;
   }

   private static BlockState state(String block) {
      try {
         return BlockStateParser.parseForBlock(BuiltInRegistries.BLOCK, block, false).blockState();
      } catch (CommandSyntaxException e) {
         throw new ToolException("Invalid block state '" + block + "': " + e.getMessage());
      }
   }

   private static int argb(String value) {
      if (value.equalsIgnoreCase("none")) {
         return 0;
      }

      String hex = value.startsWith("#") ? value.substring(1) : value;
      if (!hex.matches("[0-9a-fA-F]{6}|[0-9a-fA-F]{8}")) {
         throw new ToolException("background must be none, #rrggbb or #aarrggbb");
      }

      long parsed = Long.parseLong(hex, 16);
      return (int)(hex.length() == 6 ? parsed | 0xFF000000L : parsed);
   }

   private static double[] size3(JsonObject spec) {
      if (!spec.has("size")) {
         return new double[]{1, 1, 1};
      }

      JsonElement e = spec.get("size");
      double[] size;
      if (e.isJsonPrimitive()) {
         size = new double[]{e.getAsDouble(), e.getAsDouble(), e.getAsDouble()};
      } else {
         size = vector(spec, "size", null);
      }

      for (double v : size) {
         positive(v, "size");
      }

      return size;
   }

   private static double[] vector(JsonObject spec, String key, double[] fallback) {
      if (!spec.has(key) || spec.get(key).isJsonNull()) {
         return fallback;
      }

      JsonElement e = spec.get(key);
      if (!e.isJsonArray() || e.getAsJsonArray().size() != 3) {
         throw new ToolException("'" + key + "' must be [x, y, z]");
      }

      JsonArray a = e.getAsJsonArray();
      return new double[]{a.get(0).getAsDouble(), a.get(1).getAsDouble(), a.get(2).getAsDouble()};
   }

   private static String text(JsonObject spec, String key, String fallback) {
      return spec.has(key) && !spec.get(key).isJsonNull() ? spec.get(key).getAsString() : fallback;
   }

   private static double number(JsonObject spec, String key, double fallback) {
      return spec.has(key) && !spec.get(key).isJsonNull() ? spec.get(key).getAsDouble() : fallback;
   }

   private static boolean flag(JsonObject spec, String key) {
      return spec.has(key) && !spec.get(key).isJsonNull() && spec.get(key).getAsBoolean();
   }

   private static void positive(double value, String key) {
      if (!(value > 0) || value > 512) {
         throw new ToolException("'" + key + "' must be more than 0 and at most 512 blocks");
      }
   }

   private static String coordinate(double value) {
      return String.format(Locale.ROOT, "%.3f", value);
   }

   private static double round(double value) {
      return Math.round(value * 1000) / 1000.0;
   }
}
