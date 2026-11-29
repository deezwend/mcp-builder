package com.mcpbuilder.world;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.Set;
import java.util.stream.Stream;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.TagKey;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.decoration.ItemFrame;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateHolder;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

public final class Describe {
   private Describe() {
   }

   public static JsonObject block(BlockState state, boolean withTags) {
      JsonObject o = new JsonObject();
      o.addProperty("block", state.typeHolder().getRegisteredName());
      o.add("properties", properties(state));
      o.addProperty("state", BlockStateParser.serialize(state));
      if (withTags) {
         o.add("block_tags", tags(state.typeHolder().tags()));
      }

      FluidState fluid = state.getFluidState();
      if (!fluid.isEmpty()) {
         o.add("fluid", fluid(fluid, withTags));
      }

      return o;
   }

   public static JsonObject fluid(FluidState fluid, boolean withTags) {
      JsonObject o = new JsonObject();
      o.addProperty("fluid", fluid.typeHolder().getRegisteredName());
      o.addProperty("amount", fluid.getAmount());
      o.addProperty("source", fluid.isSource());
      o.add("properties", properties(fluid));
      if (withTags) {
         o.add("fluid_tags", tags(fluid.typeHolder().tags()));
      }

      return o;
   }

   public static JsonObject entity(Entity entity) {
      JsonObject o = new JsonObject();
      o.addProperty("type", BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()).toString());
      o.addProperty("uuid", entity.getUUID().toString());
      o.add("pos", vec(entity.position()));
      o.add("block_pos", pos(entity.blockPosition()));
      o.addProperty("yaw", round(entity.getYRot()));
      o.addProperty("pitch", round(entity.getXRot()));
      o.addProperty("facing", entity.getDirection().getSerializedName());
      o.addProperty("name", entity.getName().getString());
      if (entity.getCustomName() != null) {
         o.addProperty("custom_name", entity.getCustomName().getString());
      }

      o.add("entity_type_tags", tags(BuiltInRegistries.ENTITY_TYPE.wrapAsHolder(entity.getType()).tags()));
      if (!entity.entityTags().isEmpty()) {
         JsonArray scoreboardTags = new JsonArray();
         entity.entityTags().stream().sorted().forEach(scoreboardTags::add);
         o.add("scoreboard_tags", scoreboardTags);
      }

      if (entity instanceof ItemFrame frame && !frame.getItem().isEmpty()) {
         o.add("item", item(frame.getItem()));
      }

      return o;
   }

   public static JsonObject item(ItemStack stack) {
      JsonObject o = new JsonObject();
      o.addProperty("id", BuiltInRegistries.ITEM.getKey(stack.getItem()).toString());
      o.addProperty("count", stack.getCount());
      return o;
   }

   public static String stateString(BlockState state, Set<String> include) {
      StringBuilder sb = new StringBuilder(state.typeHolder().getRegisteredName());
      StringBuilder props = new StringBuilder();

      for (Property<?> p : state.getProperties()) {
         if (include == null || include.contains(p.getName())) {
            if (!props.isEmpty()) {
               props.append(',');
            }

            props.append(p.getName()).append('=').append(valueName(state, p));
         }
      }

      if (!props.isEmpty()) {
         sb.append('[').append(props).append(']');
      }

      return sb.toString();
   }

   public static JsonObject properties(StateHolder<?, ?> state) {
      JsonObject o = new JsonObject();

      for (Property<?> p : state.getProperties()) {
         o.addProperty(p.getName(), valueName(state, p));
      }

      return o;
   }

   public static JsonObject possibleValues(StateHolder<?, ?> state) {
      JsonObject o = new JsonObject();

      for (Property<?> p : state.getProperties()) {
         o.add(p.getName(), possible(p));
      }

      return o;
   }

   private static <T extends Comparable<T>> String valueName(StateHolder<?, ?> state, Property<T> p) {
      return p.getName(state.getValue(p));
   }

   private static <T extends Comparable<T>> JsonArray possible(Property<T> p) {
      JsonArray arr = new JsonArray();

      for (T value : p.getPossibleValues()) {
         arr.add(p.getName(value));
      }

      return arr;
   }

   public static <T> JsonArray tags(Stream<TagKey<T>> tags) {
      JsonArray arr = new JsonArray();
      tags.<String>map(t -> "#" + t.location()).sorted().forEach(arr::add);
      return arr;
   }

   public static String id(Holder<?> holder) {
      return holder.getRegisteredName();
   }

   public static JsonArray pos(BlockPos pos) {
      JsonArray arr = new JsonArray();
      arr.add(pos.getX());
      arr.add(pos.getY());
      arr.add(pos.getZ());
      return arr;
   }

   public static JsonArray vec(Vec3 v) {
      JsonArray arr = new JsonArray();
      arr.add(round(v.x));
      arr.add(round(v.y));
      arr.add(round(v.z));
      return arr;
   }

   private static double round(double d) {
      return Math.round(d * 100.0) / 100.0;
   }
}
