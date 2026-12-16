package com.mcpbuilder.world;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import com.mcpbuilder.mcp.ToolException;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.FloatTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.StairsShape;
import org.joml.Quaternionf;
import org.joml.Vector3f;

/** Which block ends up where when a box is moved, copied, mirrored, rotated or repeated, also when places overlap. */
public final class RegionMove {
   private RegionMove() {
   }

   public record Transform(boolean mirrorX, boolean mirrorZ, Rotation rotation) {
      public static final Transform IDENTITY = new Transform(false, false, Rotation.NONE);

      public static Transform parse(String mirror, String rotate) {
         boolean mx = false;
         boolean mz = false;
         if (mirror != null && !mirror.isBlank()) {
            switch (mirror.toLowerCase(Locale.ROOT)) {
               case "none" -> {}
               case "x", "front_back" -> mx = true;
               case "z", "left_right" -> mz = true;
               case "xz", "zx", "both" -> {
                  mx = true;
                  mz = true;
               }
               default -> throw new ToolException("mirror must be none, x, z or xz");
            }
         }

         Rotation rot = Rotation.NONE;
         if (rotate != null && !rotate.isBlank()) {
            rot = switch (rotate.toLowerCase(Locale.ROOT)) {
               case "none", "0" -> Rotation.NONE;
               case "cw_90", "clockwise_90", "90" -> Rotation.CLOCKWISE_90;
               case "180", "cw_180", "clockwise_180" -> Rotation.CLOCKWISE_180;
               case "ccw_90", "counterclockwise_90", "270", "-90" -> Rotation.COUNTERCLOCKWISE_90;
               default -> throw new ToolException("rotate must be none, cw_90, 180 or ccw_90");
            };
         }

         return new Transform(mx, mz, rot);
      }

      public boolean isIdentity() {
         return !mirrorX && !mirrorZ && rotation == Rotation.NONE;
      }

      public boolean oddReflection() {
         return mirrorX ^ mirrorZ;
      }

      public BlockPos mapPos(BlockPos p, BlockPos low, BlockPos high, BlockPos destOrigin) {
         int w = high.getX() - low.getX();
         int d = high.getZ() - low.getZ();
         int dx = p.getX() - low.getX();
         int dy = p.getY() - low.getY();
         int dz = p.getZ() - low.getZ();
         if (mirrorX) {
            dx = w - dx;
         }
         if (mirrorZ) {
            dz = d - dz;
         }

         int rx;
         int rz;
         switch (rotation) {
            case CLOCKWISE_90 -> {
               rx = d - dz;
               rz = dx;
            }
            case CLOCKWISE_180 -> {
               rx = w - dx;
               rz = d - dz;
            }
            case COUNTERCLOCKWISE_90 -> {
               rx = dz;
               rz = w - dx;
            }
            default -> {
               rx = dx;
               rz = dz;
            }
         }

         return destOrigin.offset(rx, dy, rz);
      }

      public BlockState mapState(BlockState state) {
         BlockState out = state;
         if (mirrorX) {
            out = out.mirror(Mirror.FRONT_BACK);
            // Vanilla StairBlock.mirror(FRONT_BACK) forgets to flip shape chirality on EAST/WEST stairs (MC-105103).
            if (out.hasProperty(StairBlock.SHAPE) && out.hasProperty(StairBlock.FACING)
               && out.getValue(StairBlock.FACING).getAxis() == Direction.Axis.X) {
               out = out.setValue(StairBlock.SHAPE, flipStairShape(out.getValue(StairBlock.SHAPE)));
            }
         }
         if (mirrorZ) {
            out = out.mirror(Mirror.LEFT_RIGHT);
         }
         if (rotation != Rotation.NONE) {
            out = out.rotate(rotation);
         }
         return out;
      }

      private static StairsShape flipStairShape(StairsShape shape) {
         return switch (shape) {
            case INNER_LEFT -> StairsShape.INNER_RIGHT;
            case INNER_RIGHT -> StairsShape.INNER_LEFT;
            case OUTER_LEFT -> StairsShape.OUTER_RIGHT;
            case OUTER_RIGHT -> StairsShape.OUTER_LEFT;
            case STRAIGHT -> StairsShape.STRAIGHT;
         };
      }

      /** Maps an entity position and yaw into [nx, ny, nz, nyaw]. */
      public double[] mapEntity(double x, double y, double z, float yaw, BlockPos low, BlockPos high, BlockPos destOrigin) {
         double W = high.getX() - low.getX() + 1.0;
         double D = high.getZ() - low.getZ() + 1.0;
         double dx = x - low.getX();
         double dy = y - low.getY();
         double dz = z - low.getZ();
         float nyaw = yaw;
         if (mirrorX) {
            dx = W - dx;
            nyaw = -nyaw;
         }
         if (mirrorZ) {
            dz = D - dz;
            nyaw = 180f - nyaw;
         }

         double rx;
         double rz;
         switch (rotation) {
            case CLOCKWISE_90 -> {
               rx = D - dz;
               rz = dx;
               nyaw += 90f;
            }
            case CLOCKWISE_180 -> {
               rx = W - dx;
               rz = D - dz;
               nyaw += 180f;
            }
            case COUNTERCLOCKWISE_90 -> {
               rx = dz;
               rz = W - dx;
               nyaw -= 90f;
            }
            default -> {
               rx = dx;
               rz = dz;
            }
         }

         nyaw = ((nyaw + 180f) % 360f + 360f) % 360f - 180f;
         return new double[]{destOrigin.getX() + rx, destOrigin.getY() + dy, destOrigin.getZ() + rz, nyaw};
      }

      /** Reflects a block_display's local transformation across local X when an odd mirror is applied. */
      public static CompoundTag reflectLocalX(CompoundTag transformation) {
         ListTag tr = transformation.getListOrEmpty("translation");
         ListTag lr = transformation.getListOrEmpty("left_rotation");
         ListTag sc = transformation.getListOrEmpty("scale");
         if (tr.size() != 3 || lr.size() != 4 || sc.size() != 3) {
            return transformation.copy();
         }

         float tx = tr.getFloatOr(0, 0f);
         float ty = tr.getFloatOr(1, 0f);
         float tz = tr.getFloatOr(2, 0f);
         Quaternionf q = new Quaternionf(lr.getFloatOr(0, 0f), lr.getFloatOr(1, 0f), lr.getFloatOr(2, 0f), lr.getFloatOr(3, 1f));
         float sx = sc.getFloatOr(0, 1f);
         Vector3f shift = new Vector3f(sx, 0f, 0f);
         q.transform(shift);

         CompoundTag out = transformation.copy();
         out.put("translation", floatList(-tx - shift.x, ty + shift.y, tz + shift.z));
         out.put("left_rotation", floatList(q.x, -q.y, -q.z, q.w));
         return out;
      }

      private static ListTag floatList(float... values) {
         ListTag list = new ListTag();
         for (float v : values) {
            list.add(FloatTag.valueOf((float)(Math.round(v * 1000.0) / 1000.0)));
         }
         return list;
      }
   }

   /**
    * @param changed  what each affected position will be
    * @param previous what those positions are now, for undo
    */
   public record Plan(Map<BlockPos, BlockState> changed, Map<BlockPos, BlockState> previous) {
   }

   public static Plan plan(WorldView world, BlockPos low, BlockPos high, BlockPos offset, boolean move) {
      return plan(world, low, high, List.of(low.offset(offset)), Transform.IDENTITY, move);
   }

   public static Plan plan(WorldView world, BlockPos low, BlockPos high, List<BlockPos> destOrigins, Transform transform, boolean move) {
      // Snapshot the source box before anything is written so overlapping copies never feed on themselves.
      Map<BlockPos, BlockState> source = new LinkedHashMap<>();
      for (BlockPos p : BlockPos.betweenClosed(low, high)) {
         source.put(p.immutable(), world.get(p));
      }

      Map<BlockPos, BlockState> target = new LinkedHashMap<>();
      if (move) {
         for (BlockPos p : source.keySet()) {
            target.put(p, Blocks.AIR.defaultBlockState());
         }
      }

      for (BlockPos destOrigin : destOrigins) {
         source.forEach((p, state) -> target.put(transform.mapPos(p, low, high, destOrigin), transform.mapState(state)));
      }

      Map<BlockPos, BlockState> changed = new LinkedHashMap<>();
      Map<BlockPos, BlockState> previous = new LinkedHashMap<>();
      target.forEach((pos, state) -> {
         BlockState now = world.get(pos);
         // Two chests can look alike and hold different things.
         if (now != state || state.hasBlockEntity()) {
            changed.put(pos, state);
            previous.put(pos, now);
         }
      });
      return new Plan(changed, previous);
   }
}
