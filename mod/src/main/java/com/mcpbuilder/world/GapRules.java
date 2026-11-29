package com.mcpbuilder.world;

import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.ChainBlock;
import net.minecraft.world.level.block.CraftingTableBlock;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.EndRodBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.LadderBlock;
import net.minecraft.world.level.block.LightningRodBlock;
import net.minecraft.world.level.block.MultifaceBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.VineBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.SlabType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * The visible slits that half blocks leave, found from the blocks' real shapes. For two blocks on top of
 * each other there are two ways to get one:
 *
 * <ul>
 *   <li>HOVER: the upper block rests on its floor, but the lower one ends below the top of its cell
 *       (a chest, fence or lantern on a bottom slab);</li>
 *   <li>SHORT: the lower block reaches the top of its cell or hangs from above, but the underside of the
 *       upper one starts higher (a pillar or chain under a top slab).</li>
 * </ul>
 *
 * <p>The same shapes are often meant: a top slab over a floor is a table, stacked slabs are shelves, a slab
 * roof over a room is a ceiling. So what is above and below decides: a FIX finding is a slit nobody wants
 * and a slab can close it; a WARN finding is reported and left to the designer. Anything else is silent.
 *
 * <p>The fix always makes the slab double. That closes the slit without moving any surface somebody else
 * rests on, so it cannot open a second slit.
 */
public final class GapRules {
   private static final double EPS = 1.0E-4;
   /** Smaller offsets are the normal look of chests (1/8), paths and farmland (1/16). */
   private static final double HOVER_MIN = 0.18;
   private static final double SHORT_MIN = 0.18;
   private static final Set<String> FURNITURE = Set.of(
      "minecraft:crafting_table", "minecraft:cartography_table", "minecraft:fletching_table", "minecraft:smithing_table",
      "minecraft:loom", "minecraft:bookshelf", "minecraft:note_block", "minecraft:cake", "minecraft:composter"
   );

   public enum Kind {
      HOVER, SHORT
   }

   public enum Mode {
      /** Change nothing. */
      OFF,
      /** Close slits by changing slabs of this build, including slabs this session placed earlier. */
      PLANNED,
      /** Also change slabs that were already in the world. */
      ALL;

      public static Mode parse(String name) {
         return switch (name) {
            case "off" -> OFF;
            case "planned" -> PLANNED;
            case "all" -> ALL;
            default -> throw new com.mcpbuilder.mcp.ToolException("gap_fix must be planned, all or off");
         };
      }
   }

   /** fixPos is the slab that would become double, or null when only the designer can decide. */
   public record Finding(Kind kind, boolean fixable, BlockPos lower, BlockPos upper, BlockPos fixPos, double size) {
   }

   /** One slab that was changed. */
   public record Fix(BlockPos pos, BlockState from, BlockState to, Kind kind, boolean existing) {
   }

   /** What a pass did: the slabs changed, and slits left because their slab was not ours to change. */
   public record Outcome(List<Fix> fixes, List<Finding> leftForOwner) {
   }

   private GapRules() {
   }

   /** The slit between the block at lowerPos and the block above it, or null. */
   public static Finding between(AutoConnector.VirtualLevelReader reader, BlockPos lowerPos) {
      BlockPos upperPos = lowerPos.above();
      BlockState lower = reader.getBlockState(lowerPos);
      BlockState upper = reader.getBlockState(upperPos);
      if (lower.isAir() || upper.isAir()) {
         return null;
      }

      List<AABB> below = reaching(lower, reader, lowerPos);
      List<AABB> above = shape(upper, reader, upperPos);
      if (below.isEmpty() || above.isEmpty()) {
         return null;
      }

      Finding hover = hover(reader, lowerPos, lower, below, upperPos, upper, above);
      return hover != null ? hover : tooShort(reader, lowerPos, lower, below, upperPos, upper, above);
   }

   private static Finding hover(
      AutoConnector.VirtualLevelReader reader, BlockPos lowerPos, BlockState lower, List<AABB> below,
      BlockPos upperPos, BlockState upper, List<AABB> above
   ) {
      if (!restsOnFloor(upper)) {
         return null;
      }

      double contact = -1;

      for (AABB u : above) {
         if (u.minY <= EPS) {
            for (AABB l : below) {
               if (overlaps(l, u)) {
                  contact = Math.max(contact, l.maxY);
               }
            }
         }
      }

      double size = 1.0 - contact;
      if (contact < 0 || size < HOVER_MIN) {
         return null;
      }

      boolean bottomSlab = isSlab(lower, SlabType.BOTTOM);
      boolean fullUpper = isFullCube(upper, reader, upperPos) && !isFurniture(upper);
      if (fullUpper) {
         // A free standing column starting on a slab is a pillar; a lone cube may be decoration.
         if (isColumn(reader, upperPos) && isColumn(reader, upperPos.above())) {
            return new Finding(Kind.HOVER, bottomSlab, lowerPos, upperPos, bottomSlab ? lowerPos : null, size);
         }

         return bottomSlab ? new Finding(Kind.HOVER, false, lowerPos, upperPos, null, size) : null;
      }

      if (upper.getBlock() instanceof SlabBlock || upper.getBlock() instanceof StairBlock) {
         return null; // slabs and stairs are layered on purpose
      }

      if (upper.getBlock() instanceof TrapDoorBlock) {
         return new Finding(Kind.HOVER, false, lowerPos, upperPos, null, size);
      }

      return new Finding(Kind.HOVER, bottomSlab, lowerPos, upperPos, bottomSlab ? lowerPos : null, size);
   }

   private static Finding tooShort(
      AutoConnector.VirtualLevelReader reader, BlockPos lowerPos, BlockState lower, List<AABB> below,
      BlockPos upperPos, BlockState upper, List<AABB> above
   ) {
      // Only things that serve as a ceiling can start high; hoppers or wall signs are shaped that way anyway.
      Block ceiling = upper.getBlock();
      if (!(ceiling instanceof SlabBlock || ceiling instanceof TrapDoorBlock || ceiling instanceof StairBlock)) {
         return null;
      }

      double start = Double.MAX_VALUE;

      for (AABB l : below) {
         if (l.maxY >= 1.0 - EPS) {
            for (AABB u : above) {
               if (overlaps(l, u)) {
                  start = Math.min(start, u.minY);
               }
            }
         }
      }

      if (start == Double.MAX_VALUE || start < SHORT_MIN) {
         return null;
      }

      Support support = support(reader, lowerPos, lower);
      if (support == Support.NONE) {
         return null;
      }

      boolean fixable = support == Support.CLOSE && isSlab(upper, SlabType.TOP);
      return new Finding(Kind.SHORT, fixable, lowerPos, upperPos, fixable ? upperPos : null, start);
   }

   private enum Support {
      /** Looks like it holds the ceiling up or hangs from it: a slit here is a mistake. */
      CLOSE,
      /** Might be a mistake: say so. */
      MENTION,
      /** Furniture, floors and the like under a ceiling are normal. */
      NONE
   }

   private static Support support(AutoConnector.VirtualLevelReader reader, BlockPos pos, BlockState state) {
      if (hangs(state) || isVerticalChain(state)) {
         return Support.CLOSE;
      }

      Block block = state.getBlock();
      if (block instanceof DoorBlock) {
         return Support.CLOSE;
      }

      if (isPostFamily(state)) {
         BlockPos under = pos.below();
         BlockState base = reader.getBlockState(under);
         return isPostFamily(base) || isColumn(reader, under) ? Support.CLOSE : Support.MENTION;
      }

      if (block instanceof FenceGateBlock) {
         return Support.MENTION;
      }

      if (isFullCube(state, reader, pos) && isFullCube(reader.getBlockState(pos.below()), reader, pos.below())) {
         if (isColumn(reader, pos) && isColumn(reader, pos.below())) {
            return Support.CLOSE;
         }

         // A thin wall two or more high: open on two opposite sides, continuing along the others.
         boolean northSouth = isOpen(reader, pos.north()) && isOpen(reader, pos.south());
         boolean eastWest = isOpen(reader, pos.east()) && isOpen(reader, pos.west());
         return northSouth || eastWest ? Support.MENTION : Support.NONE;
      }

      return Support.NONE;
   }

   private static boolean isPostFamily(BlockState state) {
      Block block = state.getBlock();
      return block instanceof WallBlock
         || block instanceof FenceBlock
         || block instanceof IronBarsBlock
         || isVerticalChain(state)
         || (block instanceof EndRodBlock || block instanceof LightningRodBlock)
            && state.getValue(BlockStateProperties.FACING).getAxis() == Direction.Axis.Y;
   }

   private static boolean isVerticalChain(BlockState state) {
      return state.getBlock() instanceof ChainBlock && state.getValue(BlockStateProperties.AXIS) == Direction.Axis.Y;
   }

   /** A full block with nothing solid on its four sides. */
   private static boolean isColumn(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      if (!isFullCube(reader.getBlockState(pos), reader, pos)) {
         return false;
      }

      for (Direction side : Direction.Plane.HORIZONTAL) {
         if (!isOpen(reader, pos.relative(side))) {
            return false;
         }
      }

      return true;
   }

   private static boolean isOpen(AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      return !isFullCube(reader.getBlockState(pos), reader, pos);
   }

   private static boolean isFullCube(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      return !state.isAir() && state.isCollisionShapeFullBlock(reader, pos);
   }

   /** Full cubes that are things standing somewhere rather than building material. */
   private static boolean isFurniture(BlockState state) {
      if (state.hasBlockEntity() || state.getBlock() instanceof CraftingTableBlock) {
         return true;
      }

      return FURNITURE.contains(state.typeHolder().getRegisteredName());
   }

   private static boolean isSlab(BlockState state, SlabType type) {
      return state.getBlock() instanceof SlabBlock && state.getValue(SlabBlock.TYPE) == type;
   }

   /** Hanging from the block above: lanterns, hanging signs and the like. */
   private static boolean hangs(BlockState state) {
      if (state.hasProperty(BlockStateProperties.HANGING)) {
         return state.getValue(BlockStateProperties.HANGING);
      }

      return state.getBlock() instanceof net.minecraft.world.level.block.CeilingHangingSignBlock;
   }

   /** False for things held by a wall or ceiling, and for the upper half of a two block high thing. */
   private static boolean restsOnFloor(BlockState state) {
      Block block = state.getBlock();
      if (block instanceof LadderBlock || block instanceof VineBlock || block instanceof MultifaceBlock || hangs(state)) {
         return false;
      }

      if (state.hasProperty(BlockStateProperties.DOUBLE_BLOCK_HALF)
         && state.getValue(BlockStateProperties.DOUBLE_BLOCK_HALF) == DoubleBlockHalf.UPPER) {
         return false;
      }

      String id = state.typeHolder().getRegisteredName();
      return !(id.contains("wall_torch") || id.contains("_wall_sign") || id.contains("_wall_hanging_sign")
         || id.contains("wall_banner") || id.contains("wall_head") || id.contains("wall_skull")
         || id.contains("wall_fan") || id.endsWith(":fire") || id.endsWith(":soul_fire"));
   }

   private static List<AABB> shape(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      VoxelShape shape = state.getShape(reader, pos);
      return shape.isEmpty() ? List.of() : shape.toAabbs();
   }

   /**
    * The outline, extended where what a player sees reaches higher than the outline: the chain a hanging
    * thing hangs by, and a wall that is drawn low only because nothing stands on it yet.
    */
   private static List<AABB> reaching(BlockState state, AutoConnector.VirtualLevelReader reader, BlockPos pos) {
      List<AABB> boxes = shape(state, reader, pos);
      if (hangs(state)) {
         boxes = new ArrayList<>(boxes);
         boxes.add(new AABB(0.4375, 0.5, 0.4375, 0.5625, 1.0, 0.5625));
      } else if (state.getBlock() instanceof WallBlock) {
         boxes = new ArrayList<>(boxes);
         boxes.add(new AABB(0.25, 0.0, 0.25, 0.75, 1.0, 0.75));
      }

      return boxes;
   }

   private static boolean overlaps(AABB a, AABB b) {
      return a.minX < b.maxX - EPS && a.maxX > b.minX + EPS && a.minZ < b.maxZ - EPS && a.maxZ > b.minZ + EPS;
   }

   /** Every slit that touches one of the positions, each pair once. */
   public static List<Finding> find(AutoConnector.VirtualLevelReader reader, Collection<BlockPos> positions) {
      Set<BlockPos> lowers = new LinkedHashSet<>();

      for (BlockPos pos : positions) {
         lowers.add(pos.below());
         lowers.add(pos);
      }

      List<Finding> out = new ArrayList<>();

      for (BlockPos lower : lowers) {
         Finding finding = between(reader, lower);
         if (finding != null) {
            out.add(finding);
         }
      }

      return out;
   }

   /**
    * Makes the slabs of fixable slits double inside a plan.
    *
    * @param filtered the planned blocks; changed in place, and an owned or allowed existing slab is added
    * @param ownedByUs positions this session built earlier, so a later call may still adjust them
    * @param mayReplace the build's replace filter, or null
    */
   public static Outcome apply(
      WorldView world, Map<BlockPos, CommandPlanner.Target> filtered, Mode mode, Predicate<BlockPos> ownedByUs,
      Predicate<BlockState> mayReplace
   ) {
      List<Fix> fixes = new ArrayList<>();
      Map<BlockPos, Finding> left = new LinkedHashMap<>();
      if (mode == Mode.OFF || filtered.isEmpty()) {
         return new Outcome(fixes, List.of());
      }

      Map<BlockPos, BlockState> overlay = new java.util.HashMap<>();

      for (Entry<BlockPos, CommandPlanner.Target> e : filtered.entrySet()) {
         overlay.put(e.getKey(), e.getValue().state());
      }

      AutoConnector.VirtualLevelReader reader = AutoConnector.reader(world, overlay);
      // Closing one slit can turn the block above or below into part of another; repeat until nothing changes.
      List<BlockPos> open = new ArrayList<>(filtered.keySet());

      for (int pass = 0; pass < 8 && !open.isEmpty(); pass++) {
         List<BlockPos> changed = new ArrayList<>();

         for (Finding finding : find(reader, open)) {
            if (!finding.fixable()) {
               continue;
            }

            BlockPos pos = finding.fixPos();
            BlockState current = reader.getBlockState(pos);
            if (!(current.getBlock() instanceof SlabBlock) || current.getValue(SlabBlock.TYPE) == SlabType.DOUBLE) {
               continue;
            }

            CommandPlanner.Target planned = filtered.get(pos);
            boolean existing = planned == null;
            if (existing) {
               boolean allowed = world.isLoaded(pos)
                  && (mode == Mode.ALL || ownedByUs.test(pos))
                  && (mayReplace == null || mayReplace.test(world.get(pos)));
               if (!allowed) {
                  left.put(finding.upper(), finding);
                  continue;
               }
            }

            BlockState doubled = current.setValue(SlabBlock.TYPE, SlabType.DOUBLE).setValue(SlabBlock.WATERLOGGED, false);
            Set<String> explicit = existing ? null : planned.explicit();
            CommandPlanner.Target target = new CommandPlanner.Target(doubled, explicit)
               .withProperty(SlabBlock.TYPE.getName())
               .withProperty(SlabBlock.WATERLOGGED.getName());
            filtered.put(pos, target);
            overlay.put(pos, doubled);
            fixes.add(new Fix(pos, current, doubled, finding.kind(), existing));
            changed.add(pos);
         }

         open = changed;
      }

      return new Outcome(fixes, new ArrayList<>(left.values()));
   }
}
