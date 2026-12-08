package com.mcpbuilder.testboot;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.Difficulty;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.LevelSettings;
import net.minecraft.world.level.WorldDataConfiguration;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientTickEvent;

/**
 * Development runs only (gradlew runTestClient): opens a flat creative world with cheats as soon as the title
 * screen shows, so that an automated test needs no mouse or keyboard. This source set is never in the jar.
 */
@EventBusSubscriber(modid = "mcpbuilder", value = Dist.CLIENT)
public final class TestWorld {
   private static final String NAME = "mcptest";
   private static boolean done;

   private TestWorld() {
   }

   @SubscribeEvent
   static void tick(ClientTickEvent.Post event) {
      Minecraft mc = Minecraft.getInstance();
      if (done || !Boolean.getBoolean("mcpbuilder.testworld") || !(mc.gui.screen() instanceof TitleScreen)) {
         return;
      }

      done = true;
      if (mc.getLevelSource().levelExists(NAME)) {
         mc.createWorldOpenFlows().openWorld(NAME, () -> {
         });
         return;
      }

      mc.createWorldOpenFlows().createFreshLevel(
         NAME,
         new LevelSettings(NAME, GameType.CREATIVE, new LevelSettings.DifficultySettings(Difficulty.PEACEFUL, false, false),
            true, WorldDataConfiguration.DEFAULT),
         new WorldOptions(1L, false, false),
         registries -> registries.lookupOrThrow(Registries.WORLD_PRESET).getOrThrow(WorldPresets.FLAT).value()
            .createWorldDimensions(),
         mc.gui.screen()
      );
   }
}
