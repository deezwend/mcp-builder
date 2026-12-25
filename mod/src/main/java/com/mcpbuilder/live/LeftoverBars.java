package com.mcpbuilder.live;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashSet;
import java.util.Set;

/**
 * Remembers on which servers our boss bar stands. A boss bar belongs to the server: it stays on everybody's screen
 * when the player leaves mid-build or the game crashes, and nobody can be told to take it away any more. The list
 * is on disk, so the next visit can do it.
 */
public final class LeftoverBars {
   private final Path file;
   private final Set<String> servers = new LinkedHashSet<>();

   public LeftoverBars(Path file) {
      this.file = file;
      try {
         if (Files.isRegularFile(file)) {
            Files.readAllLines(file).stream().filter(line -> !line.isBlank()).forEach(this.servers::add);
         }
      } catch (IOException | java.io.UncheckedIOException e) {
         // Unreadable: a bar is still replaced when the next one starts.
      }
   }

   public boolean standsOn(String server) {
      return this.servers.contains(server);
   }

   public void shown(String server) {
      if (this.servers.add(server)) {
         this.save();
      }
   }

   public void removed(String server) {
      if (this.servers.remove(server)) {
         this.save();
      }
   }

   private void save() {
      try {
         if (this.servers.isEmpty()) {
            Files.deleteIfExists(this.file);
         } else {
            Files.createDirectories(this.file.getParent());
            Files.write(this.file, this.servers);
         }
      } catch (IOException e) {
         // Only decoration depends on it.
      }
   }
}
