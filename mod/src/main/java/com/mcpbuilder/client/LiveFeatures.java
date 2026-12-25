package com.mcpbuilder.client;

import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;

/** Hooks up everything the player sees and controls while the agent builds. */
public final class LiveFeatures {
   private LiveFeatures() {
   }

   public static void register(IEventBus modBus) {
      modBus.addListener(PlayerControls::registerKeys);
      NeoForge.EVENT_BUS.addListener(PlayerControls::registerCommands);
      NeoForge.EVENT_BUS.addListener(PlayerControls::onTick);
      NeoForge.EVENT_BUS.addListener(LiveShow::onTick);
      NeoForge.EVENT_BUS.addListener(LiveShow::onLogin);
      NeoForge.EVENT_BUS.addListener(LiveShow::onLogout);
      NeoForge.EVENT_BUS.addListener(PreviewFrame::onFrame);
      LiveShow.install();
   }
}
