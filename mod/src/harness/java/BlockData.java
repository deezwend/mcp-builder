import com.mcpbuilder.world.AutoConnector;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.StairsShape;
import net.minecraft.world.phys.AABB;

/**
 * What the shape compiler (mcshape/) needs to know, taken from the game: which of the eight half-size
 * cubes each stair state fills, and which materials come as full block, stairs and slab.
 *
 * <p>./gradlew harness --args=dump rewrites the file; an ordinary run checks it is still true.
 */
final class BlockData {
   static void run(boolean dump) throws IOException {
      System.out.println("shape compiler data");
      Path file = Path.of(System.getProperty("blockdata"));
      String current = json();
      if (dump) {
         Files.createDirectories(file.getParent());
         Files.writeString(file, current, StandardCharsets.UTF_8);
         System.out.println("  wrote " + file);
      }
      Harness.check("mcshape/blockdata.json matches the game",
         Files.isRegularFile(file) && Files.readString(file, StandardCharsets.UTF_8).replace("\r", "").equals(current),
         "run: ./gradlew harness --args=dump");
   }

   /** Bit i: x = i &amp; 1, z = (i &gt;&gt; 1) &amp; 1, y = (i &gt;&gt; 2) &amp; 1, each 0 for the lower half. */
   static int octants(BlockState state) {
      List<AABB> boxes = state.getShape(AutoConnector.reader(new FakeWorld(), Map.of()), BlockPos.ZERO).toAabbs();
      int mask = 0;
      for (int i = 0; i < 8; i++) {
         double x = 0.25 + 0.5 * (i & 1);
         double z = 0.25 + 0.5 * (i >> 1 & 1);
         double y = 0.25 + 0.5 * (i >> 2 & 1);
         for (AABB b : boxes) {
            if (x > b.minX && x < b.maxX && y > b.minY && y < b.maxY && z > b.minZ && z < b.maxZ) {
               mask |= 1 << i;
            }
         }
      }
      return mask;
   }

   private static String json() {
      StringBuilder out = new StringBuilder("{\n \"stairs\": {\n");
      BlockState stair = net.minecraft.world.level.block.Blocks.OAK_STAIRS.defaultBlockState();
      List<String> rows = new ArrayList<>();
      for (Direction facing : Direction.Plane.HORIZONTAL) {
         for (Half half : Half.values()) {
            for (StairsShape shape : StairsShape.values()) {
               BlockState s = stair.setValue(StairBlock.FACING, facing).setValue(StairBlock.HALF, half).setValue(StairBlock.SHAPE, shape);
               rows.add("  \"" + facing.getSerializedName() + "," + half.getSerializedName() + "," + shape.getSerializedName()
                  + "\": " + octants(s));
            }
         }
      }
      out.append(String.join(",\n", rows)).append("\n },\n \"families\": {\n");

      Map<String, List<String>> families = new TreeMap<>();
      for (var block : BuiltInRegistries.BLOCK) {
         if (!(block instanceof StairBlock)) {
            continue;
         }
         String name = BuiltInRegistries.BLOCK.getKey(block).getPath();
         String stem = name.substring(0, name.length() - "_stairs".length());
         String full = null;
         for (String candidate : new String[]{stem, stem + "s", stem + "_planks", stem + "_block"}) {
            if (exists(candidate)) {
               full = candidate;
               break;
            }
         }
         if (full == null || !exists(stem + "_slab") || !(find(stem + "_slab") instanceof SlabBlock)) {
            continue;
         }
         List<String> parts = new ArrayList<>(List.of("\"full\": \"" + full + "\""));
         for (String kind : new String[]{"stairs", "slab", "wall", "fence", "trapdoor"}) {
            if (exists(stem + "_" + kind)) {
               parts.add("\"" + kind + "\": \"" + stem + "_" + kind + "\"");
            }
         }
         families.put(stem, parts);
      }

      List<String> entries = new ArrayList<>();
      families.forEach((stem, parts) -> entries.add("  \"" + stem + "\": {" + String.join(", ", parts) + "}"));
      return out.append(String.join(",\n", entries)).append("\n }\n}\n").toString();
   }

   private static boolean exists(String path) {
      return BuiltInRegistries.BLOCK.containsKey(Identifier.parse("minecraft:" + path));
   }

   private static net.minecraft.world.level.block.Block find(String path) {
      return BuiltInRegistries.BLOCK.getValue(Identifier.parse("minecraft:" + path));
   }
}
