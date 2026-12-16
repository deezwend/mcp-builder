package com.mcpbuilder.world;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.RegistryAccess;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.world.Clearable;
import net.minecraft.world.Container;
import net.minecraft.world.level.block.entity.BannerBlockEntity;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.DecoratedPotBlockEntity;
import net.minecraft.world.level.block.entity.SignBlockEntity;
import net.minecraft.world.level.block.entity.SkullBlockEntity;

/**
 * What a block holds beyond its state: sign text, banner patterns, a head's owner, the items in a chest.
 * Read as NBT, written back as /data commands that each fit into one chat command.
 */
public final class BlockData {
   public static final int MAX_COMMAND_LENGTH = 256;

   private BlockData() {
   }

   /** Whether replacing this block entity can destroy items. */
   public static boolean holdsItems(BlockEntity entity) {
      return entity instanceof Container || entity instanceof Clearable;
   }

   /** Whether server NBT of a block entity says there is something in it. An unopened loot chest counts. */
   public static boolean hasContents(CompoundTag tag) {
      if (tag.get("Items") instanceof ListTag items && !items.isEmpty()) {
         return true;
      }

      return tag.contains("Book") || tag.contains("RecordItem") || tag.contains("item") || tag.contains("LootTable");
   }

   /**
    * The data of a block entity whose contents the client knows by itself, or null: signs, banners, heads and
    * decorated pots. Items in containers are only known to the server.
    */
   public static CompoundTag visibleData(BlockEntity entity, RegistryAccess registries) {
      if (!(entity instanceof SignBlockEntity || entity instanceof BannerBlockEntity || entity instanceof SkullBlockEntity
         || entity instanceof DecoratedPotBlockEntity)) {
         return null;
      }

      CompoundTag tag = entity.saveWithoutMetadata(registries);
      tag.remove("components");
      return tag.isEmpty() ? null : tag;
   }

   /** Whether the items in a container are the ones described by snbt (null: there is nothing to compare with). */
   public static boolean sameItems(CompoundTag tag, String snbt) {
      if (snbt == null) {
         return false;
      }

      try {
         Tag expected = net.minecraft.nbt.TagParser.parseCompoundFully(snbt).get("Items");
         return expected != null && expected.equals(tag.get("Items"));
      } catch (com.mojang.brigadier.exceptions.CommandSyntaxException e) {
         return false;
      }
   }

   public static CompoundTag withoutPosition(CompoundTag tag) {
      CompoundTag copy = tag.copy();
      for (String key : new String[]{"id", "x", "y", "z", "keepPacked"}) {
         copy.remove(key);
      }

      return copy;
   }

   /**
    * @param skipped paths that cannot be written through a command, with the reason
    */
   public record Commands(List<String> commands, List<String> skipped) {
   }

   public static Commands commands(BlockPos pos, CompoundTag tag) {
      Writer writer = new Writer(pos);
      if (tag.isEmpty()) {
         return new Commands(List.of(), List.of());
      }

      String whole = "data merge block " + writer.at + " " + tag;
      if (fits(whole)) {
         return new Commands(List.of(whole), List.of());
      }

      for (String key : tag.keySet()) {
         writer.set(key(key), tag.get(key));
      }

      return new Commands(writer.commands, writer.skipped);
   }

   private static boolean fits(String command) {
      return command.length() <= MAX_COMMAND_LENGTH && sendable(command);
   }

   /** A control character or a section sign in a command gets the player kicked. */
   private static boolean sendable(String command) {
      for (int i = 0; i < command.length(); i++) {
         char c = command.charAt(i);
         if (c < ' ' || c == 0x7F || c == 0xA7) {
            return false;
         }
      }

      return true;
   }

   private static String key(String key) {
      return key.matches("[A-Za-z0-9_-]+") ? key : "\"" + key.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
   }

   private static final class Writer {
      final String at;
      final List<String> commands = new ArrayList<>();
      final List<String> skipped = new ArrayList<>();

      Writer(BlockPos pos) {
         this.at = pos.getX() + " " + pos.getY() + " " + pos.getZ();
      }

      private String modify(String path, String how, Object value) {
         return "data modify block " + this.at + " " + path + " " + how + " value " + value;
      }

      void set(String path, Tag value) {
         String direct = this.modify(path, "set", value);
         if (fits(direct)) {
            this.commands.add(direct);
         } else if (value instanceof CompoundTag compound && fits(this.modify(path, "set", "{}"))) {
            this.commands.add(this.modify(path, "set", "{}"));
            this.fields(path, compound);
         } else if (value instanceof ListTag list && fits(this.modify(path, "set", "[]"))) {
            this.commands.add(this.modify(path, "set", "[]"));
            this.elements(path, list);
         } else {
            this.skip(path, direct);
         }
      }

      private void fields(String path, CompoundTag compound) {
         for (String k : compound.keySet()) {
            this.set(path + "." + key(k), compound.get(k));
         }
      }

      private void elements(String path, ListTag list) {
         int index = 0;

         for (Tag element : list) {
            String direct = this.modify(path, "append", element);
            String here = path + "[" + index + "]";
            if (fits(direct)) {
               this.commands.add(direct);
               index++;
            } else if (element instanceof CompoundTag compound && fits(this.modify(path, "append", "{}"))) {
               this.commands.add(this.modify(path, "append", "{}"));
               this.fields(here, compound);
               index++;
            } else if (element instanceof ListTag inner && fits(this.modify(path, "append", "[]"))) {
               this.commands.add(this.modify(path, "append", "[]"));
               this.elements(here, inner);
               index++;
            } else {
               this.skip(here, direct);
               // Lines of a sign keep their places: an empty one stands in for the one that did not fit.
               if (element instanceof StringTag && fits(this.modify(path, "append", "\"\""))) {
                  this.commands.add(this.modify(path, "append", "\"\""));
                  index++;
               }
            }
         }
      }

      private void skip(String path, String command) {
         this.skipped.add(this.at + " " + path + (sendable(command)
            ? ": too long for one command (" + command.length() + " characters)"
            : ": contains a character that cannot be sent in a command"));
      }
   }
}
