package com.mcpbuilder.tools;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

final class Schema {
   private final JsonObject root = new JsonObject();
   private final JsonObject props = new JsonObject();
   private final JsonArray required = new JsonArray();

   private Schema() {
      this.root.addProperty("type", "object");
      this.root.add("properties", this.props);
      this.root.add("required", this.required);
   }

   static Schema object() {
      return new Schema();
   }

   Schema prop(String name, JsonObject schema, boolean isRequired) {
      this.props.add(name, schema);
      if (isRequired) {
         this.required.add(name);
      }

      return this;
   }

   JsonObject build() {
      return this.root;
   }

   static JsonObject string(String description) {
      return typed("string", description);
   }

   static JsonObject integer(String description) {
      return typed("integer", description);
   }

   static JsonObject number(String description) {
      return typed("number", description);
   }

   static JsonObject bool(String description) {
      return typed("boolean", description);
   }

   static JsonObject enumOf(String description, String... values) {
      JsonObject o = string(description);
      JsonArray arr = new JsonArray();

      for (String v : values) {
         arr.add(v);
      }

      o.add("enum", arr);
      return o;
   }

   static JsonObject xyz(String description) {
      JsonObject o = typed("array", description);
      JsonObject items = new JsonObject();
      items.addProperty("type", "integer");
      o.add("items", items);
      o.addProperty("minItems", 3);
      o.addProperty("maxItems", 3);
      return o;
   }

   static JsonObject xz(String description) {
      JsonObject o = typed("array", description);
      JsonObject items = new JsonObject();
      items.addProperty("type", "integer");
      o.add("items", items);
      o.addProperty("minItems", 2);
      o.addProperty("maxItems", 2);
      return o;
   }

   static JsonObject stringArray(String description) {
      JsonObject o = typed("array", description);
      JsonObject items = new JsonObject();
      items.addProperty("type", "string");
      o.add("items", items);
      return o;
   }

   static JsonObject array(String description, JsonObject items) {
      JsonObject o = typed("array", description);
      o.add("items", items);
      return o;
   }

   static JsonObject anyObject(String description) {
      return typed("object", description);
   }

   private static JsonObject typed(String type, String description) {
      JsonObject o = new JsonObject();
      o.addProperty("type", type);
      o.addProperty("description", description);
      return o;
   }
}
