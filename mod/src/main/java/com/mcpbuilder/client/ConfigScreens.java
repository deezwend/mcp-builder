package com.mcpbuilder.client;

import com.mcpbuilder.Config;
import net.minecraft.client.gui.screens.Screen;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.config.ModConfig;
import net.neoforged.neoforge.client.gui.ConfigurationScreen;
import net.neoforged.neoforge.client.gui.ConfigurationScreen.ConfigurationSectionScreen;
import net.neoforged.neoforge.client.gui.IConfigScreenFactory;
import net.neoforged.neoforge.common.ModConfigSpec.RestartType;

/** The settings screen behind the "Config" button of the Mods list. */
public final class ConfigScreens {
   private ConfigScreens() {
   }

   public static void register(ModContainer container) {
      container.registerExtensionPoint(IConfigScreenFactory.class, (IConfigScreenFactory)ConfigScreens::create);
   }

   private static Screen create(ModContainer container, Screen parent) {
      return new ConfigurationScreen(container, parent, (screen, type, config, title) -> new ConfigurationSectionScreen(screen, type, config, title,
         // A token on the screen would be readable in every screenshot and stream.
         (context, key, element) -> key.equals(Config.AUTH_TOKEN.getPath().getLast()) ? null : element) {
         {
            // The default asks for a restart after any change in a startup file. Ours apply at once, except the few
            // that say so themselves.
            if (type == ModConfig.Type.STARTUP) {
               this.needsRestart = RestartType.NONE;
            }
         }
      });
   }
}
