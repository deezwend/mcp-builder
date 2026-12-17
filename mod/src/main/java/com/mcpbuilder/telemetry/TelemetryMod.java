package com.mcpbuilder.telemetry;

import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.config.ModConfig;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.server.permission.events.PermissionGatherEvent;

/**
 * Second entry point of mcpbuilder, loaded on both distributions. On a dedicated NeoForge server this is the only
 * part of the jar that runs (the builder entry point is client-only); on a client it serves the integrated server.
 */
@Mod("mcpbuilder")
public final class TelemetryMod {
   public TelemetryMod(IEventBus modBus, ModContainer container) {
      container.registerConfig(localConfigType(), TelemetryConfig.SPEC, "mcpbuilder-telemetry-server.toml");
      modBus.addListener(TelemetryNet::register);
      NeoForge.EVENT_BUS.addListener((PermissionGatherEvent.Nodes event) -> event.addNodes(TelemetryNet.PERMISSION));
      ServerTelemetry.listen(NeoForge.EVENT_BUS);
   }

   // FML 12.0.0 called unsynced configs COMMON. Avoid linking either renamed enum field.
   static ModConfig.Type localConfigType() {
      try {
         return ModConfig.Type.valueOf("LOCAL");
      } catch (IllegalArgumentException olderLoader) {
         return ModConfig.Type.valueOf("COMMON");
      }
   }
}
