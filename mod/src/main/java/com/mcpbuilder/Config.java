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
      .gameRestart()
      .define("bindAddress", "127.0.0.1");
   public static final IntValue PORT = BUILDER.comment("Port of the MCP endpoint: http://<bindAddress>:<port>/mcp").gameRestart().defineInRange("port", 25590, 1, 65535);
   public static final ConfigValue<String> AUTH_TOKEN = BUILDER.comment("Optional bearer token. When set, clients must send 'Authorization: Bearer <token>'.")
      .gameRestart()
      .define("authToken", "");
   public static final IntValue MAX_BLOCKS_PER_CALL = BUILDER.comment("Maximum number of blocks a single build tool call may change.")
      .defineInRange("maxBlocksPerCall", 100000, 1, 10000000);
   public static final IntValue MAX_SCAN_VOLUME = BUILDER.comment("Maximum volume (blocks) scan_region may read in one call.")
      .defineInRange("maxScanVolume", 32768, 1, 1000000);
   public static final IntValue UNDO_HISTORY = BUILDER.comment("How many build operations are kept for undo.").defineInRange("undoHistory", 30, 0, 1000);
   public static final BooleanValue ALLOW_COMMANDS = BUILDER.comment("Expose the run_command tool (sends any command as the player).")
      .gameRestart()
      .define("allowCommands", true);
   public static final IntValue COMMANDS_PER_TICK = BUILDER.comment(
         new String[]{
            "How many build commands are sent to the server per client tick (20 ticks = 1 second).",
            "Paper's packet limiter allows ~70 packets/s in total, so keep this low on Paper servers."
         }
      )
      .defineInRange("commandsPerTick", 2, 1, 50);
   public static final BooleanValue BROADCAST = BUILDER.comment(
         "Tell all players on the server about builds (chat and action bar). When off, only you see it."
      )
      .define("broadcast", true);
   public static final ConfigValue<String> SPEAKER = BUILDER.comment("Name in front of the chat messages, unless the agent gives one.")
      .define("speakerName", "MCP Builder");
   public static final BooleanValue BOSSBAR = BUILDER.comment("Also show the progress as a boss bar to all players.").define("bossbar", false);
   public static final BooleanValue SUMMARY = BUILDER.comment("Post a summary with block count and duration when a build is finished.")
      .define("summary", true);
   public static final IntValue SESSION_IDLE_SECONDS = BUILDER.comment(
         "Tool calls that follow each other within this many seconds count as one build and are announced once."
      )
      .defineInRange("sessionIdleSeconds", 30, 5, 600);
   public static final BooleanValue SOUNDS = BUILDER.comment("Play a sound for everybody when a build is complete.").define("sounds", true);
   public static final BooleanValue PARTICLES = BUILDER.comment("Show particles over a complete build.").define("particles", true);
   public static final BooleanValue PREVIEW = BUILDER.comment("Draw a frame around the area of a dry run and of the running build. Only you see it.")
      .define("preview", true);
   public static final IntValue PREVIEW_SECONDS = BUILDER.comment("How long the frame of a dry run stays.").defineInRange("previewSeconds", 30, 5, 600);
   public static final BooleanValue CINEMATIC = BUILDER.comment(
         "Let builds rise layer by layer at a pace one can watch. The blocks are the same; jobs whose order matters are sent as usual."
      )
      .define("cinematic", false);
   public static final IntValue CINEMATIC_LAYER_TICKS = BUILDER.comment(
         new String[]{
            "Cinematic mode: ticks each layer is shown at least (20 = 1 second).",
            "commandsPerTick stays the upper limit, so a layer with many commands takes longer."
         }
      )
      .defineInRange("cinematicLayerTicks", 8, 1, 100);
   static final ModConfigSpec SPEC = BUILDER.build();

   /** Changes a setting for good. set() alone only changes it until the game is closed. */
   public static <T> void change(ConfigValue<T> setting, T value) {
      setting.set(value);
      SPEC.save();
   }
}
