import java.lang.reflect.Constructor;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.SharedConstants;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.TagLoader;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.fml.loading.FMLLoader;
import net.neoforged.fml.loading.LoadingModList;

/**
 * Offline checks against the real Minecraft block code: ./gradlew harness
 * Only some of them: ./gradlew harness --args="live safety"
 * Starts just enough of the game (blocks and vanilla block tags), then runs the check classes.
 */
public final class Harness {
   private interface Checks {
      void run() throws Exception;
   }

   private static int passed;
   private static int failed;

   public static void main(String[] args) throws Exception {
      boot();
      List<String> wanted = List.of(args);
      Map<String, Checks> all = new LinkedHashMap<>();
      all.put("connection", ConnectionChecks::run);
      all.put("walk", WalkChecksOffline::run);
      all.put("shape", ShapeChecks::run);
      all.put("gap", GapChecks::run);
      all.put("round-two", RoundTwoChecks::run);
      all.put("stair", StairChecks::run);
      all.put("window", WindowChecks::run);
      all.put("thin", ThinChecks::run);
      all.put("safety", SafetyChecks::run);
      all.put("feature", FeatureChecks::run);
      all.put("traversal", TraversalChecks::run);
      all.put("live", LiveChecks::run);
      all.put("block-data", () -> BlockData.run(wanted.contains("dump")));
      all.put("compiler", CompilerCrossCheck::run);
      boolean some = wanted.stream().anyMatch(all::containsKey);
      for (var entry : all.entrySet()) {
         if (!some || wanted.contains(entry.getKey())) {
            long start = System.nanoTime();
            entry.getValue().run();
            System.out.println("  (" + entry.getKey() + ": " + (System.nanoTime() - start) / 1_000_000 + " ms)");
         }
      }

      System.out.println();
      System.out.println(passed + " passed, " + failed + " failed");
      System.exit(failed == 0 ? 0 : 1);
   }

   static void check(String name, boolean ok, Object detail) {
      if (ok) {
         passed++;
         System.out.println("  ok    " + name);
      } else {
         failed++;
         System.out.println("  FAIL  " + name + (detail == null ? "" : "  ->  " + detail));
      }
   }

   private static void boot() throws Exception {
      Constructor<FMLLoader> ctor = FMLLoader.class.getDeclaredConstructor(
         ClassLoader.class, String[].class, Dist.class, boolean.class, Path.class);
      ctor.setAccessible(true);
      FMLLoader loader = ctor.newInstance(Harness.class.getClassLoader(), new String[0], Dist.CLIENT, true,
         Files.createTempDirectory("mcpbuilder-harness"));
      var mods = FMLLoader.class.getDeclaredField("loadingModList");
      mods.setAccessible(true);
      mods.set(loader, LoadingModList.of(List.of(), List.of(), List.of(), List.of(), List.of(), java.util.Map.of()));
      SharedConstants.tryDetectVersion();
      Bootstrap.bootStrap();
      // Fences decide what they connect to through block tags.
      bindBlockTags();
      var fence = net.minecraft.world.level.block.Blocks.OAK_FENCE.defaultBlockState();
      if (!fence.is(net.minecraft.tags.BlockTags.FENCES)) {
         throw new IllegalStateException("block tags did not load; connection checks would be meaningless");
      }
   }

   /** Reads data/minecraft/tags/block from the game jar; normally a world loads these. */
   private static void bindBlockTags() throws Exception {
      String root = "data/minecraft/tags/block/";
      var url = Harness.class.getClassLoader().getResource(root + "fences.json");
      if (url == null) {
         throw new IllegalStateException("game data is not on the classpath");
      }
      var connection = (java.net.JarURLConnection)url.openConnection();
      connection.setUseCaches(false);
      java.util.Map<String, com.google.gson.JsonArray> raw = new java.util.HashMap<>();
      try (var jar = connection.getJarFile()) {
         for (var entry : java.util.Collections.list(jar.entries())) {
            String name = entry.getName();
            if (name.startsWith(root) && name.endsWith(".json")) {
               String json = new String(jar.getInputStream(entry).readAllBytes(), java.nio.charset.StandardCharsets.UTF_8);
               raw.put("minecraft:" + name.substring(root.length(), name.length() - 5),
                  com.google.gson.JsonParser.parseString(json).getAsJsonObject().getAsJsonArray("values"));
            }
         }
      }
      var tags = new java.util.HashMap<net.minecraft.tags.TagKey<net.minecraft.world.level.block.Block>,
         java.util.List<net.minecraft.core.Holder<net.minecraft.world.level.block.Block>>>();
      for (String name : raw.keySet()) {
         var members = new java.util.LinkedHashSet<net.minecraft.core.Holder<net.minecraft.world.level.block.Block>>();
         collect(name, raw, members);
         tags.put(net.minecraft.tags.TagKey.create(net.minecraft.core.registries.Registries.BLOCK,
            net.minecraft.resources.Identifier.parse(name)), java.util.List.copyOf(members));
      }
      BuiltInRegistries.BLOCK.prepareTagReload(new TagLoader.LoadResult<>(net.minecraft.core.registries.Registries.BLOCK, tags)).apply();
   }

   private static void collect(String tag, java.util.Map<String, com.google.gson.JsonArray> raw,
                               java.util.Set<net.minecraft.core.Holder<net.minecraft.world.level.block.Block>> out) {
      for (var value : raw.getOrDefault(tag, new com.google.gson.JsonArray())) {
         String id = value.isJsonObject() ? value.getAsJsonObject().get("id").getAsString() : value.getAsString();
         if (id.startsWith("#")) {
            collect(id.substring(1), raw, out);
         } else {
            BuiltInRegistries.BLOCK.get(net.minecraft.resources.Identifier.parse(id)).ifPresent(out::add);
         }
      }
   }
}
