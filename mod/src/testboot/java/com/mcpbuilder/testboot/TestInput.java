package com.mcpbuilder.testboot;

import com.mojang.blaze3d.platform.InputConstants;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.gui.components.AbstractButton;
import net.minecraft.client.gui.components.events.ContainerEventHandler;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.network.chat.Component;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.ClientCommandHandler;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.gui.IConfigScreenFactory;

/**
 * Development runs only, like {@link TestWorld}: does what a player would do with the keyboard, read line by line from
 * run/test-input.txt, which is deleted once it is done. Lines: "key f8", "type /mcpbuilder status", "shot name", "config",
 * "click text on a button", "menu", "close", "leave". Used by tools/ingame_live_test.py.
 */
@EventBusSubscriber(modid = "mcpbuilder", value = Dist.CLIENT)
public final class TestInput {
   private TestInput() {
   }

   @SubscribeEvent
   static void tick(ClientTickEvent.Post event) throws IOException {
      if (!Boolean.getBoolean("mcpbuilder.testworld")) {
         return;
      }

      Path file = Minecraft.getInstance().gameDirectory.toPath().resolve("test-input.txt");
      if (Files.exists(file)) {
         var lines = Files.readAllLines(file);
         Files.delete(file);
         lines.forEach(TestInput::act);
      }
   }

   private static void act(String line) {
      Minecraft mc = Minecraft.getInstance();
      String rest = line.substring(line.indexOf(' ') + 1);
      switch (line.split(" ")[0]) {
         case "key" -> KeyMapping.click(InputConstants.getKey("key.keyboard." + rest));
         case "type" -> {
            if (!ClientCommandHandler.runCommand(rest.substring(1))) {
               mc.getConnection().sendCommand(rest.substring(1));
            }
         }
         case "shot" -> Screenshot.grab(mc.gameDirectory, rest + ".png", mc.gameRenderer.mainRenderTarget(), 1, message -> {
         });
         case "config" -> {
            var container = ModList.get().getModContainerById("mcpbuilder").orElseThrow();
            mc.gui.setScreen(container.getCustomExtension(IConfigScreenFactory.class).orElseThrow().createScreen(container, mc.gui.screen()));
         }
         case "click" -> click(mc.gui.screen(), rest);
         case "menu" -> mc.pauseGame(false);
         case "close" -> mc.gui.setScreen(null);
         case "leave" -> {
            mc.disconnectFromWorld(Component.literal("test"));
            mc.gui.setScreen(new TitleScreen());
         }
         default -> throw new IllegalArgumentException(line);
      }
   }

   private static void click(ContainerEventHandler in, String text) {
      for (var child : java.util.List.copyOf(in.children())) {
         if (child instanceof AbstractButton button && button.getMessage().getString().contains(text)) {
            button.onPress(new KeyEvent(InputConstants.KEY_RETURN, 0, 0));
         } else if (child instanceof ContainerEventHandler nested) {
            click(nested, text);
         }
      }
   }
}
