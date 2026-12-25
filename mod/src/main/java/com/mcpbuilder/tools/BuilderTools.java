package com.mcpbuilder.tools;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.Config;
import com.mcpbuilder.client.BuildQueue;
import com.mcpbuilder.client.CleanCapture;
import com.mcpbuilder.client.FreeCamera;
import com.mcpbuilder.client.LiveShow;
import com.mcpbuilder.client.PlayerControls;
import com.mcpbuilder.client.PreviewFrame;
import com.mcpbuilder.live.Box;
import com.mcpbuilder.live.BuildSession;
import com.mcpbuilder.live.CinematicBlocks;
import com.mcpbuilder.live.CinematicOrder;
import com.mcpbuilder.live.ShowCommands;
import com.mcpbuilder.mcp.McpHttpServer;
import com.mcpbuilder.mcp.Tool;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.walk.Passage;
import com.mcpbuilder.walk.ProtectedAreas;
import com.mcpbuilder.world.AutoConnector;
import com.mcpbuilder.world.BlockData;
import com.mcpbuilder.world.CommandGuard;
import com.mcpbuilder.world.SummonCommand;
import com.mcpbuilder.world.UndoRules;
import com.mcpbuilder.world.UndoInspector;
import com.mcpbuilder.world.Details;
import com.mcpbuilder.world.GapRules;
import com.mcpbuilder.world.GlazingRules;
import com.mcpbuilder.world.LightSurvey;
import com.mcpbuilder.world.RawCommands;
import com.mcpbuilder.world.SupportCheck;
import com.mcpbuilder.world.WalkWorld;
import com.mcpbuilder.world.Windows;
import com.mcpbuilder.world.WorldView;
import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.Describe;
import com.mcpbuilder.world.Orientation;
import com.mcpbuilder.world.UndoHistory;
import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.Map.Entry;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.Supplier;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.commands.arguments.blocks.BlockStateParser.BlockResult;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.BlockPos.MutableBlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.TagKey;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.ProjectileUtil;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.BlockBehaviour.BlockStateBase;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.HitResult.Type;

public final class BuilderTools {
   private static final int BUILD_WAIT_SECONDS = 100;
   /** A pause shorter than this is not worth reporting. */
   private static final long PAUSE_NOTICED_MILLIS = 2000;
   /** How long build_status waits behind a pause for the player to go on. */
   private static final long PAUSE_WAIT_MILLIS = 10_000;
   private static final String PAUSED_HINT = "The PLAYER paused the build in the game. It is not stuck and nothing failed. Do not cancel it, "
      + "send it again or start other builds: tell the user it is paused and that F8 or /mcpbuilder resume continues it.";
   private static final String INSTRUCTIONS = """
      You are connected to the player's Minecraft (NeoForge 26.3) client and can build in the world they are in,
      including multiplayer servers (Paper/Spigot/vanilla) where the player may use /setblock and /fill.

      Recommended workflow:
      1. get_player_info: where the player is, which way they face, a suggested build origin and rotation.
      2. get_terrain / scan_region / get_look_target: understand the ground, water and what is already there.
      3. describe_block_type / search_blocks / list_block_tags: find valid block ids, their state
         properties and what facing/half/axis mean for that block ("orientation"), and their tags.
      4. Build with place_blueprint (best for detailed structures), build_stairs, build_roof, build_fence,
         build_window, build_detail, fill, draw_shape and place_blocks.
         Builds are sent as commands at a limited rate; a big build can take a while. If a build tool
         returns state "running", call build_status (with wait_seconds) until it is "done".
      5. scan_region or take_screenshot to verify the result; undo if something went wrong.

      Block states use command syntax: minecraft:oak_stairs[facing=north,half=bottom].
      Only write the properties you care about: auto_connect computes fence/wall/pane connections,
      stair corner shapes, and fence gate in_wall flags against both planned and existing neighbours
      before emitting commands. Properties you write are kept exactly.
      Double doors: two doors side by side with the same facing get their hinges paired automatically (door_fixes).
      Write only the lower half of a door; ' ' or air above it both get the upper half. incomplete_parts lists any
      door, tall plant or bed that will exist only half.
      Stairs and seats: facing is the side you walk up, and on a chair the BACK REST side. A seat that should
      look toward X (table, track, stage) uses facing = the opposite of the direction to X. Every build lists
      "seats" with where each sitter looks: compare it with what you meant and flip the wrong ones. Stairs that can
      only be backwards are turned and listed in stair_fixes (stair_fix="off" keeps them); doubtful ones appear
      as "stair" in support_issues.
      Arched windows and wall trim: neither glass panes nor full glass blocks seal an adjacent stair/slab
      cutout in the same 1-block wall layer, and mixing glass_pane with full glass leaves a jagged step.
      Use build_window, place a full glass layer 1 block behind the opening (covering the entire arch), or
      move decorative arch/rosette stairs 1 block outward as exterior trim. When the interior side is clear,
      glazing_fix="auto" seals arched openings automatically (glazing_fixes).
      Thin blocks (fences, walls, panes, iron bars) never connect diagonally. For anything round use
      build_fence with center + radius (and start_angle / end_angle for an arc): never compute a circle by hand.
      Where a run still touches only at a corner, the missing block is added (corner_fixes).
      Never put thin blocks over or beside a door: the door stands at the edge of its cell and they stand in
      the middle, so a gap shows. Use a full wall block or full glass; the build swaps them itself
      (doorway_fixes), but keeps cages and railings. For bars or panes above a door, put a full block directly
      above the door and them above that. Raw setblock/fill of doors and thin blocks is refused.
      Any 'breaks', 'see-through', 'glazing', 'doorway' or 'disconnected' item in support_issues means the build
      is NOT finished — fix it before moving on.
      The tools handle automatically: the upper half of doors/tall plants and the head of beds
      (place only the lower half / foot) and waterlogging when placing into water source blocks.
      Only chunks the player has loaded (render distance) can be read or built in.

      Half blocks: build tools close the slits slabs leave (something standing on a bottom slab, a pillar,
      chain or hanging lantern under a top slab) by making that slab double, and list each change in
      gap_fixes. Slabs that were in the world before this session are only reported (gap_fix="all" changes
      them too). If a slit is intended, pass gap_fix="off".

      Passages: before building anything with rooms or stairs, list the places that must be reachable.
      Every build tool takes dry_run=true (nothing is changed; it returns the final block states, protected
      area violations and, with walk={start, targets}, whether a virtual player gets there). After building,
      run check_walkability again. A build with an unreachable target is not finished: fix the design; do
      not delete a blocking block without knowing what it is for. Every stair step needs 3 cells above it
      (the lowest 0.8 of the third: even a top slab there blocks). build_stairs keeps its headroom protected; use protect_area for
      doorways and corridors.

      Compass frame: a blueprint layer is a top-down map. Row 0 is the NORTH edge and rows go south (+z);
      character 0 is the WEST edge and characters go east (+x). facing=north points up the map, south down,
      east right, west left. Design on this map; build tools accept an origin and a rotation, and the
      build_rotation from get_player_info turns the design (positions and block states) toward the player,
      who stands north of the build looking south when rotation is none.

      Facing cheat sheet:
      - stairs: facing = the direction you walk UP. A staircase climbing south is a diagonal of
        stairs[facing=south]. Roof: north slope facing=south, south slope facing=north. half=top = upside-down.
      - doors / fence gates: facing = the direction you walk when going in.
      - wall torches, ladders, wall signs: facing points AWAY from the supporting wall.
      - chests, furnaces, barrels: facing = where the front looks. Beds: facing = foot -> head.

      Interior basics: rooms at least 5x5 inside with 3 blocks of ceiling height, a 1-2 block walkway from every
      door, furniture against the walls.

      Lighting: monsters spawn only where BLOCK LIGHT IS 0. Do not chase a higher level and do not place lamps
      on a grid. Give the base light with hidden sources (a froglight or glowstone set flush into a ceiling or
      floor, or under carpet): one light-15 source covers about 10 blocks around it. Visible lanterns and
      torches are decoration: place them where a designer would (entrance, over some tables, one chandelier),
      roughly one per 60 floor blocks at most. check_light reads the real light and counts visible lamps.

      Tags: '#minecraft:logs', '#minecraft:replaceable', '#minecraft:wooden_stairs' etc. can be used
      in search_blocks and in replace_filter (e.g. replace_filter ["#minecraft:replaceable"] to only
      build into air, grass, flowers, snow and water and never destroy existing structures).
      """;
   private final UndoHistory undo = new UndoHistory(Config.UNDO_HISTORY::getAsInt,
      Minecraft.getInstance().gameDirectory.toPath().resolve("config").resolve("mcpbuilder-undo"));
   private ProtectedAreas protectedAreas;
   /** For the player's own undo, which does not come through the HTTP server. */
   private static BuilderTools instance;

   private BuilderTools() {
      instance = this;
      BuildQueue.listen((job, cancelled, check, wrong) -> {
         // A job that was stopped before its first command changed nothing. Left in the history, "undo the last build"
         // would pick it and seem to do nothing.
         if (cancelled && job.sent() == 0 && job.plan().has("undo_id")) {
            UndoHistory.Entry entry = this.undo.find(job.plan().get("undo_id").getAsInt());
            if (entry != null) {
               this.undo.remove(entry);
               this.areas().removeByUndo(entry.world(), entry.id());
            }

            job.plan().remove("undo_id");
         }
      });
   }

   /** What the player's undo would revert, or null when there is nothing. */
   public static UndoHistory.Entry newestUndo() {
      List<UndoHistory.Entry> newest = instance == null ? List.of() : instance.undo.peek(1);
      return newest.isEmpty() ? null : newest.get(0);
   }

   /** The undo entry of a job, or null when it has none. */
   public static UndoHistory.Entry undoOf(BuildQueue.Job job) {
      return instance == null || !job.plan().has("undo_id") ? null : instance.undo.find(job.plan().get("undo_id").getAsInt());
   }

   /**
    * Starts undoing exactly this entry and returns at once; the jobs know how it ends. Not on the client thread.
    * Never "the newest one": something else may have become that since the player agreed.
    */
   public static List<BuildQueue.Job> undoByPlayer(int id) throws Exception {
      return instance.startUndo(1, id, "refuse", false);
   }

   public static McpHttpServer.Toolset create() {
      return new BuilderTools().toolset();
   }

   private McpHttpServer.Toolset toolset() {
      List<Tool> tools = new ArrayList<>();
      JsonObject originArg = Schema.xyz("World position that local [0,0,0] maps to. Omit to use absolute world coordinates.");
      JsonObject rotationArg = Schema.enumOf(
         "Rotation of the local frame around origin (also rotates block states). Use the value from get_player_info to build facing the player.",
         "none",
         "clockwise_90",
         "clockwise_180",
         "counterclockwise_90"
      );
      JsonObject filterArg = Schema.stringArray(
         "Only replace existing blocks matching any of these block ids or #tags, e.g. [\"#minecraft:replaceable\"]. Omit to replace anything."
      );
      JsonObject connectArg = Schema.bool(
         "Let the server compute fence/wall/pane/stair shapes from neighbours (default true). false sends every property exactly."
      );
      JsonObject waterlogArg = Schema.bool("Waterlog waterloggable blocks placed into water source blocks (default true).");
      JsonObject dryRunArg = Schema.bool("Plan only: change nothing, return final block states and checks (default false).");
      JsonObject walkArg = Schema.anyObject(
         "With dry_run: {start:[x,y,z], targets:[[x,y,z] | {name,pos}], allow_jump?, both_ways?} checked on the planned result."
      );
      JsonObject ignoreProtectedArg = Schema.bool("Build even into protected passage cells (default false).");
      JsonObject containerLossArg = Schema.bool(
         "Build even where this destroys the items in a chest, barrel or other container (default false). Undo gives back what could be read."
      );
      JsonObject expectStopsArg = Schema.integer("For the next part of a build: 'player_stops' of the part before. Refused when the "
         + "player has pressed cancel or undo since.");
      JsonObject expectWorldArg = Schema.string("Refuse to build unless the player is still in this world, as an earlier result's 'world' named it.");
      JsonObject gapArg = Schema.enumOf(
         "Close half block slits by making slabs double: planned (default; this build and earlier builds of this session), all (also slabs already in the world), off (the slits are intended).",
         "planned", "all", "off"
      );
      JsonObject stairArg = Schema.enumOf(
         "Stairs that can only be backwards (a flight or a deep step facing downhill, a chair with its back to a post table): auto (default; turned and listed in stair_fixes) or off. auto_connect=false also turns this off.",
         "auto", "off"
      );
      JsonObject glazingArg = Schema.enumOf(
         "Seal arched-window holes by placing a backing glass layer when the interior side is unambiguous and free: auto (default; listed in glazing_fixes) or off. auto_connect=false also turns this off.",
         "auto", "off"
      );
      JsonObject strictArg = Schema.bool("Send connected shapes with the strict command mode when the server has it (default true).");
      JsonObject listArg = Schema.integer("With dry_run: how many planned blocks to list (default 300, max 20000).");
      tools.add(
         new Tool(
            "get_player_info",
            "Position, dimension, view direction and facing of the player (or another visible player), plus a suggested origin in front of them and the rotation to build facing them. Also tells whether /setblock and /fill are allowed.",
            Schema.object().prop("player", Schema.string("Another visible player's name. Defaults to you."), false).build(),
            args -> onClient(() -> this.playerInfo(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "get_look_target",
            "What the player is looking at, like the F3 debug screen: looking_at_block (pos, face, block state, block tags), looking_at_fluid (fluid state, fluid tags) and looking_at_entity.",
            Schema.object().prop("range", Schema.number("Max distance in blocks (default 32, max 256)."), false).build(),
            args -> onClient(() -> this.lookTarget(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "inspect_block",
            "Full information about one position: block state, block tags, fluid state, fluid tags, entities inside that block and light levels.",
            Schema.object().prop("pos", Schema.xyz("World position."), true).build(),
            args -> onClient(() -> this.inspectBlock(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "scan_region",
            "Read all blocks in a box (inclusive corners). Returns a palette (block state, block tags, fluid state/tags per entry) and layers[y][z] = space separated palette indices along +x ('?' = chunk not loaded). Also lists entities in the box.",
            Schema.object()
               .prop("from", Schema.xyz("First corner (world coords)."), true)
               .prop("to", Schema.xyz("Opposite corner (world coords)."), true)
               .prop("include_tags", Schema.bool("Include block/fluid tags in the palette (default true)."), false)
               .prop("surface_biomes", Schema.bool("Sample biome at the highest non-air cell in each scanned column."), false)
               .prop("display_data", Schema.bool("Include client display NBT"), false)
               .prop("include_entities", Schema.bool("List entities in the box (default true)."), false)
               .build(),
            args -> onClient(() -> this.scanRegion(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "get_terrain",
            "Heightmap of an x/z area: surface[z] rows of the y of the top solid or liquid block (ignoring leaves, grass, flowers) and top[z] rows of palette indices of that block ('?' = not loaded). Use it to plan foundations.",
            Schema.object().prop("from", Schema.xz("First corner [x, z]."), true).prop("to", Schema.xz("Opposite corner [x, z]."), true).build(),
            args -> onClient(() -> this.terrain(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "describe_block_type",
            "Everything about a block id: default state, every state property with all valid values, block tags, whether it is waterloggable, two-part or has a block entity.",
            Schema.object().prop("block", Schema.string("Block id, e.g. minecraft:spruce_door."), true).build(),
            args -> onClient(() -> this.describeBlockType(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "search_blocks",
            "Find block ids by name substring and/or block tag.",
            Schema.object()
               .prop("query", Schema.string("Substring of the id, e.g. 'deepslate' or 'stairs'."), false)
               .prop("tag", Schema.string("Block tag, e.g. #minecraft:logs."), false)
               .prop("limit", Schema.integer("Max results (default 100)."), false)
               .build(),
            args -> onClient(() -> this.searchBlocks(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "list_block_tags",
            "List block tags (optionally filtered by substring) with how many blocks each contains.",
            Schema.object().prop("query", Schema.string("Substring filter, e.g. 'stairs' or 'mineable'."), false).build(),
            args -> onClient(() -> this.listBlockTags(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "place_blocks",
            "Place individual block states. blocks is a list of {\"pos\":[x,y,z],\"state\":\"minecraft:lantern[hanging=true]\"} or compact [x,y,z,\"state\"] entries, in local coordinates when origin is given.",
            Schema.object()
               .prop("blocks", Schema.array("Blocks to place.", new JsonObject()), true)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, this::placeBlocks)
         )
      );
      tools.add(
         new Tool(
            "fill",
            "Fill a box (inclusive corners) with one block state. mode: replace (whole box), hollow (shell, interior becomes air), outline (shell only, interior untouched), keep (only into replaceable blocks like air/grass/water).",
            Schema.object()
               .prop("from", Schema.xyz("First corner."), true)
               .prop("to", Schema.xyz("Opposite corner."), true)
               .prop("state", Schema.string("Block state, e.g. minecraft:stone_bricks."), true)
               .prop("mode", Schema.enumOf("Fill mode (default replace).", "replace", "hollow", "outline", "keep"), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, this::fill)
         )
      );
      tools.add(
         new Tool(
            "draw_shape",
            "Draw a sphere, dome (upper half sphere), cylinder or line in world coordinates. hollow=true leaves only a 1 block thick shell (cylinder: walls only).",
            Schema.object()
               .prop("shape", Schema.enumOf("Shape type.", "sphere", "dome", "cylinder", "line"), true)
               .prop("state", Schema.string("Block state."), true)
               .prop("center", Schema.xyz("Center (sphere/dome) or base center (cylinder)."), false)
               .prop("radius", Schema.number("Radius for sphere/dome/cylinder."), false)
               .prop("height", Schema.integer("Cylinder height along its axis."), false)
               .prop("axis", Schema.enumOf("Cylinder axis (default y).", "x", "y", "z"), false)
               .prop("from", Schema.xyz("Line start."), false)
               .prop("to", Schema.xyz("Line end."), false)
               .prop("hollow", Schema.bool("Only the shell (default false)."), false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, this::drawShape)
         )
      );
      tools.add(
         new Tool(
            "place_blueprint",
            "Build a structure from character layers. Each layer is a top-down compass map: layers[0] is the lowest y, row 0 is the north edge (rows go south, +z), character 0 is the west edge (characters go east, +x); facing=north points up the map. palette maps single characters to block states. A space ' ' always means 'leave unchanged'. Map e.g. '.' to minecraft:air to clear. Put doors only in their bottom layer.",
            Schema.object()
               .prop("origin", Schema.xyz("World position of local [0,0,0] (first character of the first row of the lowest layer)."), true)
               .prop(
                  "palette",
                  Schema.anyObject("Character -> block state, e.g. {\"#\":\"minecraft:stone_bricks\",\"D\":\"minecraft:oak_door[facing=north]\"}."),
                  true
               )
               .prop("layers", Schema.array("Layers bottom to top; each is an array of row strings.", Schema.stringArray("Rows of one layer.")), true)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, this::placeBlueprint)
         )
      );
      tools.add(
         new Tool(
            "build_stairs",
            "Build a complete staircase (steps, optional inverted-stair or solid underside support, railings, landing, and headroom clearance) from high-level intent.",
            Schema.object()
               .prop("start", Schema.xyz("Bottom step position (local if origin is given)."), true)
               .prop("direction", Schema.enumOf("Direction you walk UP the staircase.", "north", "south", "east", "west"), true)
               .prop("steps", Schema.integer("Number of steps (1..64)."), true)
               .prop("width", Schema.integer("Width 1..32 (default 1). It grows to the right of the climbing direction (north->east, east->south, south->west, west->north)."), false)
               .prop("block", Schema.string("Stair block id, e.g. minecraft:oak_stairs."), true)
               .prop("support", Schema.enumOf("Underside support (default inverted_stairs).", "none", "solid", "inverted_stairs"), false)
               .prop("support_block", Schema.string("Block used for solid support, curbs, and landing (auto-inferred if omitted)."), false)
               .prop("railing_block", Schema.string("Optional fence/wall/pane railing block along the sides."), false)
               .prop("railing_sides", Schema.enumOf("Which sides get railings (default both).", "both", "left", "right"), false)
               .prop("landing", Schema.integer("Flat landing length at the top in blocks (0..8, default 0)."), false)
               .prop("clear_headroom", Schema.integer("Air blocks to clear above each step (0..6, default 3)."), false)
               .prop("protect", Schema.bool("Keep the headroom free in later builds (default true)."), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, (a, lvl, extra) -> StructurePrimitives.buildStairs(a, lvl, this.frame(a), new BuilderTools.StateCache(lvl), extra))
         )
      );
      tools.add(
         new Tool(
            "build_roof",
            "Build a gable, hip, pyramid, or shed roof over a [from..to] wall footprint with overhang, pitch, ridge, optional gable infill, and eave trim.",
            Schema.object()
               .prop("from", Schema.xyz("First corner of wall top footprint (y is roof base height)."), true)
               .prop("to", Schema.xyz("Opposite corner of wall top footprint."), true)
               .prop("style", Schema.enumOf("Roof geometry style.", "gable", "hip", "pyramid", "shed"), true)
               .prop("stair_block", Schema.string("Stair block id, e.g. minecraft:dark_oak_stairs."), true)
               .prop("overhang", Schema.integer("Overhang past walls in blocks (0..3, default 1)."), false)
               .prop("ridge_axis", Schema.enumOf("Gable ridge axis (default auto = longer dimension).", "auto", "x", "z"), false)
               .prop("slope_direction", Schema.enumOf("Climb direction for shed roofs (default south).", "north", "south", "east", "west"), false)
               .prop("pitch", Schema.enumOf("Roof slope pitch (default normal = 1:1 stairs).", "normal", "shallow", "steep"), false)
               .prop("ridge_block", Schema.string("Block/slab for ridge peak (auto-inferred slab if omitted)."), false)
               .prop("gable_block", Schema.string("Optional block to fill triangular gable/shed side walls."), false)
               .prop("eave_trim", Schema.bool("Add upside-down stair soffit trim under gable overhangs (default true)."), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, (a, lvl, extra) -> StructurePrimitives.buildRoof(a, lvl, this.frame(a), new BuilderTools.StateCache(lvl), extra))
         )
      );
      tools.add(
         new Tool(
            "build_fence",
            "Build a connected fence, wall, pane or iron-bar line, perimeter, circle or arc with posts, caps, terrain-following, and automatically oriented fence gates. For round shapes always use center + radius: never compute a circle by hand.",
            Schema.object()
               .prop("from", Schema.xyz("Start corner (line if aligned on x or z, else rectangle perimeter)."), false)
               .prop("to", Schema.xyz("Opposite corner."), false)
               .prop("points", Schema.array("Polyline vertices [[x,y,z], ...] (alternative to from/to).", Schema.xyz("Vertex [x,y,z].")), false)
               .prop("closed", Schema.bool("Close polyline back to start (default false)."), false)
               .prop("center", Schema.xyz("Centre of a circle (with radius), instead of from/to/points."), false)
               .prop("radius", Schema.integer("Circle radius in blocks, 2..128."), false)
               .prop("start_angle", Schema.number("Arc start as a compass bearing: 0 north, 90 east. Needs end_angle."), false)
               .prop("end_angle", Schema.number("Arc end, clockwise from start_angle."), false)
               .prop("block", Schema.string("Fence, wall, or bars block id, e.g. minecraft:oak_fence."), true)
               .prop("height", Schema.integer("Fence/wall height in blocks (1..16, default 1)."), false)
               .prop("post_block", Schema.string("Optional corner/interval post block, e.g. minecraft:stripped_oak_log."), false)
               .prop("post_height", Schema.integer("Post height (1..16, defaults to height)."), false)
               .prop("post_interval", Schema.integer("Place a post every N blocks along segments (0 = corners/ends only)."), false)
               .prop("post_cap", Schema.string("Optional block/lantern/slab on top of posts."), false)
               .prop("gates", Schema.array("Optional gate placements: [x,z], [x,y,z], or {pos, block?, width?, open?}; on a circle also {angle, ...}.", new JsonObject()), false)
               .prop("gate_block", Schema.string("Default fence gate id (auto-inferred if omitted)."), false)
               .prop("follow_terrain", Schema.bool("Snap each column y to ground surface + 1 (default false)."), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, (a, lvl, extra) -> StructurePrimitives.buildFence(a, lvl, this.frame(a), new BuilderTools.StateCache(lvl), extra))
         )
      );
      tools.add(
         new Tool(
            "take_screenshot",
            "Capture a PNG of the player's view, or of a free camera={pos:[x,y,z], look_at:[x,y,z] (or yaw, pitch)}: the player does not move and nothing is sent to the server. The picture shows only the world: no chat, menus, HUD or hand, unless include_gui=true. Chunks must be loaded around the player.",
            Schema.object()
               .prop("camera", Schema.anyObject("{pos, look_at | yaw+pitch, wait_ticks (default 30, 5..200)}"), false)
               .prop("max_width", Schema.integer("Resize image width down to at most this many pixels (128..3840, default 1024)."), false)
               .prop("include_gui", Schema.bool("Also capture the interface. It can show chat messages of other players; only set it when the user asks (default false)."), false)
               .prop("hide_gui", Schema.bool("Only with include_gui: temporarily hide the HUD (default false)."), false)
               .prop("save", Schema.bool("Also save the PNG into Minecraft's screenshots directory (default false)."), false)
               .prop("save_path", Schema.string("Optional custom output path (implies save=true)."), false)
               .prop("include_image", Schema.bool("Include base64 PNG image content in the MCP response (default true)."), false)
               .build(),
            args -> this.takeScreenshot(new Args(args))
         )
      );
      tools.add(
         new Tool(
            "build_status",
            "Progress of the running build (commands sent, succeeded, failed, server error messages) and the result of the last finished one. wait_seconds waits for the current build to finish.",
            Schema.object()
               .prop("wait_seconds", Schema.integer("Wait up to this long for the running build to finish (max 100)."), false)
               .prop("job_id", Schema.integer("Wait for this job and report it as 'job', whatever else ran after it."), false)
               .prop("cancel", Schema.bool("Cancel the running and queued builds."), false)
               .build(),
            args -> this.buildStatus(new Args(args))
         )
      );
      tools.add(
         new Tool(
            "undo",
            "Undo the most recent build operations and summons. Block states come back, and so do sign text, banner patterns and heads that were overwritten. Nothing is undone when blocks were changed by somebody since the build, unless 'changed' says what to do with them. The history is kept on disk. With list=true only shows the history.",
            Schema.object()
               .prop("steps", Schema.integer("How many operations to undo (default 1)."), false)
               .prop("id", Schema.integer("Undo this one entry instead. Refused while a newer entry touches the same blocks."), false)
               .prop("list", Schema.bool("Only list the undo history."), false)
               .prop("changed", Schema.enumOf("Blocks that are no longer what the build placed: refuse (default), keep them and undo the rest, or overwrite them.", "refuse", "keep", "overwrite"), false)
               .prop("allow_container_loss", containerLossArg, false)
               .build(),
            args -> this.undo(new Args(args))
         )
      );
      tools.add(
         new Tool(
            "build_detail",
            "Trapdoor decorations by purpose (facing/half/open are computed): window_shutters (from/to = the window opening, facing = outward), window_sill, cornice and apron (from/to = a run flat in the wall, facing = outward), planter_edge (from/to = the soil bed), tabletop (from/to = the table cells). Only replaces air, plants and water unless overwrite=true.",
            Schema.object()
               .prop("kind", Schema.enumOf("What to make.", Details.KINDS.toArray(String[]::new)), true)
               .prop("from", Schema.xyz("One corner of the window, bed, table or wall run."), true)
               .prop("to", Schema.xyz("Opposite corner."), true)
               .prop("facing", Schema.enumOf("Direction the outside of the wall faces.", "north", "south", "east", "west"), false)
               .prop("block", Schema.string("Trapdoor block id, e.g. minecraft:spruce_trapdoor."), true)
               .prop("overwrite", Schema.bool("Also replace solid blocks (default false)."), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, this::detail)
         )
      );
      tools.add(
         new Tool(
            "build_window",
            "Build a window (flat, arched, pointed_arch, round, or transom) without see-through gaps. In recessed mode (default) the arch trim sits in the wall and a full sealed glass layer sits 1 block inward; in protruding mode full glazing stays in the wall plane and the arch trim sits 1 block outward.",
            Schema.object()
               .prop("from", Schema.xyz("One corner of the window opening in the wall."), true)
               .prop("to", Schema.xyz("Opposite corner of the window opening."), true)
               .prop("facing", Schema.enumOf("Direction the outside of the wall faces.", "north", "south", "east", "west"), true)
               .prop("style", Schema.enumOf("Window style (default arched).", Windows.STYLES.toArray(String[]::new)), false)
               .prop("depth_mode", Schema.enumOf("Where the arch trim and glazing sit (default recessed).", Windows.DEPTH_MODES.toArray(String[]::new)), false)
               .prop("glass", Schema.string("Glass pane or full glass block id (default minecraft:glass_pane)."), false)
               .prop("frame_block", Schema.string("Stair (or matching full block) for the arch trim (default minecraft:stone_brick_stairs)."), false)
               .prop("sill_block", Schema.string("Optional sill block (stair, slab, or trapdoor) placed 1 block below and outward."), false)
               .prop("shutters_block", Schema.string("Optional trapdoor id for shutters flanking the opening."), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .prop("replace_filter", filterArg, false)
               .prop("auto_connect", connectArg, false)
               .prop("auto_waterlog", waterlogArg, false)
               .prop("dry_run", dryRunArg, false)
               .prop("walk", walkArg, false)
               .prop("ignore_protected", ignoreProtectedArg, false)
               .prop("allow_container_loss", containerLossArg, false)
               .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false)
               .prop("strict", strictArg, false)
               .prop("gap_fix", gapArg, false)
               .prop("stair_fix", stairArg, false)
               .prop("glazing_fix", glazingArg, false)
               .prop("max_listed", listArg, false)
               .build(),
            args -> this.build(args, this::window)
         )
      );
      tools.add(
         new Tool(
            "check_support",
            "Check a box with the game's own rules and shapes: blocks that cannot stay (breaks), fences/walls/gates/torches hovering over lower blocks (gap) and loose floating groups.",
            Schema.object()
               .prop("from", Schema.xyz("First corner."), true)
               .prop("to", Schema.xyz("Opposite corner."), true)
               .build(),
            args -> onClient(() -> this.checkSupport(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "check_light",
            "The real light in a box: floor cells where monsters could spawn (block light 0), split into roofed and open sky, plus how many lanterns and torches are in sight.",
            Schema.object()
               .prop("from", Schema.xyz("First corner."), true)
               .prop("to", Schema.xyz("Opposite corner."), true)
               .build(),
            args -> onClient(() -> this.checkLight(new Args(args)))
         )
      );
      tools.add(
         new Tool(
            "check_walkability",
            "A virtual player (0.6 x 1.8, real collision shapes, hand-operated doors and gates treated as open) tries to walk from start to every target and back. Unreachable targets come with the blocking blocks and reasons. open_drops lists unguarded edges of 2+ blocks reachable from the start.",
            Schema.object()
               .prop("start", Schema.xyz("Feet position to start from, e.g. just outside the entrance."), true)
               .prop("targets", Schema.array("Feet positions that must be reachable: [x,y,z] or {name, pos}.", new JsonObject()), true)
               .prop("allow_jump", Schema.bool("Allow 1 block jumps (default false: normal passages must be walkable)."), false)
               .prop("both_ways", Schema.bool("Also walk back from each target (default true)."), false)
               .prop("max_fall", Schema.number("Largest drop in blocks a route may use (default 1; raise only for intended jumps down)."), false)
               .prop("margin", Schema.integer("Blocks searched around start and targets (default 6)."), false)
               .prop("from", Schema.xyz("Optional explicit search box corner."), false)
               .prop("to", Schema.xyz("Opposite corner."), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .build(),
            args -> this.checkWalkability(args)
         )
      );
      tools.add(
         new Tool(
            "protect_area",
            "Keep passage space free: later builds that would put a solid block there are refused. action=add (name, from, to), remove (name), list, clear. Saved per world and dimension.",
            Schema.object()
               .prop("action", Schema.enumOf("What to do (default list).", "add", "remove", "list", "clear"), false)
               .prop("name", Schema.string("Zone name, e.g. 'front door' or 'hall corridor'."), false)
               .prop("from", Schema.xyz("First corner."), false)
               .prop("to", Schema.xyz("Opposite corner."), false)
               .prop("origin", originArg, false)
               .prop("rotation", rotationArg, false)
               .build(),
            args -> onClient(() -> this.protectArea(new Args(args)))
         )
      );
      if (Config.ALLOW_COMMANDS.getAsBoolean()) {
         tools.add(
            new Tool(
               "run_command",
               "Send a command as the player (e.g. /summon armor_stand, /time set day) and return the chat feedback received within ~1.5 s. Summoned entities are recorded for undo. Prefer the build tools for blocks.",
               Schema.object().prop("command", Schema.string("Command, with or without the leading slash."), true)
                  .prop("allow_container_loss", containerLossArg, false).build(),
               args -> this.runCommand(new Args(args))
            )
         );
      }

      tools.add(new Tool("broadcast_status",
         "Tell the players about the build: a chat message, progress (0-100) with a stage name on the action bar, optionally a boss bar or "
            + "a sound. Progress stays on screen until the build session ends; 100 ends it and posts the summary.",
         Schema.object()
            .prop("message", Schema.string("Chat line for all players, in their language. Long texts are split, at most 4 lines."), false)
            .prop("progress", Schema.integer("0-100: how far the whole build is."), false)
            .prop("stage", Schema.string("What is being done now, e.g. 'roof'."), false)
            .prop("tone", Schema.enumOf("Colour and sound (default info).", "info", "success", "warning", "error"), false)
            .prop("speaker", Schema.string("Name in front of the message; the player's setting when omitted."), false)
            .prop("clear", Schema.bool("Take progress and boss bar off the screen."), false)
            .prop("bossbar", Schema.bool("Show or hide a boss bar for this build, whatever the player's default is."), false)
            .prop("sound", Schema.bool("Play a sound that fits the tone (default false)."), false)
            .build(),
         json -> broadcastStatus(new Args(json))));
      Diagnostics.register(tools);
      CameraTools.register(tools);
      TelemetryTools.register(tools);
      TraversalTools.register(tools, this.undo);
      DisplayTool.register(tools, this.undo);
      MoveTool.register(tools, this.undo, (level, states) -> this.violations(level, WorldView.of(level), states));
      tools.add(new Tool("read_block_data",
         "Sign text, banner patterns, heads, decorated pots and container items in a box, as SNBT per position. Container items need permission for server NBT queries.",
         Schema.object().prop("from", Schema.xyz("First corner (world coords)."), true)
            .prop("to", Schema.xyz("Opposite corner (world coords)."), true).build(),
         json -> this.readBlockData(new Args(json))));
      tools.add(new Tool("write_block_data",
         "Give placed blocks their sign text, patterns or items: entries of {pos, snbt}, sent as /data commands behind any running build.",
         Schema.object().prop("entries", Schema.array("{pos:[x,y,z], snbt:\"{...}\"}", new JsonObject()), true)
            .prop("origin", originArg, false).prop("rotation", rotationArg, false)
            .prop("expect_world", expectWorldArg, false)
               .prop("expect_player_stops", expectStopsArg, false).build(),
         json -> this.writeBlockData(json)));
      tools.add(new Tool("rotate_palette", "Rotate explicit state properties using Minecraft block code.",
         Schema.object().prop("rotation", rotationArg, true).prop("palette", new JsonObject(), true).build(),
         json -> onClient(() -> {
            Args a = new Args(json);
            Frame frame = new Frame(BlockPos.ZERO, rotation(a.string("rotation")));
            StateCache cache = new StateCache(level());
            JsonObject out = new JsonObject();
            if (a.object("palette").size() > 4096) throw new ToolException("Palette too large");
            a.object("palette").entrySet().forEach(e -> {
               var target = frame.target(cache.get(e.getValue().getAsString()));
               JsonObject props = Describe.properties(target.state());
               java.util.StringJoiner join = new java.util.StringJoiner(",", "[", "]");
               props.entrySet().forEach(prop -> {
                  if (target.explicit() == null || target.explicit().contains(prop.getKey()))
                     join.add(prop.getKey() + "=" + prop.getValue().getAsString());
               });
               out.addProperty(e.getKey(), target.state().typeHolder().getRegisteredName() + (join.length() > 2 ? join.toString() : ""));
            });
            return out;
         })));
      return new McpHttpServer.Toolset(tools, INSTRUCTIONS);
   }

   static <T> T onClient(Supplier<T> task) throws Exception {
      Minecraft mc = Minecraft.getInstance();
      if (mc.isSameThread()) {
         return task.get();
      }

      try {
         return (T)mc.submit(task).get(30L, TimeUnit.SECONDS);
      } catch (TimeoutException e) {
         throw new ToolException("The game did not answer within 30s.");
      }
   }

   private static Minecraft mc() {
      return Minecraft.getInstance();
   }

   static LocalPlayer self() {
      LocalPlayer player = mc().player;
      if (player != null && mc().level != null) {
         return player;
      } else {
         throw new ToolException("The player is not in a world. Join a world or server first.");
      }
   }

   static ClientLevel level() {
      self();
      return mc().level;
   }

   private JsonElement playerInfo(Args args) {
      LocalPlayer me = self();
      ClientLevel level = level();
      Player player = me;
      if (args.has("player")) {
         String name = args.string("player");
         player = level.players()
            .stream()
            .filter(p -> p.getName().getString().equalsIgnoreCase(name))
            .findFirst()
            .orElseThrow(() -> new ToolException("Player not visible: " + name));
      }

      Direction facing = player.getDirection();
      BlockPos front = player.blockPosition().relative(facing, 4);
      Integer groundY = groundY(level, front.getX(), front.getZ());
      JsonObject o = new JsonObject();
      o.addProperty("name", player.getName().getString());
      o.addProperty("dimension", level.dimension().identifier().toString());
      o.add("pos", Describe.vec(player.position()));
      o.add("block_pos", Describe.pos(player.blockPosition()));
      o.add("eye_pos", Describe.vec(player.getEyePosition()));
      o.addProperty("yaw", Math.round(player.getYRot() * 10.0F) / 10.0);
      o.addProperty("pitch", Math.round(player.getXRot() * 10.0F) / 10.0);
      o.addProperty("facing", facing.getSerializedName());
      o.add("view_vector", Describe.vec(player.getViewVector(1.0F)));
      o.addProperty("build_rotation", rotationName(rotationFor(facing)));
      o.add("suggested_origin", Describe.pos(new BlockPos(front.getX(), groundY == null ? player.blockPosition().getY() : groundY + 1, front.getZ())));
      o.addProperty(
         "note",
         "suggested_origin is on the ground 4 blocks in front of the player. With build_rotation, local +z points away from the player and local +x to their left; shift the origin so the structure is centred."
      );
      o.addProperty("world_min_y", level.getMinY());
      o.addProperty("world_max_y", level.getMaxY());
      o.addProperty("render_distance_chunks", mc().options.getEffectiveRenderDistance());
      ClientPacketListener connection = mc().getConnection();
      o.addProperty("multiplayer", mc().getSingleplayerServer() == null);
      o.addProperty("can_setblock", connection != null && connection.getCommands().getRoot().getChild("setblock") != null);
      o.addProperty("can_fill", connection != null && connection.getCommands().getRoot().getChild("fill") != null);
      JsonArray visible = new JsonArray();
      level.players().forEach(p -> visible.add(p.getName().getString()));
      o.add("visible_players", visible);
      return o;
   }

   private JsonElement lookTarget(Args args) {
      LocalPlayer player = self();
      ClientLevel level = level();
      double range = Math.min(Math.max(args.number("range", 32.0), 1.0), 256.0);
      JsonObject o = new JsonObject();
      HitResult blockHit = player.pick(range, 1.0F, false);
      double blockDist = range;
      if (blockHit instanceof BlockHitResult bhr && bhr.getType() == Type.BLOCK) {
         BlockPos pos = bhr.getBlockPos();
         JsonObject b = Describe.block(level.getBlockState(pos), true);
         b.add("pos", Describe.pos(pos));
         b.addProperty("face", bhr.getDirection().getSerializedName());
         b.add("place_against_pos", Describe.pos(pos.relative(bhr.getDirection())));
         o.add("looking_at_block", b);
         blockDist = bhr.getLocation().distanceTo(player.getEyePosition());
      } else {
         o.add("looking_at_block", null);
      }

      if (player.pick(range, 1.0F, true) instanceof BlockHitResult fhr && fhr.getType() == Type.BLOCK) {
         FluidState fluid = level.getFluidState(fhr.getBlockPos());
         if (!fluid.isEmpty()) {
            JsonObject f = Describe.fluid(fluid, true);
            f.add("pos", Describe.pos(fhr.getBlockPos()));
            o.add("looking_at_fluid", f);
         }
      }

      if (!o.has("looking_at_fluid")) {
         o.add("looking_at_fluid", null);
      }

      Entity target = mc().crosshairPickEntity;
      if (target == null) {
         Vec3 eye = player.getEyePosition();
         Vec3 view = player.getViewVector(1.0F);
         AABB sweep = player.getBoundingBox().expandTowards(view.scale(blockDist)).inflate(1.0);
         EntityHitResult hit = ProjectileUtil.getEntityHitResult(
            player, eye, eye.add(view.scale(blockDist)), sweep, ex -> !ex.isSpectator() && ex.isPickable(), blockDist * blockDist
         );
         target = hit == null ? null : hit.getEntity();
      }

      if (target != null) {
         JsonObject e = Describe.entity(target);
         e.addProperty("distance", Math.round(target.position().distanceTo(player.getEyePosition()) * 100.0) / 100.0);
         o.add("looking_at_entity", e);
      } else {
         o.add("looking_at_entity", null);
      }

      return o;
   }

   private JsonElement inspectBlock(Args args) {
      ClientLevel level = level();
      BlockPos pos = args.pos("pos");
      requireLoaded(level, pos);
      JsonObject o = Describe.block(level.getBlockState(pos), true);
      o.add("pos", Describe.pos(pos));
      FluidState fluid = level.getFluidState(pos);
      o.add("fluid", fluid.isEmpty() ? null : Describe.fluid(fluid, true));
      JsonArray entities = new JsonArray();

      AABB cell = new AABB(pos);
      for (Entity e : level.entitiesForRendering()) {
         if (!cell.contains(e.position()) && !cell.intersects(e.getBoundingBox())) continue;
         entities.add(Describe.entity(e));
      }

      o.add("entities", entities);
      o.addProperty("sky_light", level.getBrightness(LightLayer.SKY, pos));
      o.addProperty("block_light", level.getBrightness(LightLayer.BLOCK, pos));
      return o;
   }

   private JsonElement scanRegion(Args args) {
      ClientLevel level = level();
      BlockPos a = args.pos("from");
      BlockPos b = args.pos("to");
      BlockPos min = new BlockPos(Math.min(a.getX(), b.getX()), Math.min(a.getY(), b.getY()), Math.min(a.getZ(), b.getZ()));
      BlockPos max = new BlockPos(Math.max(a.getX(), b.getX()), Math.max(a.getY(), b.getY()), Math.max(a.getZ(), b.getZ()));
      long sx = max.getX() - min.getX() + 1L;
      long sy = max.getY() - min.getY() + 1L;
      long sz = max.getZ() - min.getZ() + 1L;
      long volume = sx * sy * sz;
      if (volume > Config.MAX_SCAN_VOLUME.getAsInt()) {
         throw new ToolException("Region is " + volume + " blocks; the limit is " + Config.MAX_SCAN_VOLUME.getAsInt() + ". Scan smaller pieces.");
      }

      boolean withTags = args.bool("include_tags", true);
      Map<BlockState, Integer> palette = new LinkedHashMap<>();
      JsonArray layers = new JsonArray();
      MutableBlockPos cursor = new MutableBlockPos();
      boolean anyUnloaded = false;

      for (int y = min.getY(); y <= max.getY(); y++) {
         JsonArray rows = new JsonArray();

         for (int z = min.getZ(); z <= max.getZ(); z++) {
            StringBuilder row = new StringBuilder();

            for (int x = min.getX(); x <= max.getX(); x++) {
               if (x > min.getX()) {
                  row.append(' ');
               }

               cursor.set(x, y, z);
               if (!WorldView.loaded(level, cursor)) {
                  row.append('?');
                  anyUnloaded = true;
               } else {
                  BlockState state = level.getBlockState(cursor);
                  row.append(palette.computeIfAbsent(state, s -> palette.size()));
               }
            }

            rows.add(row.toString());
         }

         layers.add(rows);
      }

      JsonArray paletteJson = new JsonArray();
      palette.forEach((state, idx) -> {
         JsonObject entry = Describe.block(state, withTags);
         entry.addProperty("index", idx);
         paletteJson.add(entry);
      });
      JsonObject o = new JsonObject();
      o.add("origin", Describe.pos(min));
      o.add("size", Describe.pos(new BlockPos((int)sx, (int)sy, (int)sz)));
      o.addProperty("dimension", level.dimension().identifier().toString());
      o.addProperty("world_id", java.util.UUID.nameUUIDFromBytes(worldKey(level).getBytes(java.nio.charset.StandardCharsets.UTF_8)).toString());
      o.addProperty("layout", "layers[y - origin.y][z - origin.z] is a row of palette indices for x = origin.x .. origin.x + size.x - 1");
      if (anyUnloaded) {
         o.addProperty("warning", "'?' marks chunks outside the player's render distance.");
      }

      o.add("palette", paletteJson);
      if (args.bool("surface_biomes", false)) {
         JsonArray samples = new JsonArray();
         for (int z = min.getZ(); z <= max.getZ(); z++) {
            for (int x = min.getX(); x <= max.getX(); x++) {
               for (int y = max.getY(); y >= min.getY(); y--) {
                  cursor.set(x, y, z);
                  if (!WorldView.loaded(level, cursor)) break;
                  if (!level.getBlockState(cursor).isAir()) {
                     JsonArray sample = new JsonArray();
                     sample.add(x);
                     sample.add(y);
                     sample.add(z);
                     sample.add(level.getBiome(cursor).getRegisteredName());
                     samples.add(sample);
                     break;
                  }
               }
            }
         }
         o.add("surface_biomes", samples);
      }
      o.add("layers", layers);
      if (args.bool("include_entities", true)) {
         JsonArray entities = new JsonArray();
         AABB box = new AABB(min.getX(), min.getY(), min.getZ(), max.getX() + 1, max.getY() + 1, max.getZ() + 1);

         // Displays can have zero width and height exactly on the box boundary.
         for (Entity e : level.entitiesForRendering()) {
            if (!box.contains(e.position()) && !box.intersects(e.getBoundingBox())) continue;
            JsonObject info = Describe.entity(e);
            if (args.bool("display_data", false) && e instanceof net.minecraft.world.entity.Display) {
               info.add("display", Diagnostics.display(e));
            }
            entities.add(info);
         }

         o.add("entities", entities);
      }

      return o;
   }

   private JsonElement terrain(Args args) {
      ClientLevel level = level();
      int[] a = args.xz("from");
      int[] b = args.xz("to");
      int minX = Math.min(a[0], b[0]);
      int maxX = Math.max(a[0], b[0]);
      int minZ = Math.min(a[1], b[1]);
      int maxZ = Math.max(a[1], b[1]);
      long area = (long)(maxX - minX + 1) * (maxZ - minZ + 1);
      if (area > 16384L) {
         throw new ToolException("Area is " + area + " columns; the limit is 16384 (128x128).");
      }

      Map<BlockState, Integer> palette = new LinkedHashMap<>();
      JsonArray surface = new JsonArray();
      JsonArray top = new JsonArray();

      for (int z = minZ; z <= maxZ; z++) {
         StringBuilder heights = new StringBuilder();
         StringBuilder blocks = new StringBuilder();

         for (int x = minX; x <= maxX; x++) {
            if (x > minX) {
               heights.append(' ');
               blocks.append(' ');
            }

            Integer y = groundY(level, x, z);
            if (y == null) {
               heights.append('?');
               blocks.append('?');
            } else {
               BlockState state = level.getBlockState(new BlockPos(x, y, z));
               heights.append(y);
               blocks.append(palette.computeIfAbsent(state, s -> palette.size()));
            }
         }

         surface.add(heights.toString());
         top.add(blocks.toString());
      }

      JsonArray paletteJson = new JsonArray();
      palette.forEach((statex, idx) -> {
         JsonObject entry = new JsonObject();
         entry.addProperty("index", idx);
         entry.addProperty("state", BlockStateParser.serialize(statex));
         if (!statex.getFluidState().isEmpty()) {
            entry.addProperty("fluid", Describe.id(statex.getFluidState().typeHolder()));
         }

         paletteJson.add(entry);
      });
      JsonObject o = new JsonObject();
      o.add("from", xzJson(minX, minZ));
      o.add("to", xzJson(maxX, maxZ));
      o.addProperty("layout", "surface[z - from.z] and top[z - from.z] are rows for x = from.x .. to.x; '?' = not loaded");
      o.add("surface", surface);
      o.add("top", top);
      o.add("palette", paletteJson);
      return o;
   }

   static Integer groundY(ClientLevel level, int x, int z) {
      if (!WorldView.loaded(level, new BlockPos(x, level.getMinY(), z))) {
         return null;
      }

      MutableBlockPos cursor = new MutableBlockPos(x, level.getMaxY(), z);

      for (int y = level.getMaxY(); y >= level.getMinY(); y--) {
         BlockState state = level.getBlockState(cursor.setY(y));
         if (!state.isAir() && !state.is(BlockTags.LEAVES) && (state.isSolid() || !state.getFluidState().isEmpty())) {
            return y;
         }
      }

      return level.getMinY();
   }

   private JsonElement describeBlockType(Args args) {
      Identifier id = Identifier.parse(args.string("block"));
      Block block = (Block)BuiltInRegistries.BLOCK.getOptional(id).orElseThrow(() -> new ToolException("Unknown block: " + id + ". Use search_blocks."));
      BlockState def = block.defaultBlockState();
      JsonObject o = new JsonObject();
      o.addProperty("block", id.toString());
      o.addProperty("default_state", BlockStateParser.serialize(def));
      o.add("properties", Describe.possibleValues(def));
      o.add("block_tags", Describe.tags(def.typeHolder().tags()));
      o.addProperty("waterloggable", def.hasProperty(BlockStateProperties.WATERLOGGED));
      o.addProperty("two_part", def.hasProperty(BlockStateProperties.DOUBLE_BLOCK_HALF) || def.hasProperty(BlockStateProperties.BED_PART));
      o.addProperty("has_block_entity", def.hasBlockEntity());
      o.addProperty("replaceable", def.canBeReplaced());
      o.addProperty("solid", def.isSolid());
      String orientation = Orientation.note(block);
      if (orientation != null) {
         o.addProperty("orientation", orientation);
      }

      return o;
   }

   private JsonElement searchBlocks(Args args) {
      String query = args.string("query", "").toLowerCase();
      TagKey<Block> tag = args.has("tag") ? blockTag(args.string("tag")) : null;
      int limit = Math.max(1, args.integer("limit", 100));
      JsonArray results = new JsonArray();
      int total = 0;

      for (Block block : BuiltInRegistries.BLOCK) {
         Holder<Block> holder = BuiltInRegistries.BLOCK.wrapAsHolder(block);
         String id = holder.getRegisteredName();
         if ((query.isEmpty() || id.contains(query)) && (tag == null || holder.is(tag))) {
            total++;
            if (results.size() < limit) {
               results.add(id);
            }
         }
      }

      JsonObject o = new JsonObject();
      o.addProperty("total", total);
      o.add("blocks", results);
      return o;
   }

   private JsonElement listBlockTags(Args args) {
      String query = args.string("query", "").toLowerCase();
      JsonArray results = new JsonArray();
      BuiltInRegistries.BLOCK
         .getTags()
         .filter(set -> set.key().location().toString().contains(query))
         .sorted((x, y) -> x.key().location().toString().compareTo(y.key().location().toString()))
         .forEach(set -> {
            JsonObject t = new JsonObject();
            t.addProperty("tag", "#" + set.key().location());
            t.addProperty("blocks", set.size());
            results.add(t);
         });
      JsonObject o = new JsonObject();
      o.add("tags", results);
      return o;
   }

   /**
    * What the client thread produced: a queued job, a dry-run report awaiting its walk check, or a plan that
    * replaces containers and waits until the server has said what is in them.
    */
   private record Planned(BuildQueue.Job job, JsonObject report, WalkChecks.Prepared walk, Pending pending) {
   }

   private record Pending(List<BlockPos> containers, java.util.function.Function<Map<BlockPos, String>, BuildQueue.Job> commit) {
   }

   private JsonElement build(JsonObject json, BuilderTools.Planner planner) throws Exception {
      Args args = new Args(json);
      Planned planned = onClient(() -> {
         ClientLevel level = level();
         requireWorld(args, level);
         boolean dryRun = args.bool("dry_run", false);
         if (!dryRun) {
            requireCommand("setblock");
         }

         if (args.has("walk") && !dryRun) {
            throw new ToolException("'walk' belongs to dry_run=true; after building use check_walkability.");
         }

         BuilderTools.PlanOptions extra = new BuilderTools.PlanOptions();
         Map<BlockPos, CommandPlanner.Target> targets = planner.targets(args, level, extra);
         CommandPlanner.Options opt = new CommandPlanner.Options();
         opt.autoConnect = args.bool("auto_connect", true);
         opt.autoWaterlog = args.bool("auto_waterlog", true);
         opt.maxBlocks = Config.MAX_BLOCKS_PER_CALL.getAsInt();
         opt.strict = args.bool("strict", true) && strictSupported();
         Predicate<BlockState> filter = args.has("replace_filter") ? this.replaceFilter(args.array("replace_filter")) : null;
         if (extra.extraFilter != null) {
            filter = filter == null ? extra.extraFilter : filter.and(extra.extraFilter);
         }

         opt.replaceFilter = filter;
         opt.gapFix = GapRules.Mode.parse(args.string("gap_fix", "planned"));
         String stairFix = args.string("stair_fix", "auto");
         if (!stairFix.equals("auto") && !stairFix.equals("off")) {
            throw new ToolException("stair_fix must be auto or off");
         }

         opt.stairFix = stairFix.equals("auto");
         opt.glazingFix = GlazingRules.Mode.parse(args.string("glazing_fix", "auto"));
         opt.doorwayFix = autoOrOff(args, "doorway_fix");
         opt.cornerFix = autoOrOff(args, "corner_fix");
         if (!this.areas().zones(worldKey(level)).isEmpty()) {
            ProtectedAreas.Lookup lookup = this.areas().lookup(worldKey(level));
            // Fences and walls reach into the cell above, so the cell under a passage is taken too.
            opt.reserved = pos -> lookup.at(pos.getX(), pos.getY(), pos.getZ()) != null
               || lookup.at(pos.getX(), pos.getY() + 1, pos.getZ()) != null;
         }
         opt.ownedByUs = pos -> this.undo.placed(worldKey(level), pos);
         WorldView world = WorldView.of(level);
         CommandPlanner.Plan plan = CommandPlanner.plan(world, targets, opt);
         if (!dryRun && plan.commands().stream().anyMatch(c -> c.startsWith("fill"))) {
            requireCommand("fill");
         }

         JsonObject info = plan.toJson();
         info.addProperty("strict", opt.strict);
         info.addProperty("world", worldKey(level));
         addSupportIssues(info, world, plan, targets);
         List<BlockPos> containers = new ArrayList<>();
         plan.toPlace().forEach((pos, target) -> {
            if (plan.previous().get(pos) != target.state() && holdsItems(level, pos)) {
               containers.add(pos);
            }
         });
         List<String> violations = this.violations(level, world, plan);
         boolean ignoreProtected = args.bool("ignore_protected", false);

         if (dryRun) {
            info.addProperty("dry_run", true);
            showArea(plan.toPlace().keySet());
            if (!containers.isEmpty()) {
               JsonArray list = new JsonArray();
               containers.stream().limit(30).forEach(pos -> list.add(pos.toShortString() + " " + level.getBlockState(pos).typeHolder().getRegisteredName()));
               info.add("containers_replaced", list);
            }

            if (!violations.isEmpty()) {
               JsonArray list = new JsonArray();
               violations.stream().limit(30).forEach(list::add);
               info.add("protected_violations", list);
               info.addProperty("protected_violation_count", violations.size());
            }

            addChanges(info, plan, Math.max(0, Math.min(20000, args.integer("max_listed", 300))));
            WalkChecks.Prepared walk = null;
            if (args.has("walk")) {
               Map<BlockPos, BlockState> overlay = new HashMap<>();
               plan.toPlace().forEach((pos, target) -> overlay.put(pos, target.state()));
               walk = WalkChecks.prepare(args.object("walk"), this.frame(args), world, overlay);
            }

            return new Planned(null, info, walk, null);
         }

         if (!violations.isEmpty() && !ignoreProtected) {
            throw new ToolException(
               "Nothing was built: " + violations.size() + " block(s) would close a protected passage.\n"
                  + String.join("\n", violations.subList(0, Math.min(10, violations.size())))
                  + "\nFix the design. Only if the passage really should change: protect_area action=remove, or ignore_protected=true."
            );
         }

         java.util.function.Function<Map<BlockPos, String>, BuildQueue.Job> commit = contents -> {
            requireNotStopped(args);
            if (level() != level) {
               throw new ToolException("Nothing was built: the player changed dimension or world while the build was being prepared.");
            }

            Map<BlockPos, BlockState> placed = new HashMap<>();
            Map<BlockPos, String> data = new HashMap<>();
            CinematicOrder.Result rise = rise(world, plan, info);
            plan.toPlace().forEach((pos, target) -> {
               placed.put(pos, target.state());
               if (plan.previous().get(pos) != target.state()) {
                  String visible = visibleData(level, pos);
                  if (visible != null) {
                     data.put(pos, visible);
                  }
               }
            });
            data.putAll(contents);
            int undoId = -1;
            if (!plan.previous().isEmpty()) {
               undoId = this.undo.push(extra.label, worldKey(level), plan.previous(), placed, data);
               if (undoId >= 0) {
                  info.addProperty("undo_id", undoId);
               }
            }

            if (extra.protect != null && args.bool("protect", true)) {
               extra.protect.undoId = undoId;
               this.areas().add(worldKey(level), extra.protect);
               info.addProperty("protected_zone", extra.protect.name);
            }

            return BuildQueue.enqueue(extra.label, rise == null ? plan.commands() : rise.commands(), info, placed,
               BuildSession.Kind.BUILD, rise);
         };
         return containers.isEmpty()
            ? new Planned(commit.apply(Map.of()), null, null, null)
            : new Planned(null, null, null, new Pending(containers, commit));
      });

      if (planned.pending() != null) {
         Pending pending = planned.pending();
         Map<BlockPos, String> contents = guardContainers(pending.containers(), args.bool("allow_container_loss", false),
            "Nothing was built");
         BuildQueue.Job job = onClient(() -> pending.commit().apply(contents));
         return waitFor(job, BUILD_WAIT_SECONDS);
      }

      if (planned.job() != null) {
         return waitFor(planned.job(), BUILD_WAIT_SECONDS);
      }

      if (planned.walk() != null) {
         planned.report().add("walk", planned.walk().run());
      }

      return planned.report();
   }

   private static void showArea(Set<BlockPos> cells) {
      Box box = null;
      for (BlockPos p : cells) {
         box = new Box(p.getX(), p.getY(), p.getZ(), p.getX(), p.getY(), p.getZ()).union(box);
      }

      if (box != null) {
         PreviewFrame.showPlanned(box);
      }
   }

   /** The plan arranged for cinematic mode, or null to send it as it is. The agent is told which and why. */
   private static CinematicOrder.Result rise(WorldView world, CommandPlanner.Plan plan, JsonObject info) {
      if (!Config.CINEMATIC.getAsBoolean()) {
         return null;
      }

      String refusal = CinematicBlocks.refusal(world, plan.toPlace());
      if (refusal != null) {
         info.addProperty("cinematic", "sent in the ordinary order: " + refusal);
         return null;
      }

      CinematicOrder.Result rise = CinematicOrder.arrange(plan.commands(), box -> {
         CommandPlanner.Target target = plan.toPlace().get(new BlockPos(box.minX(), box.minY(), box.minZ()));
         return target != null && CinematicBlocks.inert(target.state());
      });
      info.addProperty("commands", rise.commands().size());
      info.addProperty("cinematic", "rises in " + (rise.layerStarts().size() + 1) + " steps");
      return rise;
   }

   /** A build sent in parts must not go on after the player stopped or undid one, also when that was between two parts. */
   static void requireNotStopped(Args args) {
      if (args.has("expect_player_stops") && args.integer("expect_player_stops", 0) != BuildQueue.playerStops()) {
         throw new ToolException("Nothing was sent: the build was " + PlayerControls.BY_PLAYER + " (cancel or undo). Ask the user before going on.");
      }
   }

   static void requireWorld(Args args, ClientLevel level) {
      requireNotStopped(args);
      if (args.has("expect_world") && !args.string("expect_world").equals(worldKey(level))) {
         throw new ToolException("Nothing was sent: this belongs to " + args.string("expect_world") + " but the player is now in "
            + worldKey(level) + ". Go back there first.");
      }
   }

   static boolean holdsItems(ClientLevel level, BlockPos pos) {
      if (!WorldView.loaded(level, pos) || !level.getBlockState(pos).hasBlockEntity()) {
         return false;
      }

      net.minecraft.world.level.block.entity.BlockEntity entity = level.getBlockEntity(pos);
      return entity != null && BlockData.holdsItems(entity);
   }

   static String visibleData(ClientLevel level, BlockPos pos) {
      if (!WorldView.loaded(level, pos) || !level.getBlockState(pos).hasBlockEntity()) {
         return null;
      }

      net.minecraft.world.level.block.entity.BlockEntity entity = level.getBlockEntity(pos);
      if (entity == null) {
         return null;
      }

      net.minecraft.nbt.CompoundTag tag = BlockData.visibleData(entity, level.registryAccess());
      return tag == null ? null : tag.toString();
   }

   /**
    * A setblock over a chest deletes what is in it. Asks the server what these containers hold and refuses while
    * any of them holds something or cannot be read. Returns their contents (SNBT) for undo. Not on the client thread.
    */
   static Map<BlockPos, String> guardContainers(List<BlockPos> containers, boolean allowLoss, String refusal) throws Exception {
      return guardContainers(containers, allowLoss, refusal, Map.of());
   }

   /**
    * @param ours contents (SNBT) that the operation being undone put there; a container that still holds exactly those
    *             items is replaced without asking
    */
   static Map<BlockPos, String> guardContainers(List<BlockPos> containers, boolean allowLoss, String refusal, Map<BlockPos, String> ours)
      throws Exception {
      Map<BlockPos, String> contents = new HashMap<>();
      List<String> full = new ArrayList<>();
      List<String> unknown = new ArrayList<>();
      int asked = 0;
      boolean answering = true;

      for (BlockPos pos : containers) {
         net.minecraft.nbt.CompoundTag tag = null;
         if (answering && asked < 256) {
            asked++;
            tag = Diagnostics.blockEntityTag(pos);
            // No reply at all means no permission; asking again only costs three seconds each time.
            answering = tag != null;
         }

         if (tag == null) {
            unknown.add(pos.toShortString());
         } else if (BlockData.hasContents(tag) && !BlockData.sameItems(tag, ours.get(pos))) {
            full.add(pos.toShortString());
            contents.put(pos, BlockData.withoutPosition(tag).toString());
         }
      }

      if (!allowLoss && !(full.isEmpty() && unknown.isEmpty())) {
         StringBuilder message = new StringBuilder(refusal).append(": this would replace ");
         if (!full.isEmpty()) {
            message.append(full.size()).append(" container(s) with items in them, at ")
               .append(String.join(" | ", full.subList(0, Math.min(10, full.size()))));
         }

         if (!unknown.isEmpty()) {
            message.append(full.isEmpty() ? "" : " and ").append(unknown.size())
               .append(" container(s) whose contents the server would not tell, at ")
               .append(String.join(" | ", unknown.subList(0, Math.min(10, unknown.size()))));
         }

         message.append(".\nReplacing a container deletes its items. Build around it or empty it first. ")
            .append("Only if the items may go: allow_container_loss=true (ask the user).");
         throw new ToolException(message.toString(), "containers", full.size() + unknown.size());
      }

      return contents;
   }

   private JsonElement readBlockData(Args args) throws Exception {
      BlockPos a = args.pos("from");
      BlockPos b = args.pos("to");
      JsonArray entries = new JsonArray();
      List<BlockPos> containers = onClient(() -> {
         ClientLevel level = level();
         if ((long)(Math.abs(a.getX() - b.getX()) + 1) * (Math.abs(a.getY() - b.getY()) + 1) * (Math.abs(a.getZ() - b.getZ()) + 1)
            > Config.MAX_SCAN_VOLUME.getAsInt()) {
            throw new ToolException("Region is larger than maxScanVolume. Read smaller pieces.");
         }

         List<BlockPos> found = new ArrayList<>();
         for (BlockPos pos : BlockPos.betweenClosed(a, b)) {
            if (holdsItems(level, pos)) {
               found.add(pos.immutable());
            } else {
               String visible = visibleData(level, pos);
               if (visible != null) {
                  entries.add(dataEntry(pos, visible));
               }
            }
         }

         return found;
      });
      JsonArray unreadable = new JsonArray();
      boolean answering = true;

      for (BlockPos pos : containers) {
         net.minecraft.nbt.CompoundTag tag = answering ? Diagnostics.blockEntityTag(pos) : null;
         if (tag == null) {
            answering = false;
            unreadable.add(Describe.pos(pos));
         } else if (BlockData.hasContents(tag)) {
            entries.add(dataEntry(pos, BlockData.withoutPosition(tag).toString()));
         }
      }

      JsonObject out = new JsonObject();
      out.add("entries", entries);
      if (!unreadable.isEmpty()) {
         out.add("unreadable_containers", unreadable);
      }

      return out;
   }

   private static JsonObject dataEntry(BlockPos pos, String snbt) {
      JsonObject entry = new JsonObject();
      entry.add("pos", Describe.pos(pos));
      entry.addProperty("snbt", snbt);
      return entry;
   }

   private JsonElement writeBlockData(JsonObject json) throws Exception {
      Args args = new Args(json);
      List<String> commands = new ArrayList<>();
      JsonArray skipped = new JsonArray();
      Frame frame = this.frame(args);
      int i = 0;

      for (JsonElement e : args.array("entries")) {
         JsonObject entry = e.getAsJsonObject();
         BlockPos pos = frame.toWorld(Args.pos(entry.get("pos"), "entries[" + i + "].pos"));
         dataCommands(pos, entry.get("snbt").getAsString(), commands, skipped);
         i++;
      }

      BuildQueue.Job job = onClient(() -> {
         ClientLevel level = level();
         requireWorld(args, level);
         requireCommand("data");
         JsonObject info = new JsonObject();
         info.addProperty("world", worldKey(level));
         if (!skipped.isEmpty()) {
            info.add("skipped", skipped);
         }

         return BuildQueue.enqueue("block data (" + args.array("entries").size() + ")", commands, info);
      });
      return waitFor(job, BUILD_WAIT_SECONDS);
   }

   private static void dataCommands(BlockPos pos, String snbt, List<String> commands, JsonArray skipped) {
      try {
         BlockData.Commands result = BlockData.commands(pos, net.minecraft.nbt.TagParser.parseCompoundFully(snbt));
         commands.addAll(result.commands());
         result.skipped().forEach(skipped::add);
      } catch (CommandSyntaxException e) {
         throw new ToolException("Invalid block data at " + pos.toShortString() + ": " + e.getMessage());
      }
   }

   /** doorway_fix and corner_fix are read but not listed in any tool: they are for scripts, not for models. */
   private static boolean autoOrOff(Args args, String key) {
      String value = args.string(key, "auto");
      if (!value.equals("auto") && !value.equals("off")) {
         throw new ToolException(key + " must be auto or off");
      }

      return value.equals("auto");
   }

   /** Judged on the finished plan, so supports added by the same build count. */
   private static void addSupportIssues(
      JsonObject info, WorldView world, CommandPlanner.Plan plan, Map<BlockPos, CommandPlanner.Target> targets
   ) {
      if (targets.size() > 60_000) {
         info.addProperty("support_check", "skipped for builds over 60000 blocks; use check_support on parts");
         return;
      }

      Map<BlockPos, BlockState> overlay = new HashMap<>();
      plan.toPlace().forEach((pos, target) -> overlay.put(pos, target.state()));
      Set<BlockPos> checked = new java.util.LinkedHashSet<>(targets.keySet());
      checked.addAll(plan.toPlace().keySet());
      List<SupportCheck.Issue> issues = SupportCheck.check(world, overlay, checked, 12);
      if (!issues.isEmpty()) {
         info.add("support_issues", issuesJson(issues));
      }
   }

   private static JsonArray issuesJson(List<SupportCheck.Issue> issues) {
      JsonArray list = new JsonArray();

      for (SupportCheck.Issue issue : issues) {
         JsonObject o = new JsonObject();
         o.addProperty("kind", issue.kind());
         o.add("pos", Describe.pos(issue.pos()));
         o.addProperty("block", issue.block());
         o.addProperty("message", issue.message());
         list.add(o);
      }

      return list;
   }

   private JsonElement checkSupport(Args args) {
      ClientLevel level = level();
      BlockPos a = args.pos("from");
      BlockPos b = args.pos("to");
      checkVolume((long)(Math.abs(a.getX() - b.getX()) + 1) * (Math.abs(a.getY() - b.getY()) + 1) * (Math.abs(a.getZ() - b.getZ()) + 1));
      List<BlockPos> positions = new ArrayList<>();
      int unloaded = 0;

      for (BlockPos pos : BlockPos.betweenClosed(a, b)) {
         if (!WorldView.loaded(level, pos)) {
            unloaded++;
         } else if (level.getFluidState(pos).isEmpty()) {
            positions.add(pos.immutable());
         }
      }

      List<SupportCheck.Issue> issues = SupportCheck.check(WorldView.of(level), Map.of(), positions, 30);
      JsonObject o = new JsonObject();
      o.add("support_issues", issuesJson(issues));
      if (unloaded > 0) {
         o.addProperty("unloaded_skipped", unloaded);
      }

      return o;
   }

   private JsonElement checkLight(Args args) {
      ClientLevel level = level();
      BlockPos a = args.pos("from");
      BlockPos b = args.pos("to");
      checkVolume((long)(Math.abs(a.getX() - b.getX()) + 1) * (Math.abs(a.getY() - b.getY()) + 1) * (Math.abs(a.getZ() - b.getZ()) + 1));
      LightSurvey.Result result = LightSurvey.survey(
         WorldView.of(level), a, b,
         pos -> level.getBrightness(LightLayer.BLOCK, pos),
         pos -> level.getBrightness(LightLayer.SKY, pos)
      );
      JsonObject o = new JsonObject();
      o.addProperty("floor_cells", result.floorCells());
      o.addProperty("roofed_floor_cells", result.coveredFloorCells());
      o.addProperty("visible_lamps", result.visibleLamps());
      o.addProperty("dark_roofed_count", result.darkRoofed().size());
      o.addProperty("dark_open_count", result.darkOpen().size());
      JsonArray dark = new JsonArray();
      result.darkRoofed().stream().limit(1500).forEach(pos -> dark.add(Describe.pos(pos)));
      o.add("dark_roofed", dark);
      return o;
   }

   private Map<BlockPos, CommandPlanner.Target> detail(Args args, ClientLevel level, BuilderTools.PlanOptions extra) {
      BuilderTools.Frame frame = this.frame(args);
      Direction outward = null;
      if (args.has("facing")) {
         outward = Direction.byName(args.string("facing"));
         if (outward == null || !outward.getAxis().isHorizontal()) {
            throw new ToolException("'facing' must be north, south, east or west");
         }

         outward = frame.rotation().rotate(outward);
      }

      BlockState trapdoor = new BuilderTools.StateCache(level).get(args.string("block")).state();
      Map<BlockPos, CommandPlanner.Target> targets = Details.plan(
         args.string("kind"), frame.toWorld(args.pos("from")), frame.toWorld(args.pos("to")), outward, trapdoor
      );
      if (!args.bool("overwrite", false)) {
         extra.extraFilter = BlockStateBase::canBeReplaced;
      }

      extra.label = "build_detail " + args.string("kind");
      return targets;
   }

   private Map<BlockPos, CommandPlanner.Target> window(Args args, ClientLevel level, BuilderTools.PlanOptions extra) {
      BuilderTools.Frame frame = this.frame(args);
      Direction outward = Direction.byName(args.string("facing"));
      if (outward == null || !outward.getAxis().isHorizontal()) {
         throw new ToolException("'facing' must be north, south, east or west");
      }
      outward = frame.rotation().rotate(outward);

      BuilderTools.StateCache states = new BuilderTools.StateCache(level);
      String style = args.string("style", "arched").toLowerCase();
      String depthMode = args.string("depth_mode", "recessed").toLowerCase();
      BlockState glass = states.get(args.string("glass", "minecraft:glass_pane")).state();

      String frameStr = args.string("frame_block", "minecraft:stone_brick_stairs");
      BlockState frameReq = states.get(frameStr).state();
      BlockState frameStair = frameReq;
      BlockState frameFull = frameReq;
      if (frameReq.getBlock() instanceof net.minecraft.world.level.block.StairBlock) {
         frameFull = states.get(StructurePrimitives.inferSupportBlock(frameStr)).state();
      } else {
         String inferredStair = inferStairBlock(frameStr);
         if (inferredStair != null) {
            frameStair = states.get(inferredStair).state();
         }
      }

      BlockState sill = args.has("sill_block") && !args.string("sill_block").isBlank()
         ? states.get(args.string("sill_block")).state()
         : null;
      BlockState shutter = args.has("shutters_block") && !args.string("shutters_block").isBlank()
         ? states.get(args.string("shutters_block")).state()
         : null;

      Map<BlockPos, CommandPlanner.Target> targets = Windows.plan(
         style, depthMode, frame.toWorld(args.pos("from")), frame.toWorld(args.pos("to")), outward,
         glass, frameStair, frameFull, sill, shutter
      );
      extra.label = "build_window " + style;
      return targets;
   }

   private static String inferStairBlock(String fullStr) {
      String trimmed = fullStr.trim();
      int br = trimmed.indexOf('[');
      if (br >= 0) {
         trimmed = trimmed.substring(0, br);
      }
      int colon = trimmed.indexOf(':');
      String ns = colon >= 0 ? trimmed.substring(0, colon) : "minecraft";
      String name = colon >= 0 ? trimmed.substring(colon + 1) : trimmed;
      String[] candidates = name.endsWith("s")
         ? new String[]{name.substring(0, name.length() - 1) + "_stairs", name + "_stairs"}
         : new String[]{name + "_stairs", name.replace("_block", "") + "_stairs"};
      for (String c : candidates) {
         Identifier id = Identifier.tryParse(ns + ":" + c);
         if (id != null && BuiltInRegistries.BLOCK.containsKey(id)) {
            Block b = BuiltInRegistries.BLOCK.getOptional(id).orElse(null);
            if (b instanceof net.minecraft.world.level.block.StairBlock) {
               return id.toString();
            }
         }
      }
      return null;
   }

   private static void addChanges(JsonObject info, CommandPlanner.Plan plan, int limit) {
      JsonArray changes = new JsonArray();

      for (Entry<BlockPos, CommandPlanner.Target> e : plan.toPlace().entrySet()) {
         if (plan.previous().get(e.getKey()) == e.getValue().state()) {
            continue;
         }

         if (changes.size() >= limit) {
            info.addProperty("changes_truncated", plan.blocks() - limit);
            break;
         }

         JsonArray row = new JsonArray();
         row.add(e.getKey().getX());
         row.add(e.getKey().getY());
         row.add(e.getKey().getZ());
         row.add(BlockStateParser.serialize(e.getValue().state()));
         if (plan.neighbourUpdates().contains(e.getKey())) {
            row.add("neighbour");
         }

         changes.add(row);
      }

      info.add("changes", changes);
   }

   /** Whether this server's setblock and fill commands accept the trailing "strict". */
   static boolean strictSupported() {
      ClientPacketListener connection = mc().getConnection();
      if (connection == null) {
         return false;
      }

      return hasPath(connection.getCommands().getRoot(), "setblock", "pos", "block", "strict")
         && hasPath(connection.getCommands().getRoot(), "fill", "from", "to", "block", "strict");
   }

   private static boolean hasPath(com.mojang.brigadier.tree.CommandNode<?> node, String... names) {
      for (String name : names) {
         node = node.getChild(name);
         if (node == null) {
            return false;
         }
      }

      return true;
   }

   private ProtectedAreas areas() {
      if (this.protectedAreas == null) {
         this.protectedAreas = new ProtectedAreas(mc().gameDirectory.toPath().resolve("config").resolve("mcpbuilder-protected.json"));
      }

      return this.protectedAreas;
   }

   static String worldKey(ClientLevel level) {
      Minecraft mc = mc();
      String world = mc.getCurrentServer() != null
         ? mc.getCurrentServer().ip
         : mc.getSingleplayerServer() != null ? mc.getSingleplayerServer().getWorldData().getLevelName() : "unknown";
      return world + "|" + level.dimension().identifier();
   }

   private List<String> violations(ClientLevel level, WorldView world, CommandPlanner.Plan plan) {
      Map<BlockPos, BlockState> overlay = new HashMap<>();
      plan.toPlace().forEach((pos, target) -> {
         if (plan.previous().get(pos) != target.state()) {
            overlay.put(pos, target.state());
         }
      });
      return this.violations(level, world, overlay);
   }

   private List<String> violations(ClientLevel level, WorldView world, Map<BlockPos, BlockState> overlay) {
      String key = worldKey(level);
      if (this.areas().zones(key).isEmpty()) {
         return List.of();
      }

      ProtectedAreas.Lookup lookup = this.areas().lookup(key);
      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, overlay);
      List<String> out = new ArrayList<>();

      for (Entry<BlockPos, BlockState> e : overlay.entrySet()) {
         BlockPos pos = e.getKey();
         BlockState state = e.getValue();

         double[][] boxes = WalkWorld.boxes(state, reader, pos);
         ProtectedAreas.Need here = lookup.at(pos.getX(), pos.getY(), pos.getZ());
         if (here != null && !Passage.allows(boxes, here.clear())) {
            out.add(violation(pos, state, here.zone()));
            continue;
         }

         // Fences and walls are taller than their block and reach into the cell above.
         ProtectedAreas.Need above = lookup.at(pos.getX(), pos.getY() + 1, pos.getZ());
         if (above != null) {
            double[][] spill = java.util.Arrays.stream(boxes)
               .filter(b -> b[4] > 1.0001)
               .map(b -> new double[]{b[0], 0, b[2], b[3], b[4] - 1, b[5]})
               .toArray(double[][]::new);
            if (!Passage.allows(spill, above.clear())) {
               out.add(violation(pos, state, above.zone()));
            }
         }
      }

      java.util.Collections.sort(out);
      return out;
   }

   private static String violation(BlockPos pos, BlockState state, String zone) {
      return "[" + pos.getX() + ", " + pos.getY() + ", " + pos.getZ() + "] "
         + state.typeHolder().getRegisteredName() + " closes '" + zone + "'";
   }

   private JsonElement checkWalkability(JsonObject json) throws Exception {
      WalkChecks.Prepared prepared = onClient(
         () -> WalkChecks.prepare(json, this.frame(new Args(json)), WorldView.of(level()), Map.of())
      );
      return prepared.run();
   }

   private JsonElement protectArea(Args args) {
      ClientLevel level = level();
      String key = worldKey(level);
      String action = args.string("action", "list");
      JsonObject o = new JsonObject();
      switch (action) {
         case "add" -> {
            BuilderTools.Frame frame = this.frame(args);
            BlockPos a = frame.toWorld(args.pos("from"));
            BlockPos b = frame.toWorld(args.pos("to"));
            ProtectedAreas.Zone zone = ProtectedAreas.Zone.box(
               args.string("name"), new int[]{a.getX(), a.getY(), a.getZ()}, new int[]{b.getX(), b.getY(), b.getZ()}
            );
            checkVolume(zone.size());
            this.areas().add(key, zone);
            o.addProperty("added", zone.name);
         }
         case "remove" -> o.addProperty("removed", this.areas().remove(key, args.string("name")));
         case "clear" -> o.addProperty("removed", this.areas().clear(key));
         case "list" -> {
         }
         default -> throw new ToolException("Unknown action: " + action);
      }

      JsonArray zones = new JsonArray();

      for (ProtectedAreas.Zone zone : this.areas().zones(key)) {
         JsonObject z = new JsonObject();
         z.addProperty("name", zone.name);
         z.addProperty("cells", zone.size());
         if (zone.from != null) {
            z.add("from", Describe.pos(new BlockPos(zone.from[0], zone.from[1], zone.from[2])));
            z.add("to", Describe.pos(new BlockPos(zone.to[0], zone.to[1], zone.to[2])));
         } else if (!zone.cells.isEmpty()) {
            int[] c = zone.cells.get(0);
            z.add("first_cell", Describe.pos(new BlockPos(c[0], c[1], c[2])));
         }

         zones.add(z);
      }

      o.add("zones", zones);
      o.addProperty("world", key);
      return o;
   }

   static JsonElement waitFor(BuildQueue.Job job, int seconds) throws Exception {
      long deadline = System.currentTimeMillis() + seconds * 1000L;
      while (true) {
         try {
            return job.done().get(Math.max(1, Math.min(500, deadline - System.currentTimeMillis())), TimeUnit.MILLISECONDS);
         } catch (TimeoutException e) {
            // Behind a pause there is nothing to wait for; the agent should hear about it now.
            boolean paused = onClient(BuildQueue::pausedMillis) >= PAUSE_NOTICED_MILLIS;
            if (paused || System.currentTimeMillis() >= deadline) {
               JsonObject status = onClient(BuildQueue::status);
               status.addProperty("state", "running");
               status.addProperty("job_id", job.id());
               status.addProperty("hint", paused ? PAUSED_HINT
                  : "The build is still being sent. Call build_status with wait_seconds to wait for it.");
               return status;
            }
         }
      }
   }

   private Map<BlockPos, CommandPlanner.Target> placeBlocks(Args args, ClientLevel level, BuilderTools.PlanOptions extra) {
      BuilderTools.Frame frame = this.frame(args);
      BuilderTools.StateCache states = new BuilderTools.StateCache(level);
      Map<BlockPos, CommandPlanner.Target> targets = new LinkedHashMap<>();
      int i = 0;

      for (JsonElement e : args.array("blocks")) {
         BlockPos local;
         String stateStr;
         if (e.isJsonArray() && e.getAsJsonArray().size() == 4) {
            JsonArray a = e.getAsJsonArray();
            local = new BlockPos(a.get(0).getAsInt(), a.get(1).getAsInt(), a.get(2).getAsInt());
            stateStr = a.get(3).getAsString();
         } else {
            if (!e.isJsonObject()) {
               throw new ToolException("blocks[" + i + "] must be {pos, state} or [x, y, z, state]");
            }

            JsonObject obj = e.getAsJsonObject();
            if (!obj.has("pos") || !obj.has("state")) {
               throw new ToolException("blocks[" + i + "] needs pos and state");
            }

            local = Args.pos(obj.get("pos"), "blocks[" + i + "].pos");
            stateStr = obj.get("state").getAsString();
         }

         targets.put(frame.toWorld(local), frame.target(states.get(stateStr)));
         i++;
      }

      extra.label = "place_blocks (" + targets.size() + ")";
      return targets;
   }

   private Map<BlockPos, CommandPlanner.Target> fill(Args args, ClientLevel level, BuilderTools.PlanOptions extra) {
      BuilderTools.Frame frame = this.frame(args);
      CommandPlanner.Target target = frame.target(new BuilderTools.StateCache(level).get(args.string("state")));
      CommandPlanner.Target air = new CommandPlanner.Target(Blocks.AIR.defaultBlockState(), Set.of());
      BlockPos a = frame.toWorld(args.pos("from"));
      BlockPos b = frame.toWorld(args.pos("to"));
      int minX = Math.min(a.getX(), b.getX());
      int maxX = Math.max(a.getX(), b.getX());
      int minY = Math.min(a.getY(), b.getY());
      int maxY = Math.max(a.getY(), b.getY());
      int minZ = Math.min(a.getZ(), b.getZ());
      int maxZ = Math.max(a.getZ(), b.getZ());
      checkVolume((long)(maxX - minX + 1) * (maxY - minY + 1) * (maxZ - minZ + 1));
      String mode = args.string("mode", "replace");
      Map<BlockPos, CommandPlanner.Target> targets = new LinkedHashMap<>();

      for (int y = minY; y <= maxY; y++) {
         for (int z = minZ; z <= maxZ; z++) {
            for (int x = minX; x <= maxX; x++) {
               boolean edge = x == minX || x == maxX || y == minY || y == maxY || z == minZ || z == maxZ;
               switch (mode) {
                  case "replace":
                  case "keep":
                     targets.put(new BlockPos(x, y, z), target);
                     break;
                  case "hollow":
                     targets.put(new BlockPos(x, y, z), edge ? target : air);
                     break;
                  case "outline":
                     if (edge) {
                        targets.put(new BlockPos(x, y, z), target);
                     }
                     break;
                  default:
                     throw new ToolException("Unknown mode: " + mode);
               }
            }
         }
      }

      if (mode.equals("keep")) {
         extra.extraFilter = BlockStateBase::canBeReplaced;
      }

      extra.label = "fill " + mode;
      return targets;
   }

   private Map<BlockPos, CommandPlanner.Target> drawShape(Args args, ClientLevel level, BuilderTools.PlanOptions extra) {
      CommandPlanner.Target target = new BuilderTools.StateCache(level).get(args.string("state"));
      String shape = args.string("shape");
      boolean hollow = args.bool("hollow", false);
      Map<BlockPos, CommandPlanner.Target> targets = new LinkedHashMap<>();
      switch (shape) {
         case "sphere":
         case "dome": {
            BlockPos c = args.pos("center");
            double r = args.number("radius", 0.0);
            if (r <= 0.0) {
               throw new ToolException("radius must be > 0");
            }

            int ri = (int)Math.ceil(r);
            checkVolume((long)Math.pow(2 * ri + 1, 3.0));
            Predicate<int[]> inside = px -> px[0] * px[0] + px[1] * px[1] + px[2] * px[2] <= (r + 0.5) * (r + 0.5);

            for (int dy = shape.equals("dome") ? 0 : -ri; dy <= ri; dy++) {
               for (int dz = -ri; dz <= ri; dz++) {
                  for (int dx = -ri; dx <= ri; dx++) {
                     if (inside.test(new int[]{dx, dy, dz}) && (!hollow || !isInterior(inside, dx, dy, dz, true))) {
                        targets.put(c.offset(dx, dy, dz), target);
                     }
                  }
               }
            }
            break;
         }
         case "cylinder": {
            BlockPos c = args.pos("center");
            double r = args.number("radius", 0.0);
            int h = args.integer("height", 1);
            if (r <= 0.0 || h <= 0) {
               throw new ToolException("radius and height must be > 0");
            }

            String axis = args.string("axis", "y");
            int ri = (int)Math.ceil(r);
            checkVolume((long)(2 * ri + 1) * (2 * ri + 1) * h);
            Predicate<int[]> inside = px -> px[0] * px[0] + px[2] * px[2] <= (r + 0.5) * (r + 0.5);

            for (int t = 0; t < h; t++) {
               for (int u = -ri; u <= ri; u++) {
                  for (int v = -ri; v <= ri; v++) {
                     if (inside.test(new int[]{u, 0, v}) && (!hollow || !isInterior(inside, u, 0, v, false))) {
                        BlockPos p = switch (axis) {
                           case "x" -> c.offset(t, u, v);
                           case "z" -> c.offset(u, v, t);
                           default -> c.offset(u, t, v);
                        };
                        targets.put(p, target);
                     }
                  }
               }
            }
            break;
         }
         case "line":
            BlockPos from = args.pos("from");
            BlockPos to = args.pos("to");
            int n = Math.max(Math.abs(to.getX() - from.getX()), Math.max(Math.abs(to.getY() - from.getY()), Math.abs(to.getZ() - from.getZ())));
            checkVolume(n + 1L);

            for (int s = 0; s <= n; s++) {
               double t = n == 0 ? 0.0 : (double)s / n;
               targets.put(
                  new BlockPos(
                     (int)Math.round(from.getX() + (to.getX() - from.getX()) * t),
                     (int)Math.round(from.getY() + (to.getY() - from.getY()) * t),
                     (int)Math.round(from.getZ() + (to.getZ() - from.getZ()) * t)
                  ),
                  target
               );
            }
            break;
         default:
            throw new ToolException("Unknown shape: " + shape);
      }

      extra.label = "draw_shape " + shape;
      return targets;
   }

   private static boolean isInterior(Predicate<int[]> inside, int x, int y, int z, boolean checkY) {
      return inside.test(new int[]{x + 1, y, z})
         && inside.test(new int[]{x - 1, y, z})
         && inside.test(new int[]{x, y, z + 1})
         && inside.test(new int[]{x, y, z - 1})
         && (!checkY || inside.test(new int[]{x, y + 1, z}) && inside.test(new int[]{x, y - 1, z}));
   }

   private Map<BlockPos, CommandPlanner.Target> placeBlueprint(Args args, ClientLevel level, BuilderTools.PlanOptions extra) {
      BuilderTools.Frame frame = new BuilderTools.Frame(args.pos("origin"), rotation(args.string("rotation", "none")));
      BuilderTools.StateCache states = new BuilderTools.StateCache(level);
      Map<Character, CommandPlanner.Target> palette = new HashMap<>();

      for (Entry<String, JsonElement> e : args.object("palette").entrySet()) {
         if (e.getKey().length() != 1) {
            throw new ToolException("Palette keys must be single characters, got '" + e.getKey() + "'");
         }

         if (e.getKey().equals(" ")) {
            throw new ToolException("' ' is reserved for 'leave unchanged'");
         }

         palette.put(e.getKey().charAt(0), frame.target(states.get(e.getValue().getAsString())));
      }

      Map<BlockPos, CommandPlanner.Target> targets = new LinkedHashMap<>();
      JsonArray layers = args.array("layers");

      for (int y = 0; y < layers.size(); y++) {
         JsonArray rows = layers.get(y).getAsJsonArray();

         for (int z = 0; z < rows.size(); z++) {
            String row = rows.get(z).getAsString();

            for (int x = 0; x < row.length(); x++) {
               char ch = row.charAt(x);
               if (ch != ' ') {
                  CommandPlanner.Target target = palette.get(ch);
                  if (target == null) {
                     throw new ToolException("Character '" + ch + "' at layer " + y + ", row " + z + ", column " + x + " is not in the palette");
                  }

                  targets.put(frame.toWorld(x, y, z), target);
               }
            }
         }
      }

      extra.label = "place_blueprint (" + targets.size() + ")";
      return targets;
   }

   private JsonElement buildStatus(Args args) throws Exception {
      if (args.bool("cancel", false)) {
         int n = onClient(() -> BuildQueue.cancelAll("cancelled by build_status"));
         JsonObject o = new JsonObject();
         o.addProperty("cancelled_jobs", n);
         o.addProperty("note", "Blocks already sent stay placed; use undo to revert them.");
         return o;
      }

      int wait = Math.min(Math.max(args.integer("wait_seconds", 0), 0), 100);
      long started = System.currentTimeMillis();
      long deadline = started + wait * 1000L;

      Integer wanted = args.has("job_id") ? args.integer("job_id", 0) : null;
      Supplier<JsonObject> look = () -> {
         JsonObject o = BuildQueue.status();
         JsonObject job = wanted == null ? null : BuildQueue.statusOf(wanted);
         if (job != null) {
            o.add("job", job);
         }

         return o;
      };
      JsonObject status;
      for (status = onClient(look);
         System.currentTimeMillis() < deadline && (wanted != null
            ? status.has("job") && status.getAsJsonObject("job").get("state").getAsString().equals("running")
            : !status.get("current").isJsonNull() || status.get("queued_jobs").getAsInt() > 0);
         status = onClient(look)
      ) {
         if (status.has("paused") && onClient(BuildQueue::pausedMillis) >= PAUSE_NOTICED_MILLIS
            && System.currentTimeMillis() >= Math.min(deadline, started + PAUSE_WAIT_MILLIS)) {
            break;
         }

         Thread.sleep(500L);
      }

      if (status.has("paused")) {
         status.addProperty("hint", PAUSED_HINT);
      }

      return status;
   }

   private static JsonElement broadcastStatus(Args args) throws Exception {
      boolean progress = args.has("progress");
      if (!args.has("message") && !progress && !args.has("stage") && !args.has("bossbar") && !args.bool("clear", false) && !args.bool("sound", false)) {
         throw new ToolException("Give message, progress, stage, bossbar, sound or clear.");
      }

      int percent = progress ? args.integer("progress", 0) : -1;
      if (progress && (percent < 0 || percent > 100)) {
         throw new ToolException("progress must be 0..100");
      }

      ShowCommands.Tone tone = args.has("tone") ? ShowCommands.Tone.parse(args.string("tone")) : ShowCommands.Tone.INFO;
      if (tone == null) {
         throw new ToolException("tone must be info, success, warning or error");
      }

      LiveShow.Announcement what = new LiveShow.Announcement(
         args.has("message") ? args.string("message") : null, percent, args.has("stage") ? args.string("stage") : null, tone,
         args.has("speaker") ? args.string("speaker") : null, args.bool("clear", false),
         args.has("bossbar") ? args.bool("bossbar", false) : null, args.bool("sound", false));
      return onClient(() -> {
         self();
         return LiveShow.announce(what);
      });
   }

   /** What an undo will do, worked out before anything is taken off the history. */
   private record UndoPlan(ClientLevel level, List<UndoHistory.Entry> entries, List<Map<BlockPos, BlockState>> restore,
                           List<BlockPos> containers, Map<BlockPos, String> expectedItems) {
   }

   private JsonElement undo(Args args) throws Exception {
      if (args.bool("list", false)) {
         JsonObject o = new JsonObject();
         o.add("history", this.undo.list());
         return o;
      }

      int steps = Math.max(1, args.integer("steps", 1));
      String changed = args.string("changed", "refuse");
      if (!changed.equals("refuse") && !changed.equals("keep") && !changed.equals("overwrite")) {
         throw new ToolException("changed must be refuse, keep or overwrite");
      }

      Integer id = args.has("id") ? args.integer("id", 0) : null;
      List<BuildQueue.Job> jobs = this.startUndo(steps, id, changed, args.bool("allow_container_loss", false));
      JsonArray results = new JsonArray();

      for (BuildQueue.Job job : jobs) {
         results.add(waitFor(job, 100));
      }

      JsonObject o = new JsonObject();
      o.add("undone", results);
      o.add("remaining_history", this.undo.list());
      return o;
   }

   private List<BuildQueue.Job> startUndo(int steps, Integer id, String changed, boolean allowLoss) throws Exception {
      UndoPlan plan = onClient(() -> this.planUndo(steps, id, changed));
      // Contents of containers that the undo removes are only lost with permission.
      guardContainers(plan.containers(), allowLoss, "Nothing was undone", plan.expectedItems());
      return onClient(() -> {
         ClientLevel level = level();
         if (level != plan.level()) {
            throw new ToolException("Nothing was undone: the player changed dimension or world.");
         }

         List<BuildQueue.Job> queued = new ArrayList<>();

         for (int i = 0; i < plan.entries().size(); i++) {
            UndoHistory.Entry entry = plan.entries().get(i);
            Map<BlockPos, BlockState> restore = plan.restore().get(i);
            List<String> commands = new ArrayList<>();
            restore.keySet().forEach(pos -> {
               // A container that is put back in the same state would keep what is in it now.
               if (entry.placedData().containsKey(pos) || entry.data().containsKey(pos) && holdsItems(level, pos)) {
                  commands.add(clearCommand(pos));
               }
            });
            commands.addAll(CommandPlanner.restoreCommands(restore, strictSupported()));
            JsonArray skipped = new JsonArray();
            entry.data().forEach((pos, snbt) -> {
               if (restore.containsKey(pos)) {
                  dataCommands(pos, snbt, commands, skipped);
               }
            });
            String kill = hasCommand("minecraft:kill") ? "minecraft:kill " : "kill ";
            entry.entities().forEach(uuid -> commands.add(kill + uuid));
            entry.moved().forEach((uuid, from) -> commands.add(from.length >= 4
               ? teleportCommand(uuid, from[0], from[1], from[2], (float)from[3])
               : teleportCommand(uuid, from[0], from[1], from[2])));
            JsonObject info = new JsonObject();
            info.addProperty("undo_of", entry.id());
            info.addProperty("restoring_blocks", restore.size());
            if (restore.size() < entry.previous().size()) {
               info.addProperty("kept_changed_blocks", entry.previous().size() - restore.size());
            }

            if (!entry.entities().isEmpty()) {
               info.addProperty("removing_entities", entry.entities().size());
            }

            if (!skipped.isEmpty()) {
               info.add("skipped", skipped);
            }

            this.undo.remove(entry);
            BuildQueue.Job job = BuildQueue.enqueue("undo " + entry.label(), commands, info, restore, BuildSession.Kind.UNDO, null);
            // An undo that was cut short has to stay possible.
            job.done().thenAccept(status -> {
               if (status.get("state").getAsString().startsWith("cancelled")) {
                  this.undo.restore(entry);
               } else {
                  this.areas().removeByUndo(entry.world(), entry.id());
               }
            });
            queued.add(job);
         }

         return queued;
      });
   }

   static String clearCommand(BlockPos pos) {
      return "setblock " + pos.getX() + " " + pos.getY() + " " + pos.getZ() + " minecraft:air" + (strictSupported() ? " strict" : "");
   }

   static String teleportCommand(java.util.UUID entity, double x, double y, double z) {
      return (hasCommand("minecraft:tp") ? "minecraft:tp " : "tp ") + entity + " " + decimal(x) + " " + decimal(y) + " " + decimal(z);
   }

   static String teleportCommand(java.util.UUID entity, double x, double y, double z, float yaw) {
      return teleportCommand(entity, x, y, z) + " " + String.format(java.util.Locale.ROOT, "%.2f 0.0", yaw);
   }

   private static String decimal(double value) {
      // Always with a point: the game reads a bare integer as the middle of that block.
      return String.format(java.util.Locale.ROOT, "%.4f", value);
   }

   private UndoPlan planUndo(int steps, Integer id, String changed) {
      ClientLevel level = level();
      requireCommand("setblock");
      List<UndoHistory.Entry> entries;
      if (id == null) {
         entries = this.undo.peek(steps);
      } else {
         UndoHistory.Entry entry = this.undo.find(id);
         if (entry == null) {
            throw new ToolException("Nothing was undone: there is no undo entry " + id + ". Use list=true.", "gone");
         }

         List<UndoHistory.Entry> newer = this.undo.newerTouching(entry);
         if (!newer.isEmpty()) {
            throw new ToolException("Nothing was undone: newer entries changed some of the same blocks and have to be undone first: "
               + newer.stream().map(e -> e.id() + " (" + e.label() + ")").toList(), "newer", entry.label());
         }

         entries = List.of(entry);
      }

      String here = worldKey(level);

      for (UndoHistory.Entry entry : entries) {
         if (!entry.world().equals(here)) {
            throw new ToolException("Nothing was undone: undo entry " + entry.id() + " (" + entry.label() + ") belongs to "
               + entry.world() + " and the player is in " + here + ". Go there first; the history is unchanged.", "elsewhere", entry.label());
         }
      }

      WorldView world = WorldView.of(level);
      // Older entries are judged against the world as the newer ones will have left it.
      Map<BlockPos, BlockState> after = new HashMap<>();
      List<Map<BlockPos, BlockState>> restore = new ArrayList<>();
      List<String> conflicts = new ArrayList<>();
      java.util.Set<BlockPos> containers = new java.util.LinkedHashSet<>();

      Map<BlockPos, String> expectedItems = new HashMap<>();
      for (UndoHistory.Entry entry : entries) {
         Map<BlockPos, BlockState> cells = new LinkedHashMap<>();
         entry.previous().forEach((pos, before) -> {
            boolean known = after.containsKey(pos) || world.isLoaded(pos);
            BlockState now = after.containsKey(pos) ? after.get(pos) : known ? world.get(pos) : null;
            BlockState placed = entry.placed().get(pos);
            boolean foreign = now != null && placed != null && UndoRules.changedByOthers(now, placed, before);
            if (foreign && !changed.equals("overwrite")) {
               conflicts.add(pos.toShortString() + " is now " + now.typeHolder().getRegisteredName()
                  + " (the build placed " + placed.typeHolder().getRegisteredName() + ")");
               return;
            }

            cells.put(pos, before);
            // A newer state-only undo may leave the live inventory intact for an older step to clear.
            if (UndoInspector.resetsInventory(entry, pos, now, before) && holdsItems(level, pos) && containers.add(pos)) {
               String recorded = entry.placedData().get(pos);
               if (recorded != null) expectedItems.put(pos, recorded);
            }

            after.put(pos, before);
         });
         restore.add(cells);
      }

      if (!conflicts.isEmpty() && changed.equals("refuse")) {
         throw new ToolException("Nothing was undone: " + conflicts.size() + " block(s) were changed by somebody after the build, "
            + "and undo would overwrite them:\n  " + String.join("\n  ", conflicts.subList(0, Math.min(15, conflicts.size())))
            + "\nAsk the user, then repeat with changed=keep (undo the rest, leave these) or changed=overwrite (undo these too).",
            "changed", conflicts.size());
      }

      return new UndoPlan(level, entries, restore, new ArrayList<>(containers), expectedItems);
   }

   static boolean hasCommand(String name) {
      ClientPacketListener connection = mc().getConnection();
      return connection != null && connection.getCommands().getRoot().getChild(name) != null;
   }

   private JsonElement runCommand(Args args) throws Exception {
      String command = args.string("command").trim();
      String cmd = command.startsWith("/") ? command.substring(1) : command;
      String refused = CommandGuard.refusal(cmd);
      if (refused == null) {
         refused = RawCommands.refusal(cmd);
      }

      if (refused == null && cmd.split("\\s", 2)[0].equalsIgnoreCase("mcpbuilder")) {
         refused = "Not sent: /mcpbuilder is the player's own control over the builds. Ask the user to use it.";
      }

      if (refused != null) {
         throw new ToolException(refused);
      }

      int[] box = RawCommands.blockBox(cmd);
      if (box != null) {
         List<BlockPos> containers = onClient(() -> {
            ClientLevel level = level();
            List<BlockPos> found = new ArrayList<>();
            for (BlockPos pos : BlockPos.betweenClosed(box[0], box[1], box[2], box[3], box[4], box[5])) {
               if (holdsItems(level, pos)) {
                  found.add(pos.immutable());
               }
            }

            return found;
         });
         guardContainers(containers, args.bool("allow_container_loss", false), "Not sent");
      }

      List<String> lines = BuildQueue.startCapture();
      SummonCommand[] summon = new SummonCommand[1];
      java.util.Set<java.util.UUID> before = new HashSet<>();
      ClientLevel[] sentIn = new ClientLevel[1];

      try {
         onClient(() -> {
            LocalPlayer player = self();
            ClientPacketListener connection = mc().getConnection();
            if (connection == null) {
               throw new ToolException("Not connected.");
            }

            summon[0] = SummonCommand.parse(cmd, player.getX(), player.getY(), player.getZ());
            if (summon[0] != null) {
               sentIn[0] = level();
               for (Entity e : sentIn[0].entitiesForRendering()) {
                  before.add(e.getUUID());
               }
            }

            connection.sendCommand(cmd);
            return null;
         });
         Thread.sleep(1500L);
      } finally {
         BuildQueue.stopCapture(lines);
      }

      JsonObject o = new JsonObject();
      o.addProperty("command", "/" + cmd);
      JsonArray out = new JsonArray();
      lines.forEach(out::add);
      o.add("chat_feedback", out);
      if (summon[0] != null) {
         int undoId = onClient(() -> {
            ClientLevel level = level();
            if (level != sentIn[0]) {
               return -1;
            }

            List<java.util.UUID> made = new ArrayList<>();
            for (Entity e : level.entitiesForRendering()) {
               if (e instanceof Player || before.contains(e.getUUID())) {
                  continue;
               }

               String type = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType()).toString();
               if (summon[0].matches(type, e.getX(), e.getY(), e.getZ())) {
                  made.add(e.getUUID());
               }
            }

            // More than one new entity of the kind: which one is ours cannot be told, and undo kills.
            return made.size() == 1 ? this.undo.pushEntities(worldKey(level), made, System.currentTimeMillis()) : -1;
         });
         if (undoId >= 0) {
            o.addProperty("undo_id", undoId);
         } else {
            o.addProperty("undo_note", "this summon is not in the undo history (no single new entity of that type was seen)");
         }
      }

      return o;
   }

   private JsonElement takeScreenshot(Args args) throws Exception {
      int maxWidth = Math.max(128, Math.min(3840, args.integer("max_width", 1024)));
      boolean includeGui = args.bool("include_gui", false);
      boolean hideGui = includeGui && args.bool("hide_gui", false);
      boolean includeImage = args.bool("include_image", true);
      String savePathArg = args.has("save_path") ? args.string("save_path").trim() : null;
      boolean save = args.bool("save", false) || (savePathArg != null && !savePathArg.isEmpty());

      JsonObject meta = onClient(() -> {
         LocalPlayer player = self();
         ClientLevel lvl = level();
         JsonObject m = new JsonObject();
         m.addProperty("dimension", lvl.dimension().identifier().toString());
         m.add("player_pos", Describe.vec(player.position()));
         m.addProperty("yaw", Math.round(player.getYRot() * 10.0F) / 10.0);
         m.addProperty("pitch", Math.round(player.getXRot() * 10.0F) / 10.0);
         m.addProperty("facing", player.getDirection().getSerializedName());
         return m;
      });

      CompletableFuture<CapturedShot> future = new CompletableFuture<>();
      Minecraft mc = mc();
      java.util.concurrent.atomic.AtomicBoolean hudToggled = new java.util.concurrent.atomic.AtomicBoolean(false);

      JsonObject cameraArg = args.has("camera") ? args.object("camera") : null;
      java.util.concurrent.atomic.AtomicReference<FreeCamera> freeCamera = new java.util.concurrent.atomic.AtomicReference<>();
      int waitTicks = 0;
      if (cameraArg != null) {
         Args camera = new Args(cameraArg);
         Vec3 eye = point(camera, "pos");
         float[] angles = camera.has("look_at")
            ? FreeCamera.lookAt(eye, point(camera, "look_at"))
            : new float[]{(float)camera.number("yaw", 0), (float)Math.max(-90, Math.min(90, camera.number("pitch", 20)))};
         waitTicks = Math.max(5, Math.min(200, camera.integer("wait_ticks", 30)));
         meta.add("camera_pos", Describe.vec(eye));
         meta.addProperty("camera_yaw", Math.round(angles[0] * 10.0F) / 10.0);
         meta.addProperty("camera_pitch", Math.round(angles[1] * 10.0F) / 10.0);
         onClient(() -> {
            freeCamera.set(FreeCamera.place(mc, level(), eye, angles[0], angles[1]));
            return null;
         });
      }

      int ticks = waitTicks;
      Runnable capture = () -> captureAndRestoreHud(mc, hudToggled, maxWidth, save, savePathArg, future);
      // Without include_gui the picture is taken before anything but the world has been drawn.
      Runnable take = includeGui ? capture : () -> CleanCapture.arm(capture);
      mc.execute(() -> {
         try {
            if (freeCamera.get() != null) {
               // Give the renderer time to draw the chunks seen from the new spot.
               BuildQueue.scheduleAfterTicks(ticks, take);
            } else if (hideGui && mc.gui != null && mc.gui.hud != null && !mc.gui.hud.isHidden()) {
               mc.gui.hud.toggle();
               hudToggled.set(true);
               BuildQueue.scheduleAfterTicks(2, take);
            } else {
               take.run();
            }
         } catch (Throwable t) {
            restoreHudIfToggled(mc, hudToggled);
            future.completeExceptionally(t);
         }
      });

      CapturedShot shot;
      try {
         shot = future.get(25L, TimeUnit.SECONDS);
      } catch (TimeoutException e) {
         mc.execute(() -> restoreHudIfToggled(mc, hudToggled));
         throw new ToolException("Timed out waiting for Minecraft to render a screenshot.");
      } catch (ExecutionException e) {
         mc.execute(() -> restoreHudIfToggled(mc, hudToggled));
         Throwable cause = e.getCause() != null ? e.getCause() : e;
         throw new ToolException("Failed to capture screenshot: " + cause.getMessage());
      } finally {
         // The view goes back whatever happened.
         CleanCapture.cancel();
         FreeCamera used = freeCamera.get();
         if (used != null) {
            mc.execute(() -> used.restore(mc));
         }
      }

      meta.addProperty("width", shot.width());
      meta.addProperty("height", shot.height());
      meta.addProperty("bytes", shot.png().length);
      if (shot.savedPath() != null) {
         meta.addProperty("saved_path", shot.savedPath());
      }

      JsonArray content = new JsonArray();
      JsonObject textBlock = new JsonObject();
      textBlock.addProperty("type", "text");
      textBlock.addProperty("text", meta.toString());
      content.add(textBlock);

      if (includeImage) {
         JsonObject imgBlock = new JsonObject();
         imgBlock.addProperty("type", "image");
         imgBlock.addProperty("data", Base64.getEncoder().encodeToString(shot.png()));
         imgBlock.addProperty("mimeType", "image/png");
         content.add(imgBlock);
      }

      JsonObject out = new JsonObject();
      out.add("_mcp_content", content);
      return out;
   }

   private static Vec3 point(Args args, String key) {
      JsonArray a = args.array(key);
      if (a.size() != 3) {
         throw new ToolException("'" + key + "' must be [x, y, z]");
      }

      return new Vec3(a.get(0).getAsDouble(), a.get(1).getAsDouble(), a.get(2).getAsDouble());
   }

   private static void restoreHudIfToggled(Minecraft mc, java.util.concurrent.atomic.AtomicBoolean hudToggled) {
      if (hudToggled.compareAndSet(true, false) && mc.gui != null && mc.gui.hud != null && mc.gui.hud.isHidden()) {
         mc.gui.hud.toggle();
      }
   }

   private static void captureAndRestoreHud(
      Minecraft mc,
      java.util.concurrent.atomic.AtomicBoolean hudToggled,
      int maxWidth,
      boolean save,
      String savePathArg,
      CompletableFuture<CapturedShot> future
   ) {
      try {
         Screenshot.takeScreenshot(mc.gameRenderer.mainRenderTarget(), 1, img -> {
            try (NativeImage src = img) {
               int srcW = src.getWidth();
               int srcH = src.getHeight();
               int outW = srcW;
               int outH = srcH;
               byte[] pngBytes;
               if (srcW > maxWidth) {
                  outW = maxWidth;
                  outH = Math.max(1, Math.round((float)srcH * maxWidth / srcW));
                  try (NativeImage resized = new NativeImage(src.format(), outW, outH, false)) {
                     src.resizeSubRectTo(0, 0, srcW, srcH, resized);
                     pngBytes = encodePng(resized);
                  }
               } else {
                  pngBytes = encodePng(src);
               }

               String savedPath = null;
               if (save) {
                  Path target = (savePathArg != null && !savePathArg.isEmpty())
                     ? Path.of(savePathArg)
                     : mc.gameDirectory.toPath().resolve("screenshots").resolve("mcpbuilder_" + System.currentTimeMillis() + ".png");
                  if (!target.isAbsolute()) {
                     target = mc.gameDirectory.toPath().resolve(target);
                  }
                  if (target.getParent() != null) {
                     Files.createDirectories(target.getParent());
                  }
                  Files.write(target, pngBytes);
                  savedPath = target.toAbsolutePath().toString();
               }

               future.complete(new CapturedShot(pngBytes, outW, outH, savedPath));
            } catch (Throwable t) {
               future.completeExceptionally(t);
            } finally {
               mc.execute(() -> restoreHudIfToggled(mc, hudToggled));
            }
         });
      } catch (Throwable t) {
         mc.execute(() -> restoreHudIfToggled(mc, hudToggled));
         future.completeExceptionally(t);
      }
   }

   private static byte[] encodePng(NativeImage image) throws IOException {
      Path tmp = Files.createTempFile("mcpbuilder-shot-", ".png");
      try {
         image.writeToFile(tmp);
         return Files.readAllBytes(tmp);
      } finally {
         Files.deleteIfExists(tmp);
      }
   }

   private record CapturedShot(byte[] png, int width, int height, String savedPath) {
   }

   private BuilderTools.Frame frame(Args args) {
      return new BuilderTools.Frame(args.pos("origin", BlockPos.ZERO), rotation(args.string("rotation", "none")));
   }

   static void requireCommand(String name) {
      ClientPacketListener connection = mc().getConnection();
      if (connection == null || connection.getCommands().getRoot().getChild(name) == null) {
         throw new ToolException(
            "The server does not let this player use /"
               + name
               + ". Ask for operator rights (or the minecraft.command."
               + name
               + " permission); in singleplayer enable cheats."
         );
      }
   }

   static void requireLoaded(ClientLevel level, BlockPos pos) {
      if (!WorldView.loaded(level, pos)) {
         throw new ToolException("Position " + pos.toShortString() + " is outside the loaded area.");
      }
   }

   private Predicate<BlockState> replaceFilter(JsonArray entries) {
      Predicate<BlockState> filter = sx -> false;

      for (JsonElement e : entries) {
         String s = e.getAsString().trim();
         if (s.startsWith("#")) {
            TagKey<Block> tag = blockTag(s);
            filter = filter.or(state -> state.is(tag));
         } else {
            Block block = (Block)BuiltInRegistries.BLOCK
               .getOptional(Identifier.parse(s))
               .orElseThrow(() -> new ToolException("Unknown block in replace_filter: " + s));
            filter = filter.or(state -> state.is(block));
         }
      }

      return filter;
   }

   private static TagKey<Block> blockTag(String s) {
      String name = s.startsWith("#") ? s.substring(1) : s;
      Identifier id = Identifier.parse(name);
      TagKey<Block> tag = TagKey.create(Registries.BLOCK, id);
      if (BuiltInRegistries.BLOCK.getTags().noneMatch(set -> set.key().equals(tag))) {
         throw new ToolException("Unknown block tag: #" + id + ". Use list_block_tags.");
      } else {
         return tag;
      }
   }

   static void checkVolume(long volume) {
      if (volume > Config.MAX_BLOCKS_PER_CALL.getAsInt()) {
         throw new ToolException("Shape covers " + volume + " blocks; the limit per call is " + Config.MAX_BLOCKS_PER_CALL.getAsInt() + ". Split it up.");
      }
   }

   private static Rotation rotation(String name) {
      return switch (name) {
         case "none", "" -> Rotation.NONE;
         case "clockwise_90", "90" -> Rotation.CLOCKWISE_90;
         case "clockwise_180", "180" -> Rotation.CLOCKWISE_180;
         case "counterclockwise_90", "270", "-90" -> Rotation.COUNTERCLOCKWISE_90;
         default -> throw new ToolException("Unknown rotation: " + name);
      };
   }

   private static String rotationName(Rotation r) {
      return switch (r) {
         case NONE -> "none";
         case CLOCKWISE_90 -> "clockwise_90";
         case CLOCKWISE_180 -> "clockwise_180";
         case COUNTERCLOCKWISE_90 -> "counterclockwise_90";
         default -> throw new MatchException(null, null);
      };
   }

   private static Rotation rotationFor(Direction facing) {
      return switch (facing) {
         case WEST -> Rotation.CLOCKWISE_90;
         case NORTH -> Rotation.CLOCKWISE_180;
         case EAST -> Rotation.COUNTERCLOCKWISE_90;
         default -> Rotation.NONE;
      };
   }

   private static JsonArray xzJson(int x, int z) {
      JsonArray arr = new JsonArray();
      arr.add(x);
      arr.add(z);
      return arr;
   }

   record Frame(BlockPos origin, Rotation rotation) {
      BlockPos toWorld(int x, int y, int z) {
         return this.origin.offset(new BlockPos(x, y, z).rotate(this.rotation));
      }

      BlockPos toWorld(BlockPos local) {
         return this.toWorld(local.getX(), local.getY(), local.getZ());
      }

      CommandPlanner.Target target(CommandPlanner.Target t) {
         if (this.rotation == Rotation.NONE) {
            return t;
         }

         BlockState rotated = t.state().rotate(this.rotation);
         if (t.explicit() == null) {
            return new CommandPlanner.Target(rotated, null);
         }

         Set<String> names = new HashSet<>();

         for (String name : t.explicit()) {
            Direction dir = Direction.byName(name);
            names.add(dir != null && dir.getAxis().isHorizontal() ? this.rotation.rotate(dir).getSerializedName() : name);
         }

         return new CommandPlanner.Target(rotated, names);
      }
   }

   static final class PlanOptions {
      Predicate<BlockState> extraFilter;
      ProtectedAreas.Zone protect;
      String label = "build";
   }

   private interface Planner {
      Map<BlockPos, CommandPlanner.Target> targets(Args var1, ClientLevel var2, BuilderTools.PlanOptions var3);
   }

   static final class StateCache {
      private final HolderLookup<Block> blocks;
      private final Map<String, CommandPlanner.Target> cache = new HashMap<>();

      StateCache(ClientLevel level) {
         this.blocks = level.holderLookup(Registries.BLOCK);
      }

      CommandPlanner.Target get(String input) {
         return this.cache.computeIfAbsent(input.trim(), s -> {
            try {
               BlockResult result = BlockStateParser.parseForBlock(this.blocks, s, false);
               Set<String> explicit = new HashSet<>();

               for (Property<?> p : result.properties().keySet()) {
                  explicit.add(p.getName());
               }

               return new CommandPlanner.Target(result.blockState(), explicit);
            } catch (CommandSyntaxException e) {
               throw new ToolException("Invalid block state '" + s + "': " + e.getMessage() + ". Use describe_block_type to see valid properties.");
            }
         });
      }
   }
}
