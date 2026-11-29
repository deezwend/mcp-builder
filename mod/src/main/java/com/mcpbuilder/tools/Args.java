package com.mcpbuilder.tools;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.mcp.ToolException;
import net.minecraft.core.BlockPos;

final class Args {
   private final JsonObject json;

   Args(JsonObject json) {
      this.json = json;
   }

   boolean has(String key) {
      return this.json.has(key) && !this.json.get(key).isJsonNull();
   }

   JsonElement raw(String key) {
      if (!this.has(key)) {
         throw new ToolException("Missing argument: " + key);
      } else {
         return this.json.get(key);
      }
   }

   String string(String key) {
      return this.raw(key).getAsString();
   }

   String string(String key, String fallback) {
      return this.has(key) ? this.json.get(key).getAsString() : fallback;
   }

   int integer(String key, int fallback) {
      return this.has(key) ? this.json.get(key).getAsInt() : fallback;
   }

   double number(String key, double fallback) {
      return this.has(key) ? this.json.get(key).getAsDouble() : fallback;
   }

   boolean bool(String key, boolean fallback) {
      return this.has(key) ? this.json.get(key).getAsBoolean() : fallback;
   }

   JsonArray array(String key) {
      JsonElement e = this.raw(key);
      if (!e.isJsonArray()) {
         throw new ToolException("Argument '" + key + "' must be an array");
      } else {
         return e.getAsJsonArray();
      }
   }

   JsonObject object(String key) {
      JsonElement e = this.raw(key);
      if (!e.isJsonObject()) {
         throw new ToolException("Argument '" + key + "' must be an object");
      } else {
         return e.getAsJsonObject();
      }
   }

   BlockPos pos(String key) {
      return pos(this.raw(key), key);
   }

   BlockPos pos(String key, BlockPos fallback) {
      return this.has(key) ? this.pos(key) : fallback;
   }

   static BlockPos pos(JsonElement e, String what) {
      if (e.isJsonArray() && e.getAsJsonArray().size() == 3) {
         JsonArray a = e.getAsJsonArray();
         return new BlockPos(a.get(0).getAsInt(), a.get(1).getAsInt(), a.get(2).getAsInt());
      } else {
         throw new ToolException("'" + what + "' must be [x, y, z]");
      }
   }

   int[] xz(String key) {
      JsonArray a = this.array(key);
      if (a.size() != 2) {
         throw new ToolException("'" + key + "' must be [x, z]");
      } else {
         return new int[]{a.get(0).getAsInt(), a.get(1).getAsInt()};
      }
   }
}
