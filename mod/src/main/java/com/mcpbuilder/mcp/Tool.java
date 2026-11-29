package com.mcpbuilder.mcp;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

public record Tool(String name, String description, JsonObject inputSchema, Tool.Handler handler) {
   @FunctionalInterface
   public interface Handler {
      JsonElement call(JsonObject var1) throws Exception;
   }
}
