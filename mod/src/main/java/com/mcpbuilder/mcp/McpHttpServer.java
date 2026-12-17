package com.mcpbuilder.mcp;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mcpbuilder.McpBuilder;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class McpHttpServer {
   private static final String SERVER_NAME = "minecraft-mcp-builder";
   private static final String SERVER_VERSION = "0.12.0";
   private static final String LATEST_PROTOCOL = "2025-06-18";
   private static final Set<String> SUPPORTED_PROTOCOLS = Set.of("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05");
   private static final Gson GSON = new GsonBuilder().disableHtmlEscaping().create();
   private final Map<String, Tool> tools = new LinkedHashMap<>();
   private final String instructions;
   private HttpServer server;
   private ExecutorService executor;
   private String authToken = "";

   public McpHttpServer(McpHttpServer.Toolset toolset) {
      for (Tool tool : toolset.tools()) {
         this.tools.put(tool.name(), tool);
      }

      this.instructions = toolset.instructions();
   }

   public void start(String host, int port, String authToken) throws IOException {
      this.authToken = authToken == null ? "" : authToken.trim();
      this.server = HttpServer.create(new InetSocketAddress(host, port), 0);
      this.executor = Executors.newFixedThreadPool(4, r -> {
         Thread t = new Thread(r, "mcpbuilder-http");
         t.setDaemon(true);
         return t;
      });
      this.server.setExecutor(this.executor);
      this.server.createContext("/mcp", this::handle);
      this.server.start();
   }

   public void stop() {
      if (this.server != null) {
         this.server.stop(0);
      }

      if (this.executor != null) {
         this.executor.shutdownNow();
      }
   }

   private void handle(HttpExchange ex) throws IOException {
      try {
         if (!originAllowed(ex)) {
            send(ex, 403, error(JsonNull.INSTANCE, -32600, "Origin not allowed"));
            return;
         }

         if (this.authToken.isEmpty() || ("Bearer " + this.authToken).equals(ex.getRequestHeaders().getFirst("Authorization"))) {
            switch (ex.getRequestMethod()) {
               case "POST":
                  this.handlePost(ex);
                  return;
               case "DELETE":
                  sendEmpty(ex, 200);
                  return;
               default:
                  sendEmpty(ex, 405);
                  return;
            }
         }

         send(ex, 401, error(JsonNull.INSTANCE, -32600, "Missing or wrong bearer token"));
      } catch (Exception e) {
         McpBuilder.LOGGER.error("MCP request failed", e);
         send(ex, 500, error(JsonNull.INSTANCE, -32603, "Internal error: " + e));
         return;
      } finally {
         ex.close();
      }
   }

   private static boolean originAllowed(HttpExchange ex) {
      String origin = ex.getRequestHeaders().getFirst("Origin");
      if (origin != null && !origin.isEmpty() && !origin.equals("null")) {
         try {
            String host = URI.create(origin).getHost();
            return host != null && (host.equals("localhost") || host.equals("127.0.0.1") || host.equals("[::1]") || host.equals("::1"));
         } catch (IllegalArgumentException e) {
            return false;
         }
      } else {
         return true;
      }
   }

   private void handlePost(HttpExchange ex) throws IOException {
      JsonElement body;
      try (InputStream in = ex.getRequestBody()) {
         body = JsonParser.parseString(new String(in.readAllBytes(), StandardCharsets.UTF_8));
      } catch (Exception e) {
         send(ex, 400, error(JsonNull.INSTANCE, -32700, "Parse error"));
         return;
      }

      if (body.isJsonArray()) {
         JsonArray responses = new JsonArray();

         for (JsonElement msg : body.getAsJsonArray()) {
            JsonObject response = this.dispatch(ex, msg);
            if (response != null) {
               responses.add(response);
            }
         }

         if (responses.isEmpty()) {
            sendEmpty(ex, 202);
         } else {
            send(ex, 200, responses);
         }
      } else {
         JsonObject response = this.dispatch(ex, body);
         if (response == null) {
            sendEmpty(ex, 202);
         } else {
            send(ex, 200, response);
         }
      }
   }

   private JsonObject dispatch(HttpExchange ex, JsonElement msg) {
      if (!msg.isJsonObject()) {
         return error(JsonNull.INSTANCE, -32600, "Invalid request");
      }

      JsonObject obj = msg.getAsJsonObject();
      if (!obj.has("method")) {
         return null;
      }

      JsonElement id = obj.get("id");
      String method = obj.get("method").getAsString();
      JsonObject params = obj.has("params") && obj.get("params").isJsonObject() ? obj.getAsJsonObject("params") : new JsonObject();
      if (id != null && !id.isJsonNull()) {
         try {
            return switch (method) {
               case "initialize" -> result(id, this.initialize(ex, params));
               case "ping" -> result(id, new JsonObject());
               case "tools/list" -> result(id, this.listTools());
               case "tools/call" -> result(id, this.callTool(params));
               case "resources/list" -> result(id, emptyList("resources"));
               case "resources/templates/list" -> result(id, emptyList("resourceTemplates"));
               case "prompts/list" -> result(id, emptyList("prompts"));
               default -> error(id, -32601, "Method not found: " + method);
            };
         } catch (Exception e) {
            McpBuilder.LOGGER.error("MCP method {} failed", method, e);
            return error(id, -32603, "Internal error: " + e.getMessage());
         }
      } else {
         return null;
      }
   }

   private JsonObject initialize(HttpExchange ex, JsonObject params) {
      String requested = params.has("protocolVersion") ? params.get("protocolVersion").getAsString() : "2025-06-18";
      JsonObject result = new JsonObject();
      result.addProperty("protocolVersion", SUPPORTED_PROTOCOLS.contains(requested) ? requested : "2025-06-18");
      JsonObject capabilities = new JsonObject();
      JsonObject toolsCap = new JsonObject();
      toolsCap.addProperty("listChanged", false);
      capabilities.add("tools", toolsCap);
      result.add("capabilities", capabilities);
      JsonObject info = new JsonObject();
      info.addProperty("name", "minecraft-mcp-builder");
      info.addProperty("version", SERVER_VERSION);
      result.add("serverInfo", info);
      result.addProperty("instructions", this.instructions);
      ex.getResponseHeaders().add("Mcp-Session-Id", UUID.randomUUID().toString());
      return result;
   }

   private JsonObject listTools() {
      JsonArray list = new JsonArray();

      for (Tool tool : this.tools.values()) {
         JsonObject t = new JsonObject();
         t.addProperty("name", tool.name());
         t.addProperty("description", tool.description());
         t.add("inputSchema", tool.inputSchema());
         list.add(t);
      }

      JsonObject result = new JsonObject();
      result.add("tools", list);
      return result;
   }

   private JsonObject callTool(JsonObject params) {
      String name = params.has("name") ? params.get("name").getAsString() : "";
      Tool tool = this.tools.get(name);
      if (tool == null) {
         return toolResult("Unknown tool: " + name, true);
      }

      JsonObject args = params.has("arguments") && params.get("arguments").isJsonObject() ? params.getAsJsonObject("arguments") : new JsonObject();

      try {
         JsonElement out = tool.handler().call(args);
         if (out != null && out.isJsonObject()) {
            JsonObject obj = out.getAsJsonObject();
            if (obj.has("_mcp_content") && obj.get("_mcp_content").isJsonArray()) {
               JsonObject result = new JsonObject();
               result.add("content", obj.getAsJsonArray("_mcp_content"));
               result.addProperty("isError", false);
               return result;
            }
         }
         return toolResult(out.isJsonPrimitive() ? out.getAsString() : GSON.toJson(out), false);
      } catch (ToolException e) {
         return toolResult(e.getMessage(), true);
      } catch (Exception e) {
         McpBuilder.LOGGER.error("Tool {} failed", name, e);
         Throwable cause = e.getCause() != null ? e.getCause() : e;
         return toolResult(cause instanceof ToolException ? cause.getMessage() : "Tool failed: " + cause, true);
      }
   }

   private static JsonObject toolResult(String text, boolean isError) {
      JsonObject content = new JsonObject();
      content.addProperty("type", "text");
      content.addProperty("text", text);
      JsonArray contents = new JsonArray();
      contents.add(content);
      JsonObject result = new JsonObject();
      result.add("content", contents);
      result.addProperty("isError", isError);
      return result;
   }

   private static JsonObject emptyList(String key) {
      JsonObject result = new JsonObject();
      result.add(key, new JsonArray());
      return result;
   }

   private static JsonObject result(JsonElement id, JsonObject result) {
      JsonObject obj = new JsonObject();
      obj.addProperty("jsonrpc", "2.0");
      obj.add("id", id);
      obj.add("result", result);
      return obj;
   }

   private static JsonObject error(JsonElement id, int code, String message) {
      JsonObject err = new JsonObject();
      err.addProperty("code", code);
      err.addProperty("message", message);
      JsonObject obj = new JsonObject();
      obj.addProperty("jsonrpc", "2.0");
      obj.add("id", id);
      obj.add("error", err);
      return obj;
   }

   private static void send(HttpExchange ex, int status, JsonElement body) throws IOException {
      byte[] bytes = GSON.toJson(body).getBytes(StandardCharsets.UTF_8);
      ex.getResponseHeaders().set("Content-Type", "application/json");
      ex.sendResponseHeaders(status, bytes.length);

      try (OutputStream out = ex.getResponseBody()) {
         out.write(bytes);
      }
   }

   private static void sendEmpty(HttpExchange ex, int status) throws IOException {
      ex.sendResponseHeaders(status, -1L);
   }

   public record Toolset(List<Tool> tools, String instructions) {
   }
}
