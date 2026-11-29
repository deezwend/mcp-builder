"""Shape compiler: describe a structure as solids, get Minecraft blocks.

Workflow for a real-world structure:
  1. Reference: take proportions from photos and measurements.
  2. Scale: pick blocks per metre from the smallest detail that must survive: scale_for(0.5, 1).
  3. Massing: compose geometry (mcshape.geometry) into a Model; label walls, roof, trim.
  4. Passages: list the places a player must reach; leave their space open.
  5. Compile and look: model.compile(), preview.render(model, "out.png"), model.report().
  6. Minecraft touch: window depth, trim, light, texture mixes; thin parts with post/rail/pane.
  7. Check: client.place(model.states(), origin, dry_run=True, walk={...}).
  8. Build, walk again, screenshot from the reference's angle, compare and fix.

    from mcshape import Model, geometry as g, preview
    m = Model()
    m.add(g.box(0, 0, 0, 20, 8, 12) - g.box(1, 0, 1, 19, 8, 11), "sandstone")
    m.carve(g.arch(8, 12, 0, 3, 0, 1))
    m.add(g.dome((10, 8, 6), 6, thickness=1), "waxed_oxidized_cut_copper")
    m.compile()
    preview.render(m, "temple.png")
"""
from . import client, geometry, materials, preview  # noqa: F401
from .compiler import Block, Model, stair_shape  # noqa: F401


def scale_for(smallest_detail_metres: float, blocks: float = 1.0) -> float:
    """Blocks per metre so that the smallest detail worth keeping is `blocks` blocks big."""
    return blocks / smallest_detail_metres


def size_in_blocks(metres, blocks_per_metre: float):
    """Convert real measurements, e.g. size_in_blocks((50, 30, 20), scale)."""
    return tuple(max(1, round(v * blocks_per_metre)) for v in metres)
