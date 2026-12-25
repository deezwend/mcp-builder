package com.mcpbuilder;

import com.mcpbuilder.client.BuildQueue;
import com.mcpbuilder.client.CleanCapture;
import com.mcpbuilder.client.ConfigScreens;
import com.mcpbuilder.client.LiveFeatures;
import com.mcpbuilder.mcp.McpHttpServer;
import com.mcpbuilder.tools.BuilderTools;
import com.mojang.logging.LogUtils;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.config.ModConfig.Type;
import net.neoforged.fml.event.lifecycle.FMLClientSetupEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;

@Mod(value = "mcpbuilder", dist = Dist.CLIENT)
public class McpBuilder {
   public static final String MODID = "mcpbuilder";
   public static final Logger LOGGER = LogUtils.getLogger();
   private static McpHttpServer httpServer;

   public McpBuilder(IEventBus modEventBus, ModContainer modContainer) {
      modContainer.registerConfig(Type.STARTUP, Config.SPEC);
      ConfigScreens.register(modContainer);
      LiveFeatures.register(modEventBus);
      modEventBus.addListener(this::onClientSetup);
      NeoForge.EVENT_BUS.addListener(com.mcpbuilder.tools.Diagnostics::tick);
      NeoForge.EVENT_BUS.addListener(com.mcpbuilder.client.TraversalDriver::tick);
      NeoForge.EVENT_BUS.addListener(BuildQueue::onClientTick);
      NeoForge.EVENT_BUS.addListener(BuildQueue::onSystemChat);
      NeoForge.EVENT_BUS.addListener(CleanCapture::onAfterLevel);
   }

   private void onClientSetup(FMLClientSetupEvent event) {
      try {
         httpServer = new McpHttpServer(BuilderTools.create());
         httpServer.start((String)Config.BIND_ADDRESS.get(), Config.PORT.getAsInt(), (String)Config.AUTH_TOKEN.get());
         LOGGER.info("MCP Builder listening on http://{}:{}/mcp", Config.BIND_ADDRESS.get(), Config.PORT.getAsInt());
      } catch (Exception e) {
         LOGGER.error("MCP Builder could not start its HTTP server (port {} in use?)", Config.PORT.getAsInt(), e);
         httpServer = null;
      }
   }
}
