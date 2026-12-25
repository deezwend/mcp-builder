package com.mcpbuilder.live;

import com.mcpbuilder.world.CommandGuard;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.function.UnaryOperator;

/**
 * Writes the commands other players see: chat lines, the action bar, the boss bar, sounds and particles.
 * Every command returned here passes {@link CommandGuard}: text that does not fit is split or shortened,
 * because a command that is too long or holds a control character disconnects the player.
 */
public final class ShowCommands {
   /** Chat lines one message may take; the rest is cut with an ellipsis. */
   public static final int MAX_LINES = 4;
   private static final int BAR_CELLS = 20;
   private static final String ELLIPSIS = "…";

   /** What the message is about; decides colour and sound. */
   public enum Tone {
      INFO("white", "blue", "minecraft:block.note_block.pling", 1.2F),
      SUCCESS("green", "green", "minecraft:ui.toast.challenge_complete", 1.0F),
      WARNING("yellow", "yellow", "minecraft:block.note_block.bass", 1.0F),
      ERROR("red", "red", "minecraft:block.note_block.bass", 0.6F);

      public final String color;
      public final String barColor;
      public final String sound;
      public final float pitch;

      Tone(String color, String barColor, String sound, float pitch) {
         this.color = color;
         this.barColor = barColor;
         this.sound = sound;
         this.pitch = pitch;
      }

      public static Tone parse(String name) {
         for (Tone tone : values()) {
            if (tone.name().equalsIgnoreCase(name)) {
               return tone;
            }
         }

         return null;
      }
   }

   private final UnaryOperator<String> root;

   /** @param root turns "title" into the name to send, e.g. "minecraft:title" where a plugin took the short one */
   public ShowCommands(UnaryOperator<String> root) {
      this.root = root;
   }

   /** Text as it may stand in a command: no control characters, no section signs, single spaces. */
   public static String clean(String text) {
      StringBuilder out = new StringBuilder(text.length());
      for (int i = 0; i < text.length(); i++) {
         char c = text.charAt(i);
         if (c == 0xA7) {
            i++; // the colour code behind it means nothing without the sign
         } else if (Character.isHighSurrogate(c) && i + 1 < text.length() && Character.isLowSurrogate(text.charAt(i + 1))) {
            out.append(c).append(text.charAt(++i));
         } else if (Character.isSurrogate(c)) {
            continue; // half a character cannot be encoded
         } else if (c < ' ' || c == 0x7F || Character.isWhitespace(c)) {
            if (!out.isEmpty() && out.charAt(out.length() - 1) != ' ') {
               out.append(' ');
            }
         } else {
            out.append(c);
         }
      }

      return out.toString().strip();
   }

   static String quote(String text) {
      return '"' + text.replace("\\", "\\\\").replace("\"", "\\\"") + '"';
   }

   /** One or more tellraw commands for everybody. */
   public List<String> chat(String speaker, String message, Tone tone) {
      String name = shorten(clean(speaker), 32);
      String head = this.root.apply("tellraw") + " @a [{text:" + quote("[" + name + "] ") + ",color:\"gold\"},{text:";
      String tail = ",color:\"" + tone.color + "\"}]";
      List<String> out = new ArrayList<>();
      String rest = clean(message);

      while (!rest.isEmpty()) {
         boolean lastLine = out.size() == MAX_LINES - 1;
         int fits = fitting(rest, CommandGuard.MAX_LENGTH - head.length() - tail.length() - 2);
         String part;
         if (fits == rest.length()) {
            part = rest;
            rest = "";
         } else if (lastLine) {
            part = rest.substring(0, fitting(rest, CommandGuard.MAX_LENGTH - head.length() - tail.length() - 3)).strip() + ELLIPSIS;
            rest = "";
         } else {
            int space = rest.lastIndexOf(' ', fits);
            int cut = space > fits / 2 ? space : fits;
            part = rest.substring(0, cut).strip();
            rest = rest.substring(cut).strip();
         }

         out.add(head + quote(part) + tail);
      }

      return out;
   }

   /** The action bar with a progress bar; percent below 0 shows only the text. */
   public String actionBar(String text, int percent, String color) {
      StringBuilder parts = new StringBuilder("[");
      if (percent >= 0) {
         int filled = Math.round(Math.min(100, percent) * BAR_CELLS / 100F);
         // Two parts of one character each: short enough to leave room for the text.
         parts.append("{text:\"").append("|".repeat(filled)).append("\",color:\"green\"},{text:\"")
            .append("|".repeat(BAR_CELLS - filled)).append("\",color:\"dark_gray\"},{text:\" ").append(Math.min(100, percent))
            .append("% \",color:\"white\"},");
      }

      String head = this.root.apply("title") + " @a actionbar " + parts + "{text:";
      String tail = ",color:\"" + color + "\"}]";
      return head + quote(shortenQuoted(clean(text), CommandGuard.MAX_LENGTH - head.length() - tail.length() - 2)) + tail;
   }

   public String clearActionBar() {
      return this.root.apply("title") + " @a actionbar \"\"";
   }

   /**
    * Makes the boss bar appear. Every property is set, not only added: a bar left behind by an earlier session makes
    * "add" fail, and the commands after it then bring the old one up to date.
    */
   public List<String> bossBarStart(String id, String title, int percent, Tone tone) {
      String set = this.root.apply("bossbar") + " set " + id + " ";
      return List.of(
         this.titled(this.root.apply("bossbar") + " add " + id + " ", title),
         this.titled(set + "name ", title),
         set + "color " + tone.barColor,
         set + "value " + Math.max(0, Math.min(100, percent)),
         set + "players @a"
      );
   }

   public String bossBarValue(String id, int percent) {
      return this.root.apply("bossbar") + " set " + id + " value " + Math.max(0, Math.min(100, percent));
   }

   public String bossBarName(String id, String title) {
      return this.titled(this.root.apply("bossbar") + " set " + id + " name ", title);
   }

   public String bossBarRemove(String id) {
      return this.root.apply("bossbar") + " remove " + id;
   }

   private String titled(String head, String title) {
      return head + "{text:" + quote(shortenQuoted(clean(title), Math.min(100, CommandGuard.MAX_LENGTH - head.length() - 10))) + "}";
   }

   /** A boss bar id of this player's own, so that two players with the mod do not share one bar. */
   public static String bossBarId(String playerName) {
      String safe = playerName.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9_.-]", "_");
      return "mcpbuilder:" + (safe.length() > 40 ? safe.substring(0, 40) : safe);
   }

   /**
    * A sound for every player in this world, equally loud wherever they stand. The source is put out of everybody's
    * range on purpose: for a listener out of range the server plays the sound two blocks from their own head at the
    * minimum volume (the last argument).
    */
   public String sound(String sound, float volume, float pitch) {
      return this.root.apply("playsound") + " " + sound + " master @a ~ ~100000 ~ 1 "
         + String.format(Locale.ROOT, "%.2f %.2f", pitch, Math.max(0F, Math.min(1F, volume)));
   }

   /** Particles over the top of a finished box: the middle and, on wide builds, the corners. */
   public List<String> particles(Box box) {
      List<double[]> at = new ArrayList<>();
      double cx = (box.minX() + box.maxX() + 1) / 2.0;
      double cz = (box.minZ() + box.maxZ() + 1) / 2.0;
      double y = box.maxY() + 1.5;
      double spreadX = Math.min(12, Math.max(0.5, (box.maxX() - box.minX() + 1) / 4.0));
      double spreadZ = Math.min(12, Math.max(0.5, (box.maxZ() - box.minZ() + 1) / 4.0));
      at.add(new double[]{cx, y, cz});
      if (box.maxX() - box.minX() >= 12 || box.maxZ() - box.minZ() >= 12) {
         for (double x : new double[]{box.minX() + 0.5, box.maxX() + 0.5}) {
            for (double z : new double[]{box.minZ() + 0.5, box.maxZ() + 0.5}) {
               at.add(new double[]{x, y, z});
            }
         }
      }

      List<String> out = new ArrayList<>();
      for (double[] p : at) {
         boolean middle = out.isEmpty();
         out.add(this.root.apply("particle") + String.format(Locale.ROOT, " minecraft:happy_villager %.1f %.1f %.1f %.1f 0.8 %.1f 0.1 %d force @a",
            p[0], p[1], p[2], middle ? spreadX : 1.0, middle ? spreadZ : 1.0, middle ? 60 : 15));
      }

      return out;
   }

   /** How many characters of the text fit once quotes and backslashes are escaped; never cuts a pair in half. */
   static int fitting(String text, int room) {
      int used = 0;
      int i = 0;
      while (i < text.length()) {
         int width = Character.isHighSurrogate(text.charAt(i)) && i + 1 < text.length() ? 2 : 1;
         int cost = text.charAt(i) == '"' || text.charAt(i) == '\\' ? 2 : width;
         if (used + cost > room) {
            break;
         }

         used += cost;
         i += width;
      }

      return i;
   }

   private static String shortenQuoted(String text, int room) {
      return fitting(text, room) == text.length() ? text : text.substring(0, fitting(text, Math.max(0, room - 1))).strip() + ELLIPSIS;
   }

   private static String shorten(String text, int max) {
      return shortenQuoted(text, max);
   }
}
