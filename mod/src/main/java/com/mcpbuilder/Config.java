package com.mcpbuilder;

import net.neoforged.neoforge.common.ModConfigSpec;
import net.neoforged.neoforge.common.ModConfigSpec.BooleanValue;
import net.neoforged.neoforge.common.ModConfigSpec.Builder;
import net.neoforged.neoforge.common.ModConfigSpec.ConfigValue;
import net.neoforged.neoforge.common.ModConfigSpec.IntValue;

public class Config {
   private static final Builder BUILDER = new Builder();
   public static final ConfigValue<String> BIND_ADDRESS = BUILDER.comment(
         "Address the MCP HTTP server binds to. Keep 127.0.0.1 unless you know what you are doing."
      )
      .define("bindAddress", "127.0.0.1");
   public static final IntValue PORT = BUILDER.comment("Port of the MCP endpoint: http://<bindAddress>:<port>/mcp").defineInRange("port", 25590, 1, 65535);
   public static final ConfigValue<String> AUTH_TOKEN = BUILDER.comment("Optional bearer token. When set, clients must send 'Authorization: Bearer <token>'.")
      .define("authToken", "");
   public static final IntValue MAX_BLOCKS_PER_CALL = BUILDER.comment("Maximum number of blocks a single build tool call may change.")
      .defineInRange("maxBlocksPerCall", 100000, 1, 10000000);
   public static final IntValue MAX_SCAN_VOLUME = BUILDER.comment("Maximum volume (blocks) scan_region may read in one call.")
      .defineInRange("maxScanVolume", 32768, 1, 1000000);
   public static final IntValue UNDO_HISTORY = BUILDER.comment("How many build operations are kept for undo.").defineInRange("undoHistory", 30, 0, 1000);
   public static final BooleanValue ALLOW_COMMANDS = BUILDER.comment("Expose the run_command tool (sends any command as the player).")
      .define("allowCommands", true);
   public static final IntValue COMMANDS_PER_TICK = BUILDER.comment(
         new String[]{
            "How many build commands are sent to the server per client tick (20 ticks = 1 second).",
            "Paper's packet limiter allows ~70 packets/s in total, so keep this low on Paper servers."
         }
      )
      .defineInRange("commandsPerTick", 2, 1, 50);
   static final ModConfigSpec SPEC = BUILDER.build();
}
