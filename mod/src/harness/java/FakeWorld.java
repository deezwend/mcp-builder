import com.mcpbuilder.world.CommandPlanner;
import com.mcpbuilder.world.WorldView;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;

/**
 * A map of blocks that also executes setblock and fill the way the vanilla command code does:
 * without strict the placed block is first updated from its neighbours (written properties win), and
 * afterwards every neighbour is shape-updated; with strict neither happens. Shape updates are only run for
 * connected shapes and doors.
 */
final class FakeWorld implements WorldView {
   final Map<BlockPos, BlockState> blocks = new HashMap<>();

   @Override
   public BlockState get(BlockPos pos) {
      return this.blocks.getOrDefault(pos, Blocks.AIR.defaultBlockState());
   }

   @Override
   public boolean isLoaded(BlockPos pos) {
      return pos.getY() >= -64 && pos.getY() < 320;
   }

   static CommandPlanner.Target target(String input) {
      try {
         var result = BlockStateParser.parseForBlock(BuiltInRegistries.BLOCK, input, false);
         Set<String> explicit = new HashSet<>();
         for (Property<?> p : result.properties().keySet()) {
            explicit.add(p.getName());
         }
         return new CommandPlanner.Target(result.blockState(), explicit);
      } catch (CommandSyntaxException e) {
         throw new IllegalArgumentException(input, e);
      }
   }

   static Map<BlockPos, CommandPlanner.Target> wanted(Object... posAndState) {
      Map<BlockPos, CommandPlanner.Target> map = new LinkedHashMap<>();
      for (int i = 0; i < posAndState.length; i += 2) {
         map.put((BlockPos)posAndState[i], target((String)posAndState[i + 1]));
      }
      return map;
   }

   static CommandPlanner.Options options(boolean strict) {
      CommandPlanner.Options options = new CommandPlanner.Options();
      options.strict = strict;
      return options;
   }

   /** Plans on this world, then executes the commands on it. */
   CommandPlanner.Plan build(Map<BlockPos, CommandPlanner.Target> wanted, CommandPlanner.Options options) {
      CommandPlanner.Plan plan = CommandPlanner.plan(this, wanted, options);
      this.execute(plan);
      return plan;
   }

   /** Puts blocks down exactly as written, upper door halves included: a world someone else built. */
   void world(Map<BlockPos, CommandPlanner.Target> blocks) {
      blocks.forEach((pos, target) -> this.blocks.put(pos, target.state()));
   }

   void execute(CommandPlanner.Plan plan) {
      this.run(plan.commands());
   }

   void run(java.util.List<String> commands) {
      for (String command : commands) {
         String[] words = command.split(" ");
         boolean fill = words[0].equals("fill");
         int stateAt = fill ? 7 : 4;
         boolean strict = words.length > stateAt + 1 && words[stateAt + 1].equals("strict");
         int[] n = new int[fill ? 6 : 3];
         for (int i = 0; i < n.length; i++) {
            n[i] = Integer.parseInt(words[i + 1]);
         }
         CommandPlanner.Target input = target(words[stateAt]);
         int[] end = fill ? new int[]{n[3], n[4], n[5]} : n;
         for (BlockPos pos : BlockPos.betweenClosed(n[0], n[1], n[2], end[0], end[1], end[2])) {
            this.place(pos.immutable(), input, strict);
         }
      }
   }

   void place(BlockPos pos, CommandPlanner.Target input, boolean strict) {
      BlockState state = input.state();
      if (!strict) {
         for (Direction dir : Direction.values()) {
            state = this.updated(state, pos, dir);
         }
         if (state.isAir()) {
            state = input.state();
         }
         for (Property<?> p : input.state().getProperties()) {
            if (input.explicit().contains(p.getName())) {
               state = copy(input.state(), state, p);
            }
         }
      }
      this.set(pos, state, !strict);
   }

   private BlockState updated(BlockState state, BlockPos pos, Direction dir) {
      if (!reshapes(state)) {
         return state;
      }
      var reader = com.mcpbuilder.world.AutoConnector.reader(this, Map.of());
      BlockPos next = pos.relative(dir);
      return state.updateShape(reader, com.mcpbuilder.world.AutoConnector.NOOP_TICKS, pos, dir, next, this.get(next), RandomSource.create(0L));
   }

   private static boolean reshapes(BlockState state) {
      return com.mcpbuilder.world.AutoConnector.isConnectable(state.getBlock())
         || state.getBlock() instanceof net.minecraft.world.level.block.DoorBlock;
   }

   /** Like the game, a block changed without strict passes shape updates on to the blocks beside it. */
   private void set(BlockPos pos, BlockState state, boolean shapeUpdates) {
      if (state == this.get(pos)) {
         return;
      }
      if (state.isAir()) {
         this.blocks.remove(pos);
      } else {
         this.blocks.put(pos, state);
      }
      if (!shapeUpdates) {
         return;
      }
      for (Direction dir : Direction.values()) {
         BlockPos next = pos.relative(dir);
         BlockState neighbour = this.get(next);
         if (reshapes(neighbour)) {
            this.set(next, this.updated(neighbour, next, dir.getOpposite()), true);
         }
      }
   }

   private static <T extends Comparable<T>> BlockState copy(BlockState from, BlockState to, Property<T> p) {
      return to.hasProperty(p) ? to.setValue(p, from.getValue(p)) : to;
   }
}
