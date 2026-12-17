package com.mcpbuilder.telemetry;

import net.neoforged.neoforge.common.ModConfigSpec;

public final class TelemetryConfig {
   private TelemetryConfig() {}

   private static final ModConfigSpec.Builder BUILDER = new ModConfigSpec.Builder();
   public static final ModConfigSpec.BooleanValue ALLOW_REMOTE = BUILDER.comment(
         "Let connected players read server telemetry (TPS, chunk counts, tick queues, mob caps, redstone recordings).",
         "Even when true, a player needs operator (gamemaster) level or the mcpbuilder.telemetry permission.",
         "The singleplayer host does not use this: it reads its own integrated server in-process."
      )
      .define("allowRemote", false);
   public static final ModConfigSpec.IntValue MAX_DISTANCE = BUILDER.comment(
         "How far (blocks, X and Z) from the requesting player a remotely recorded position may be."
      )
      .defineInRange("maxRecordDistance", 256, 16, 2048);
   static final ModConfigSpec SPEC = BUILDER.build();
}
