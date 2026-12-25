package com.mcpbuilder.live;

/** Block positions from min to max, both included. */
public record Box(int minX, int minY, int minZ, int maxX, int maxY, int maxZ) {
   public Box union(Box other) {
      return other == null ? this : new Box(
         Math.min(this.minX, other.minX), Math.min(this.minY, other.minY), Math.min(this.minZ, other.minZ),
         Math.max(this.maxX, other.maxX), Math.max(this.maxY, other.maxY), Math.max(this.maxZ, other.maxZ));
   }

   public boolean overlaps(Box o) {
      return this.minX <= o.maxX && o.minX <= this.maxX && this.minY <= o.maxY && o.minY <= this.maxY
         && this.minZ <= o.maxZ && o.minZ <= this.maxZ;
   }

   public long volume() {
      return (long)(this.maxX - this.minX + 1) * (this.maxY - this.minY + 1) * (this.maxZ - this.minZ + 1);
   }
}
