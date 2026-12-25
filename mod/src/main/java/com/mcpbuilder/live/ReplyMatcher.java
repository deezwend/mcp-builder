package com.mcpbuilder.live;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;

/**
 * Tells the server's replies to the mod's own decorative commands from the replies to what the player typed.
 *
 * <p>Each command sent leaves one expectation, and one reply uses it up. A reply only matches when its translation key
 * belongs to that kind of command and, where the reply names a sound, particle or boss bar, when it is ours. So the
 * player's own "/title" or "/playsound" stays visible, whenever it was typed.
 */
public final class ReplyMatcher {
   /** A slow server answers late, but an expectation that is never answered (feedback off) must not stay for ever. */
   public static final int LIFETIME_TICKS = 200;
   private static final int MAX_PENDING = 64;
   private final Deque<Expected> pending = new ArrayDeque<>();
   /** What our boss bar is called at this point of the command stream; the server names bars by title in replies. */
   private String barTitle = "";

   private record Expected(String kind, String subject, String barTitle, long until) {
   }

   public enum Reply {
      /** Not an answer to one of our commands. */
      FOREIGN,
      SUCCESS,
      /** The boss bar was still there from an earlier session. */
      LEFTOVER_BAR,
      FAILURE,
      /** The server does not let this player address others (@a). The next ones would fail as well. */
      DENIED
   }

   /** Remembers a command that is being sent now. */
   public void sent(String command, long tick) {
      String[] parts = command.split(" ", 5);
      String root = parts[0].startsWith("minecraft:") ? parts[0].substring(10) : parts[0];
      String subject = "";
      String kind = root;
      switch (root) {
         case "playsound", "particle" -> subject = parts.length > 1 ? parts[1] : "";
         case "title" -> kind = "title." + (parts.length > 2 ? parts[2] : "");
         case "bossbar" -> {
            String verb = parts.length > 1 ? parts[1] : "";
            kind = "bossbar." + (verb.equals("set") && parts.length > 3 ? "set." + parts[3] : verb);
            subject = parts.length > 2 ? parts[2] : "";
            int text = command.indexOf("{text:\"");
            if (text >= 0) {
               this.barTitle = command.substring(text + 7, command.lastIndexOf('"')).replace("\\\"", "\"").replace("\\\\", "\\");
            }
         }
         default -> {
            // tellraw succeeds without an answer; only a refusal is ever matched.
         }
      }

      if (this.pending.size() >= MAX_PENDING) {
         this.pending.poll();
      }

      this.pending.add(new Expected(kind, subject, this.barTitle, tick + LIFETIME_TICKS));
   }

   /**
    * @param key  translation key of the message
    * @param args its arguments as text
    */
   public Reply match(String key, List<String> args, long tick) {
      this.pending.removeIf(e -> e.until() < tick);
      Iterator<Expected> it = this.pending.iterator();
      while (it.hasNext()) {
         Expected e = it.next();
         Reply reply = answer(e, key, args);
         if (reply != Reply.FOREIGN) {
            it.remove();
            return reply;
         }
      }

      return Reply.FOREIGN;
   }

   public void clear() {
      this.pending.clear();
   }

   private static Reply answer(Expected e, String key, List<String> args) {
      String first = args.isEmpty() ? "" : args.get(0);
      // "No player was found": none of the build commands selects players.
      if (key.equals("argument.entity.notfound.player") && !e.kind().equals("bossbar.remove")) {
         return Reply.FAILURE;
      }

      if (key.equals("argument.entity.selector.not_allowed")) {
         return Reply.DENIED;
      }

      switch (e.kind()) {
         case "playsound":
            return key.startsWith("commands.playsound.success") ? when(same(first, e.subject()), Reply.SUCCESS)
               : when(key.equals("commands.playsound.failed"), Reply.FAILURE);
         case "particle":
            return key.equals("commands.particle.success") ? when(same(first, e.subject()), Reply.SUCCESS)
               : when(key.equals("commands.particle.failed"), Reply.FAILURE);
         case "title.actionbar":
            return when(key.startsWith("commands.title.show.actionbar."), Reply.SUCCESS);
         case "bossbar.add":
            return key.equals("commands.bossbar.create.success") ? when(first.contains(e.barTitle()), Reply.SUCCESS)
               : when(key.equals("commands.bossbar.create.failed") && same(first, e.subject()), Reply.LEFTOVER_BAR);
         case "bossbar.remove":
            return key.equals("commands.bossbar.remove.success") ? when(first.contains(e.barTitle()), Reply.SUCCESS) : unknownBar(e, key, first);
         default:
            if (e.kind().startsWith("bossbar.set.")) {
               String property = e.kind().substring("bossbar.".length());
               if (key.startsWith("commands.bossbar." + property + ".")) {
                  // "unchanged" is an error to the server and fine for us. It does not name the bar.
                  return when(args.isEmpty() || first.contains(e.barTitle()), Reply.SUCCESS);
               }

               return unknownBar(e, key, first);
            }

            return Reply.FOREIGN;
      }
   }

   private static Reply unknownBar(Expected e, String key, String first) {
      return when(key.equals("commands.bossbar.unknown") && same(first, e.subject()), Reply.FAILURE);
   }

   private static Reply when(boolean matches, Reply reply) {
      return matches ? reply : Reply.FOREIGN;
   }

   private static boolean same(String told, String ours) {
      return withNamespace(told).equals(withNamespace(ours));
   }

   private static String withNamespace(String id) {
      String lower = id.toLowerCase(Locale.ROOT);
      return lower.indexOf(':') < 0 ? "minecraft:" + lower : lower;
   }
}
