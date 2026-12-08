package com.mcpbuilder.tools;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mcpbuilder.mcp.ToolException;
import com.mcpbuilder.walk.ProtectedAreas;
import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.Rings;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.block.state.properties.SlabType;

/** High-level semantic structure builders so LLMs specify intent instead of raw block states. */
final class StructurePrimitives {
   private StructurePrimitives() {
   }

   static Map<BlockPos, CommandPlanner.Target> buildStairs(
      Args args, ClientLevel level, BuilderTools.Frame frame, BuilderTools.StateCache states, BuilderTools.PlanOptions extra
   ) {
      BlockPos start = args.pos("start");
      Direction dir = parseHorizontalDir(args.string("direction"), "direction");
      Direction right = dir.getClockWise();
      int steps = args.integer("steps", 0);
      int width = args.integer("width", 1);
      int landing = args.integer("landing", 0);
      int clearHeadroom = args.integer("clear_headroom", 3);
      if (steps < 1 || steps > 64) {
         throw new ToolException("'steps' must be between 1 and 64");
      }
      if (width < 1 || width > 32) {
         throw new ToolException("'width' must be between 1 and 32");
      }
      if (landing < 0 || landing > 8) {
         throw new ToolException("'landing' must be between 0 and 8");
      }
      if (clearHeadroom < 0 || clearHeadroom > 6) {
         throw new ToolException("'clear_headroom' must be between 0 and 6");
      }

      String blockStr = args.string("block");
      CommandPlanner.Target baseStair = states.get(blockStr);
      if (!(baseStair.state().getBlock() instanceof StairBlock)) {
         throw new ToolException("'block' must be a stair block (e.g. minecraft:oak_stairs), got: " + blockStr);
      }

      String support = args.string("support", "inverted_stairs").toLowerCase();
      if (!support.equals("none") && !support.equals("solid") && !support.equals("inverted_stairs")) {
         throw new ToolException("Unknown support '" + support + "'. Use none, solid, or inverted_stairs.");
      }

      String supportStr = args.has("support_block") ? args.string("support_block") : inferSupportBlock(blockStr);
      CommandPlanner.Target supportTarget = states.get(supportStr);

      String railStr = args.has("railing_block") ? args.string("railing_block") : null;
      if (railStr != null && railStr.isBlank()) {
         railStr = null;
      }
      CommandPlanner.Target railTarget = railStr != null ? states.get(railStr) : null;
      String railingSides = args.string("railing_sides", "both").toLowerCase();
      if (!railingSides.equals("both") && !railingSides.equals("left") && !railingSides.equals("right")) {
         throw new ToolException("Unknown railing_sides '" + railingSides + "'. Use both, left, or right.");
      }

      long estimated = (long)(steps + landing) * (width + 2L) * (steps + clearHeadroom + 2L);
      BuilderTools.checkVolume(Math.min(estimated, 200_000L));

      Map<BlockPos, CommandPlanner.Target> local = new LinkedHashMap<>();
      CommandPlanner.Target air = new CommandPlanner.Target(Blocks.AIR.defaultBlockState(), java.util.Set.of());
      CommandPlanner.Target stepTarget = withProp(withProp(baseStair, StairBlock.FACING, dir), StairBlock.HALF, Half.BOTTOM);
      CommandPlanner.Target invertedTarget = withProp(withProp(baseStair, StairBlock.FACING, dir.getOpposite()), StairBlock.HALF, Half.TOP);

      if (clearHeadroom > 0) {
         for (int i = 0; i < steps; i++) {
            for (int w = 0; w < width; w++) {
               BlockPos p = start.relative(dir, i).relative(right, w).above(i);
               for (int k = 1; k <= clearHeadroom; k++) {
                  local.put(p.above(k), air);
               }
            }
         }
         for (int l = 1; l <= landing; l++) {
            for (int w = 0; w < width; w++) {
               BlockPos p = start.relative(dir, steps - 1 + l).relative(right, w).above(steps - 1);
               for (int k = 1; k <= clearHeadroom; k++) {
                  local.put(p.above(k), air);
               }
            }
         }
      }

      for (int i = 0; i < steps; i++) {
         for (int w = 0; w < width; w++) {
            BlockPos stepPos = start.relative(dir, i).relative(right, w).above(i);
            local.put(stepPos, stepTarget);
            if (support.equals("inverted_stairs") && i >= 1) {
               local.put(stepPos.below(), invertedTarget);
            } else if (support.equals("solid")) {
               for (int yy = start.getY(); yy < stepPos.getY(); yy++) {
                  local.put(new BlockPos(stepPos.getX(), yy, stepPos.getZ()), supportTarget);
               }
            }
         }
      }

      for (int l = 1; l <= landing; l++) {
         for (int w = 0; w < width; w++) {
            BlockPos landPos = start.relative(dir, steps - 1 + l).relative(right, w).above(steps - 1);
            local.put(landPos, supportTarget);
            if (support.equals("solid")) {
               for (int yy = start.getY(); yy < landPos.getY(); yy++) {
                  local.put(new BlockPos(landPos.getX(), yy, landPos.getZ()), supportTarget);
               }
            }
         }
      }

      if (railTarget != null) {
         List<Integer> sideOffsets = new ArrayList<>();
         if (railingSides.equals("both") || railingSides.equals("left")) {
            sideOffsets.add(-1);
         }
         if (railingSides.equals("both") || railingSides.equals("right")) {
            sideOffsets.add(width);
         }

         for (int sw : sideOffsets) {
            for (int i = 0; i < steps; i++) {
               BlockPos curb = start.relative(dir, i).relative(right, sw).above(i);
               if (clearHeadroom > 0) {
                  for (int k = 2; k <= clearHeadroom; k++) {
                     local.put(curb.above(k), air);
                  }
               }
               local.put(curb, supportTarget);
               local.put(curb.above(), railTarget);
               if (support.equals("solid")) {
                  for (int yy = start.getY(); yy < curb.getY(); yy++) {
                     local.put(new BlockPos(curb.getX(), yy, curb.getZ()), supportTarget);
                  }
               }
            }
            for (int l = 1; l <= landing; l++) {
               BlockPos curb = start.relative(dir, steps - 1 + l).relative(right, sw).above(steps - 1);
               if (clearHeadroom > 0) {
                  for (int k = 2; k <= clearHeadroom; k++) {
                     local.put(curb.above(k), air);
                  }
               }
               local.put(curb, supportTarget);
               local.put(curb.above(), railTarget);
               if (support.equals("solid")) {
                  for (int yy = start.getY(); yy < curb.getY(); yy++) {
                     local.put(new BlockPos(curb.getX(), yy, curb.getZ()), supportTarget);
                  }
               }
            }
         }
      }

      BuilderTools.checkVolume(local.size());
      extra.label = "build_stairs (" + steps + " steps " + dir.getSerializedName() + ")";
      extra.protect = stairClearance(frame, start, dir, right, steps, width, landing, Math.min(clearHeadroom, 3));
      return toWorldMap(local, frame);
   }

   /**
    * The cells a player needs above a flight: two full cells, and on the steps the lowest 0.8 of a third.
    * The second half step is climbed while the body still overlaps the lower stair, so the head reaches 3.8.
    */
   private static ProtectedAreas.Zone stairClearance(
      BuilderTools.Frame frame, BlockPos start, Direction dir, Direction right, int steps, int width, int landing, int clear
   ) {
      if (clear < 1) {
         return null;
      }

      List<int[]> cells = new ArrayList<>();

      for (int i = 0; i < steps + landing; i++) {
         boolean onStep = i < steps;

         for (int w = 0; w < width; w++) {
            BlockPos p = start.relative(dir, i).relative(right, w).above(Math.min(i, steps - 1));

            for (int k = 1; k <= (onStep ? clear : Math.min(clear, 2)); k++) {
               BlockPos at = frame.toWorld(p.above(k));
               cells.add(new int[]{at.getX(), at.getY(), at.getZ(), k == 3 ? 80 : 100});
            }
         }
      }

      BlockPos first = frame.toWorld(start);
      return ProtectedAreas.Zone.cells("stairs " + first.getX() + " " + first.getY() + " " + first.getZ(), cells);
   }

   static Map<BlockPos, CommandPlanner.Target> buildRoof(
      Args args, ClientLevel level, BuilderTools.Frame frame, BuilderTools.StateCache states, BuilderTools.PlanOptions extra
   ) {
      BlockPos from = args.pos("from");
      BlockPos to = args.pos("to");
      int origMinX = Math.min(from.getX(), to.getX());
      int origMaxX = Math.max(from.getX(), to.getX());
      int origMinZ = Math.min(from.getZ(), to.getZ());
      int origMaxZ = Math.max(from.getZ(), to.getZ());
      int baseY = Math.min(from.getY(), to.getY());

      String style = args.string("style").toLowerCase();
      if (!style.equals("gable") && !style.equals("hip") && !style.equals("pyramid") && !style.equals("shed")) {
         throw new ToolException("Unknown roof style '" + style + "'. Use gable, hip, pyramid, or shed.");
      }

      int overhang = args.integer("overhang", 1);
      if (overhang < 0 || overhang > 3) {
         throw new ToolException("'overhang' must be between 0 and 3");
      }

      String pitch = args.string("pitch", "normal").toLowerCase();
      if (!pitch.equals("normal") && !pitch.equals("shallow") && !pitch.equals("steep")) {
         throw new ToolException("Unknown pitch '" + pitch + "'. Use normal, shallow, or steep.");
      }

      String stairStr = args.string("stair_block");
      CommandPlanner.Target baseStair = states.get(stairStr);
      if (!(baseStair.state().getBlock() instanceof StairBlock)) {
         throw new ToolException("'stair_block' must be a stair block (e.g. minecraft:dark_oak_stairs), got: " + stairStr);
      }

      String slabStr = inferSlabBlock(stairStr);
      CommandPlanner.Target baseSlab = states.get(slabStr);
      CommandPlanner.Target bottomSlab = withPropIfPresent(baseSlab, SlabBlock.TYPE, SlabType.BOTTOM);
      CommandPlanner.Target topSlab = withPropIfPresent(baseSlab, SlabBlock.TYPE, SlabType.TOP);

      CommandPlanner.Target customRidge = args.has("ridge_block") && !args.string("ridge_block").isBlank()
         ? states.get(args.string("ridge_block"))
         : null;
      CommandPlanner.Target supportTarget = states.get(inferSupportBlock(stairStr));
      CommandPlanner.Target gableTarget = args.has("gable_block") && !args.string("gable_block").isBlank()
         ? states.get(args.string("gable_block"))
         : null;
      boolean eaveTrim = args.bool("eave_trim", true);

      int minX = origMinX - overhang;
      int maxX = origMaxX + overhang;
      int minZ = origMinZ - overhang;
      int maxZ = origMaxZ + overhang;
      long spanArea = (long)(maxX - minX + 1) * (maxZ - minZ + 1);
      if (spanArea > 20000L) {
         throw new ToolException("Roof footprint is too large (" + spanArea + " columns).");
      }

      Map<BlockPos, CommandPlanner.Target> local = new LinkedHashMap<>();

      switch (style) {
         case "gable": {
            String ridgeAxis = args.string("ridge_axis", "auto").toLowerCase();
            if (!ridgeAxis.equals("auto") && !ridgeAxis.equals("x") && !ridgeAxis.equals("z")) {
               throw new ToolException("Unknown ridge_axis '" + ridgeAxis + "'. Use auto, x, or z.");
            }
            boolean ridgeX = ridgeAxis.equals("x") || (ridgeAxis.equals("auto") && (origMaxX - origMinX) >= (origMaxZ - origMinZ));
            int sMin = ridgeX ? minZ : minX;
            int sMax = ridgeX ? maxZ : maxX;
            int origSMin = ridgeX ? origMinZ : origMinX;
            int origSMax = ridgeX ? origMaxZ : origMaxX;
            int origAlongMin = ridgeX ? origMinX : origMinZ;
            int origAlongMax = ridgeX ? origMaxX : origMaxZ;
            int alongMin = ridgeX ? minX : minZ;
            int alongMax = ridgeX ? maxX : maxZ;

            int span = sMax - sMin + 1;
            int steps = span / 2;
            boolean odd = (span % 2) == 1;
            Direction lowFacing = ridgeX ? Direction.SOUTH : Direction.EAST;
            Direction highFacing = ridgeX ? Direction.NORTH : Direction.WEST;

            Map<Integer, Integer> surfaceY = new LinkedHashMap<>();
            for (int step = 0; step < steps; step++) {
               int lowC = sMin + step;
               int highC = sMax - step;
               int y = roofHeightForStep(baseY, step, pitch);
               surfaceY.put(lowC, y);
               surfaceY.put(highC, y);

               CommandPlanner.Target lowT = roofElementForStep(baseStair, bottomSlab, topSlab, lowFacing, step, pitch);
               CommandPlanner.Target highT = roofElementForStep(baseStair, bottomSlab, topSlab, highFacing, step, pitch);

               for (int a = alongMin; a <= alongMax; a++) {
                  BlockPos lowPos = ridgeX ? new BlockPos(a, y, lowC) : new BlockPos(lowC, y, a);
                  BlockPos highPos = ridgeX ? new BlockPos(a, y, highC) : new BlockPos(highC, y, a);
                  if (pitch.equals("steep")) {
                     local.put(lowPos, supportTarget);
                     local.put(lowPos.above(), lowT);
                     local.put(highPos, supportTarget);
                     local.put(highPos.above(), highT);
                  } else {
                     local.put(lowPos, lowT);
                     local.put(highPos, highT);
                  }

                  if (eaveTrim && overhang > 0 && pitch.equals("normal") && step >= 1 && (a < origAlongMin || a > origAlongMax)) {
                     CommandPlanner.Target trimLow = withProp(withProp(baseStair, StairBlock.FACING, lowFacing.getOpposite()), StairBlock.HALF, Half.TOP);
                     CommandPlanner.Target trimHigh = withProp(withProp(baseStair, StairBlock.FACING, highFacing.getOpposite()), StairBlock.HALF, Half.TOP);
                     local.put(lowPos.below(), trimLow);
                     local.put(highPos.below(), trimHigh);
                  }
               }
            }

            if (odd) {
               int centerC = (sMin + sMax) / 2;
               int peakY = roofHeightForStep(baseY, steps, pitch);
               CommandPlanner.Target ridgeTarget = ridgeForStep(customRidge, bottomSlab, topSlab, steps, pitch);
               surfaceY.put(centerC, peakY);
               for (int a = alongMin; a <= alongMax; a++) {
                  BlockPos peakPos = ridgeX ? new BlockPos(a, peakY, centerC) : new BlockPos(centerC, peakY, a);
                  putSteepOrDirect(local, peakPos, ridgeTarget, supportTarget, pitch);
               }
            }

            if (gableTarget != null) {
               for (int endA : new int[]{origAlongMin, origAlongMax}) {
                  for (int c = origSMin; c <= origSMax; c++) {
                     Integer topY = surfaceY.get(c);
                     if (topY == null) {
                        continue;
                     }
                     for (int yy = baseY; yy < topY; yy++) {
                        BlockPos gp = ridgeX ? new BlockPos(endA, yy, c) : new BlockPos(c, yy, endA);
                        local.putIfAbsent(gp, gableTarget);
                     }
                  }
               }
            }
            break;
         }

         case "hip":
         case "pyramid": {
            int lx0 = minX;
            int lx1 = maxX;
            int lz0 = minZ;
            int lz1 = maxZ;
            int step = 0;

            while (lx0 <= lx1 && lz0 <= lz1) {
               int y = roofHeightForStep(baseY, step, pitch);
               CommandPlanner.Target ridgeTarget = ridgeForStep(customRidge, bottomSlab, topSlab, step, pitch);
               if (lx0 == lx1 && lz0 == lz1) {
                  putSteepOrDirect(local, new BlockPos(lx0, y, lz0), ridgeTarget, supportTarget, pitch);
                  break;
               }
               if (lx0 == lx1) {
                  for (int z = lz0; z <= lz1; z++) {
                     putSteepOrDirect(local, new BlockPos(lx0, y, z), ridgeTarget, supportTarget, pitch);
                  }
                  break;
               }
               if (lz0 == lz1) {
                  for (int x = lx0; x <= lx1; x++) {
                     putSteepOrDirect(local, new BlockPos(x, y, lz0), ridgeTarget, supportTarget, pitch);
                  }
                  break;
               }

               CommandPlanner.Target northEdge = roofElementForStep(baseStair, bottomSlab, topSlab, Direction.SOUTH, step, pitch);
               CommandPlanner.Target southEdge = roofElementForStep(baseStair, bottomSlab, topSlab, Direction.NORTH, step, pitch);
               CommandPlanner.Target westEdge = roofElementForStep(baseStair, bottomSlab, topSlab, Direction.EAST, step, pitch);
               CommandPlanner.Target eastEdge = roofElementForStep(baseStair, bottomSlab, topSlab, Direction.WEST, step, pitch);

               for (int x = lx0; x <= lx1; x++) {
                  putSteepOrDirect(local, new BlockPos(x, y, lz0), northEdge, supportTarget, pitch);
                  putSteepOrDirect(local, new BlockPos(x, y, lz1), southEdge, supportTarget, pitch);
               }
               for (int z = lz0 + 1; z <= lz1 - 1; z++) {
                  putSteepOrDirect(local, new BlockPos(lx0, y, z), westEdge, supportTarget, pitch);
                  putSteepOrDirect(local, new BlockPos(lx1, y, z), eastEdge, supportTarget, pitch);
               }

               lx0++;
               lx1--;
               lz0++;
               lz1--;
               step++;
            }
            break;
         }

         case "shed": {
            Direction slopeDir = parseHorizontalDir(args.string("slope_direction", "south"), "slope_direction");
            boolean alongZ = slopeDir == Direction.NORTH || slopeDir == Direction.SOUTH;
            int sMin = alongZ ? minZ : minX;
            int sMax = alongZ ? maxZ : maxX;
            int origSMin = alongZ ? origMinZ : origMinX;
            int origSMax = alongZ ? origMaxZ : origMaxX;
            int alongMin = alongZ ? minX : minZ;
            int alongMax = alongZ ? maxX : maxZ;
            int origAlongMin = alongZ ? origMinX : origMinZ;
            int origAlongMax = alongZ ? origMaxX : origMaxZ;
            int span = sMax - sMin + 1;

            Map<Integer, Integer> surfaceY = new LinkedHashMap<>();
            for (int step = 0; step < span; step++) {
               int c = (slopeDir == Direction.SOUTH || slopeDir == Direction.EAST) ? (sMin + step) : (sMax - step);
               int y = roofHeightForStep(baseY, step, pitch);
               surfaceY.put(c, y);
               CommandPlanner.Target t = roofElementForStep(baseStair, bottomSlab, topSlab, slopeDir, step, pitch);
               for (int a = alongMin; a <= alongMax; a++) {
                  BlockPos p = alongZ ? new BlockPos(a, y, c) : new BlockPos(c, y, a);
                  putSteepOrDirect(local, p, t, supportTarget, pitch);
               }
            }

            if (gableTarget != null) {
               for (int sideA : new int[]{origAlongMin, origAlongMax}) {
                  for (int c = origSMin; c <= origSMax; c++) {
                     Integer topY = surfaceY.get(c);
                     if (topY == null) {
                        continue;
                     }
                     for (int yy = baseY; yy < topY; yy++) {
                        BlockPos gp = alongZ ? new BlockPos(sideA, yy, c) : new BlockPos(c, yy, sideA);
                        local.putIfAbsent(gp, gableTarget);
                     }
                  }
               }
            }
            break;
         }
      }

      BuilderTools.checkVolume(local.size());
      extra.label = "build_roof (" + style + ")";
      return toWorldMap(local, frame);
   }

   static Map<BlockPos, CommandPlanner.Target> buildFence(
      Args args, ClientLevel level, BuilderTools.Frame frame, BuilderTools.StateCache states, BuilderTools.PlanOptions extra
   ) {
      String blockStr = args.string("block");
      CommandPlanner.Target fenceTarget = states.get(blockStr);
      int height = args.integer("height", 1);
      if (height < 1 || height > 16) {
         throw new ToolException("'height' must be between 1 and 16");
      }

      String postStr = args.has("post_block") && !args.string("post_block").isBlank() ? args.string("post_block") : null;
      CommandPlanner.Target postTarget = postStr != null ? states.get(postStr) : fenceTarget;
      int postHeight = args.integer("post_height", height);
      if (postHeight < 1 || postHeight > 16) {
         throw new ToolException("'post_height' must be between 1 and 16");
      }

      int postInterval = args.integer("post_interval", 0);
      if (postInterval < 0 || postInterval > 64) {
         throw new ToolException("'post_interval' must be between 0 and 64");
      }

      CommandPlanner.Target capTarget = args.has("post_cap") && !args.string("post_cap").isBlank()
         ? states.get(args.string("post_cap"))
         : null;
      boolean hasDistinctPosts = postStr != null || capTarget != null || postHeight != height;

      String defaultGateStr = args.has("gate_block") && !args.string("gate_block").isBlank()
         ? args.string("gate_block")
         : inferGateBlock(blockStr);
      boolean followTerrain = args.bool("follow_terrain", false);

      List<BlockPos> waypoints = new ArrayList<>();
      boolean closed = args.bool("closed", false);
      boolean round = args.has("center") || args.has("radius");
      if (round) {
         if (!args.has("center") || !args.has("radius")) {
            throw new ToolException("A circle needs both 'center' and 'radius'.");
         }
         if (args.has("points") || args.has("from") || args.has("to")) {
            throw new ToolException("Give either a circle (center, radius) or from/to/points, not both.");
         }
      } else if (args.has("points")) {
         JsonArray pts = args.array("points");
         if (pts.size() < 2) {
            throw new ToolException("'points' must contain at least 2 positions");
         }
         for (int i = 0; i < pts.size(); i++) {
            waypoints.add(Args.pos(pts.get(i), "points[" + i + "]"));
         }
      } else if (args.has("from") && args.has("to")) {
         BlockPos a = args.pos("from");
         BlockPos b = args.pos("to");
         int y = Math.min(a.getY(), b.getY());
         if (a.getX() == b.getX() || a.getZ() == b.getZ()) {
            waypoints.add(new BlockPos(a.getX(), y, a.getZ()));
            waypoints.add(new BlockPos(b.getX(), y, b.getZ()));
            closed = false;
         } else {
            int x0 = Math.min(a.getX(), b.getX());
            int x1 = Math.max(a.getX(), b.getX());
            int z0 = Math.min(a.getZ(), b.getZ());
            int z1 = Math.max(a.getZ(), b.getZ());
            waypoints.add(new BlockPos(x0, y, z0));
            waypoints.add(new BlockPos(x1, y, z0));
            waypoints.add(new BlockPos(x1, y, z1));
            waypoints.add(new BlockPos(x0, y, z1));
            closed = true;
         }
      } else {
         throw new ToolException("Provide 'from' + 'to', 'points', or 'center' + 'radius'.");
      }

      List<FenceCell> path = new ArrayList<>();
      Map<Long, Integer> pathByXZ = new LinkedHashMap<>();
      int segCount = round ? 0 : closed ? waypoints.size() : waypoints.size() - 1;
      int totalSteps = 0;

      // Straight pieces of a circle, by column: the only places a gate can stand in it.
      Map<Long, Character> straight = new LinkedHashMap<>();
      BlockPos center = round ? args.pos("center") : null;
      int radius = round ? args.integer("radius", 0) : 0;
      if (round) {
         if (radius < 2 || radius > 128) {
            throw new ToolException("'radius' must be between 2 and 128");
         }
         boolean partial = args.has("start_angle") || args.has("end_angle");
         if (partial && !(args.has("start_angle") && args.has("end_angle"))) {
            throw new ToolException("An arc needs both 'start_angle' and 'end_angle'.");
         }
         List<Rings.Cell> cells = partial
            ? Rings.arc(radius, args.number("start_angle", 0), args.number("end_angle", 0))
            : Rings.ring(radius);
         for (int k = 0; k < cells.size(); k++) {
            Rings.Cell c = cells.get(k);
            int x = center.getX() + c.x();
            int z = center.getZ() + c.z();
            // Without an interval: posts at the ends of an arc, at the four compass points of a full circle.
            boolean marked = partial ? k == 0 || k == cells.size() - 1 : postInterval == 0 && (c.x() == 0 || c.z() == 0);
            boolean isPost = hasDistinctPosts && (marked || postInterval > 0 && k % postInterval == 0);
            char line = Rings.straight(cells, c.x(), c.z());
            if (line != 0) {
               straight.put(packXZ(x, z), line);
            }
            pathByXZ.put(packXZ(x, z), path.size());
            path.add(new FenceCell(x, center.getY(), z, line != 0 ? line : Math.abs(c.z()) >= Math.abs(c.x()) ? 'X' : 'Z', isPost));
         }
      }

      for (int s = 0; s < segCount; s++) {
         BlockPos p0 = waypoints.get(s);
         BlockPos p1 = waypoints.get((s + 1) % waypoints.size());
         char primaryAxis = Math.abs(p1.getX() - p0.getX()) >= Math.abs(p1.getZ() - p0.getZ()) ? 'X' : 'Z';
         List<BlockPos> segCells = traceOrthogonal2D(p0, p1);
         for (int k = 0; k < segCells.size(); k++) {
            if (s > 0 && k == 0) {
               continue;
            }
            if (closed && s == segCount - 1 && k == segCells.size() - 1) {
               continue;
            }
            BlockPos c = segCells.get(k);
            boolean cornerOrEnd = k == 0 || k == segCells.size() - 1;
            char axis = primaryAxis;
            if (k > 0) {
               BlockPos prev = segCells.get(k - 1);
               axis = c.getX() != prev.getX() ? 'X' : 'Z';
            }
            boolean isPost = hasDistinctPosts && (cornerOrEnd || PostSpacing.isIntervalPost(k, segCells.size(), postInterval));
            long key = packXZ(c.getX(), c.getZ());
            Integer existingIdx = pathByXZ.get(key);
            if (existingIdx != null) {
               FenceCell prevCell = path.get(existingIdx);
               if (isPost && !prevCell.post) {
                  path.set(existingIdx, new FenceCell(c.getX(), c.getY(), c.getZ(), prevCell.axis, true));
               }
            } else {
               pathByXZ.put(key, path.size());
               path.add(new FenceCell(c.getX(), c.getY(), c.getZ(), axis, isPost));
            }
            totalSteps++;
         }
      }

      if (path.isEmpty()) {
         throw new ToolException("Fence path is empty.");
      }

      Map<Long, GateSpec> gatePlacements = new LinkedHashMap<>();
      if (args.has("gates")) {
         JsonArray gates = args.array("gates");
         for (int i = 0; i < gates.size(); i++) {
            JsonElement ge = gates.get(i);
            int gx;
            int gz;
            Integer gy = null;
            String gateStr = defaultGateStr;
            int gWidth = 1;
            boolean open = false;
            if (ge.isJsonArray()) {
               JsonArray arr = ge.getAsJsonArray();
               if (arr.size() == 2) {
                  gx = arr.get(0).getAsInt();
                  gz = arr.get(1).getAsInt();
               } else if (arr.size() == 3) {
                  gx = arr.get(0).getAsInt();
                  gy = arr.get(1).getAsInt();
                  gz = arr.get(2).getAsInt();
               } else {
                  throw new ToolException("gates[" + i + "] array must be [x,z] or [x,y,z]");
               }
            } else if (ge.isJsonObject()) {
               JsonObject obj = ge.getAsJsonObject();
               boolean byAngle = round && obj.has("angle");
               if (!byAngle && !obj.has("pos")) {
                  throw new ToolException("gates[" + i + "] object needs 'pos'" + (round ? " or 'angle'" : ""));
               }
               JsonArray pArr = byAngle ? new JsonArray() : obj.getAsJsonArray("pos");
               if (byAngle) {
                  double angle = Math.toRadians(obj.get("angle").getAsDouble());
                  gx = center.getX() + (int)Math.round(radius * Math.sin(angle));
                  gz = center.getZ() - (int)Math.round(radius * Math.cos(angle));
               } else if (pArr.size() == 2) {
                  gx = pArr.get(0).getAsInt();
                  gz = pArr.get(1).getAsInt();
               } else if (pArr.size() == 3) {
                  gx = pArr.get(0).getAsInt();
                  gy = pArr.get(1).getAsInt();
                  gz = pArr.get(2).getAsInt();
               } else {
                  throw new ToolException("gates[" + i + "].pos must be [x,z] or [x,y,z]");
               }
               if (obj.has("block") && !obj.get("block").isJsonNull()) {
                  gateStr = obj.get("block").getAsString();
               }
               if (obj.has("width") && !obj.get("width").isJsonNull()) {
                  gWidth = Math.max(1, Math.min(2, obj.get("width").getAsInt()));
               }
               if (obj.has("open") && !obj.get("open").isJsonNull()) {
                  open = obj.get("open").getAsBoolean();
               }
            } else {
               throw new ToolException("gates[" + i + "] must be [x,z], [x,y,z], or {pos,...}");
            }

            CommandPlanner.Target gateBase = states.get(gateStr);
            if (!(gateBase.state().getBlock() instanceof FenceGateBlock)) {
               throw new ToolException("Gate block must be a fence gate, got: " + gateStr);
            }

            FenceCell nearest = path.get(0);
            long directKey = packXZ(gx, gz);
            if (pathByXZ.containsKey(directKey)) {
               nearest = path.get(pathByXZ.get(directKey));
            } else {
               int bestDist = Integer.MAX_VALUE;
               for (FenceCell cell : path) {
                  int d = Math.abs(cell.x - gx) + Math.abs(cell.z - gz);
                  if (d < bestDist) {
                     bestDist = d;
                     nearest = cell;
                  }
               }
            }

            int step = 1;
            if (round) {
               FenceCell best = null;
               long bestDist = Long.MAX_VALUE;
               for (FenceCell cell : path) {
                  long d = (long)(cell.x - gx) * (cell.x - gx) + (long)(cell.z - gz) * (cell.z - gz);
                  if (straight.containsKey(packXZ(cell.x, cell.z)) && d < bestDist) {
                     bestDist = d;
                     best = cell;
                  }
               }
               if (best == null) {
                  throw new ToolException("gates[" + i + "]: this circle has no straight piece for a gate; use a larger radius.");
               }
               nearest = best;
               gx = best.x;
               gz = best.z;
               long next = packXZ(gx + (best.axis == 'X' ? 1 : 0), gz + (best.axis == 'Z' ? 1 : 0));
               step = straight.containsKey(next) ? 1 : -1;
            }

            char axis = nearest.axis;
            Direction gateFacing = axis == 'X' ? Direction.NORTH : Direction.EAST;
            CommandPlanner.Target gateTarget = withProp(
               withProp(gateBase, FenceGateBlock.FACING, gateFacing), FenceGateBlock.OPEN, open
            );
            int baseGateY = gy != null ? gy : nearest.y;

            for (int w = 0; w < gWidth; w++) {
               int wx = gx + (axis == 'X' ? w * step : 0);
               int wz = gz + (axis == 'Z' ? w * step : 0);
               long gKey = packXZ(wx, wz);
               gatePlacements.put(gKey, new GateSpec(wx, baseGateY, wz, gateTarget));
               if (!pathByXZ.containsKey(gKey)) {
                  pathByXZ.put(gKey, path.size());
                  path.add(new FenceCell(wx, baseGateY, wz, axis, false));
               }
            }
         }
      }

      BuilderTools.checkVolume((long)path.size() * Math.max(height, postHeight + 1));

      Map<BlockPos, CommandPlanner.Target> worldTargets = new LinkedHashMap<>();
      CommandPlanner.Target air = new CommandPlanner.Target(Blocks.AIR.defaultBlockState(), java.util.Set.of());

      for (FenceCell cell : path) {
         long key = packXZ(cell.x, cell.z);
         GateSpec gate = gatePlacements.get(key);
         BlockPos baseWorld = frame.toWorld(cell.x, gate != null ? gate.y : cell.y, cell.z);
         if (followTerrain) {
            Integer gy = BuilderTools.groundY(level, baseWorld.getX(), baseWorld.getZ());
            if (gy != null) {
               baseWorld = new BlockPos(baseWorld.getX(), gy + 1, baseWorld.getZ());
            }
         }

         if (gate != null) {
            worldTargets.put(baseWorld, frame.target(gate.target));
            int clearTop = Math.max(height, 2);
            for (int dy = 1; dy < clearTop; dy++) {
               worldTargets.put(baseWorld.above(dy), air);
            }
         } else if (cell.post) {
            CommandPlanner.Target pt = frame.target(postTarget);
            for (int dy = 0; dy < postHeight; dy++) {
               worldTargets.put(baseWorld.above(dy), pt);
            }
            if (capTarget != null) {
               worldTargets.put(baseWorld.above(postHeight), frame.target(capTarget));
            }
         } else {
            CommandPlanner.Target ft = frame.target(fenceTarget);
            for (int dy = 0; dy < height; dy++) {
               worldTargets.put(baseWorld.above(dy), ft);
            }
         }
      }

      extra.label = "build_fence (" + path.size() + " cols)";
      return worldTargets;
   }

   private static int roofHeightForStep(int baseY, int step, String pitch) {
      return switch (pitch) {
         case "shallow" -> baseY + step / 2;
         case "steep" -> baseY + step * 2;
         default -> baseY + step;
      };
   }

   private static CommandPlanner.Target roofElementForStep(
      CommandPlanner.Target baseStair,
      CommandPlanner.Target bottomSlab,
      CommandPlanner.Target topSlab,
      Direction facing,
      int step,
      String pitch
   ) {
      if (pitch.equals("shallow")) {
         return (step % 2 == 0) ? bottomSlab : topSlab;
      }
      return withProp(withProp(baseStair, StairBlock.FACING, facing), StairBlock.HALF, Half.BOTTOM);
   }

   private static CommandPlanner.Target ridgeForStep(
      CommandPlanner.Target customRidge,
      CommandPlanner.Target bottomSlab,
      CommandPlanner.Target topSlab,
      int step,
      String pitch
   ) {
      if (customRidge != null) {
         return customRidge;
      }
      if (pitch.equals("shallow")) {
         return (step % 2 == 0) ? bottomSlab : topSlab;
      }
      return bottomSlab;
   }

   private static void putSteepOrDirect(
      Map<BlockPos, CommandPlanner.Target> map,
      BlockPos pos,
      CommandPlanner.Target topTarget,
      CommandPlanner.Target supportTarget,
      String pitch
   ) {
      if (pitch.equals("steep")) {
         map.put(pos, supportTarget);
         map.put(pos.above(), topTarget);
      } else {
         map.put(pos, topTarget);
      }
   }

   private static List<BlockPos> traceOrthogonal2D(BlockPos a, BlockPos b) {
      List<BlockPos> out = new ArrayList<>();
      int x0 = a.getX();
      int z0 = a.getZ();
      int y0 = a.getY();
      int x1 = b.getX();
      int z1 = b.getZ();
      int y1 = b.getY();
      int dx = Math.abs(x1 - x0);
      int dz = Math.abs(z1 - z0);
      int sx = Integer.compare(x1, x0);
      int sz = Integer.compare(z1, z0);
      int total = dx + dz;
      int x = x0;
      int z = z0;
      int err = dx - dz;
      int step = 0;
      out.add(new BlockPos(x, y0, z));

      while (x != x1 || z != z1) {
         int e2 = 2 * err;
         if (x != x1 && (z == z1 || e2 >= 0)) {
            err -= dz;
            x += sx;
         } else {
            err += dx;
            z += sz;
         }
         step++;
         int yy = total == 0 ? y0 : Math.round(y0 + (float)(y1 - y0) * step / total);
         out.add(new BlockPos(x, yy, z));
      }

      return out;
   }

   private static Direction parseHorizontalDir(String value, String argName) {
      Direction d = Direction.byName(value.trim().toLowerCase());
      if (d == null || !d.getAxis().isHorizontal()) {
         throw new ToolException("'" + argName + "' must be north, south, east, or west (got '" + value + "')");
      }
      return d;
   }

   private static String stripNamespaceAndProps(String stateStr) {
      String s = stateStr.trim();
      int br = s.indexOf('[');
      if (br >= 0) {
         s = s.substring(0, br);
      }
      int colon = s.indexOf(':');
      return colon >= 0 ? s.substring(colon + 1) : s;
   }

   private static String namespaceOf(String stateStr) {
      String s = stateStr.trim();
      int br = s.indexOf('[');
      if (br >= 0) {
         s = s.substring(0, br);
      }
      int colon = s.indexOf(':');
      return colon >= 0 ? s.substring(0, colon) : "minecraft";
   }

   private static String findExistingBlock(String ns, String... candidates) {
      for (String c : candidates) {
         Identifier id = Identifier.tryParse(ns + ":" + c);
         if (id != null && BuiltInRegistries.BLOCK.containsKey(id)) {
            return id.toString();
         }
      }
      return null;
   }

   static String inferSupportBlock(String stairStr) {
      String ns = namespaceOf(stairStr);
      String name = stripNamespaceAndProps(stairStr);
      if (name.endsWith("_stairs")) {
         String base = name.substring(0, name.length() - "_stairs".length());
         String found = findExistingBlock(ns, base + "_planks", base + "s", base, base + "_block");
         if (found != null) {
            return found;
         }
      }
      return "minecraft:stone_bricks";
   }

   static String inferSlabBlock(String stairStr) {
      String ns = namespaceOf(stairStr);
      String name = stripNamespaceAndProps(stairStr);
      if (name.endsWith("_stairs")) {
         String base = name.substring(0, name.length() - "_stairs".length());
         String found = findExistingBlock(ns, base + "_slab");
         if (found != null) {
            return found;
         }
      }
      return "minecraft:stone_brick_slab";
   }

   static String inferGateBlock(String fenceStr) {
      String ns = namespaceOf(fenceStr);
      String name = stripNamespaceAndProps(fenceStr);
      if (name.endsWith("_fence")) {
         String base = name.substring(0, name.length() - "_fence".length());
         String found = findExistingBlock(ns, base + "_fence_gate");
         if (found != null) {
            return found;
         }
      }
      return "minecraft:oak_fence_gate";
   }

   private static <T extends Comparable<T>> CommandPlanner.Target withProp(
      CommandPlanner.Target target, Property<T> prop, T value
   ) {
      BlockState next = target.state().setValue(prop, value);
      return new CommandPlanner.Target(next, target.explicit()).withProperty(prop.getName());
   }

   private static <T extends Comparable<T>> CommandPlanner.Target withPropIfPresent(
      CommandPlanner.Target target, Property<T> prop, T value
   ) {
      return target.state().hasProperty(prop) ? withProp(target, prop, value) : target;
   }

   private static Map<BlockPos, CommandPlanner.Target> toWorldMap(
      Map<BlockPos, CommandPlanner.Target> local, BuilderTools.Frame frame
   ) {
      Map<BlockPos, CommandPlanner.Target> world = new LinkedHashMap<>(local.size());
      for (Entry<BlockPos, CommandPlanner.Target> e : local.entrySet()) {
         world.put(frame.toWorld(e.getKey()), frame.target(e.getValue()));
      }
      return world;
   }

   private static long packXZ(int x, int z) {
      return ((long)x << 32) ^ (z & 0xFFFFFFFFL);
   }

   private record FenceCell(int x, int y, int z, char axis, boolean post) {
   }

   private record GateSpec(int x, int y, int z, CommandPlanner.Target target) {
   }
}
