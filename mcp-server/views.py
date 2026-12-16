"""Several camera angles of one place in a single picture."""
import base64
import io
import json
import math

MODES = ("outside", "inside")


def cameras(a, b, mode: str) -> list[tuple[str, list, list]]:
    """(label, camera position, point it looks at) for a box given by two block corners."""
    lo = [min(a[i], b[i]) for i in range(3)]
    hi = [max(a[i], b[i]) + 1 for i in range(3)]
    size = [hi[i] - lo[i] for i in range(3)]
    mid = [(lo[i] + hi[i]) / 2 for i in range(3)]
    if mode == "inside":
        inset_x = min(1.5, size[0] / 4)
        inset_z = min(1.5, size[2] / 4)
        eye = lo[1] + min(2.6, max(1.2, size[1] - 0.7))
        look = [mid[0], lo[1] + min(1.2, size[1] / 2), mid[2]]
        west, east = lo[0] + inset_x, hi[0] - inset_x
        north, south = lo[2] + inset_z, hi[2] - inset_z
        return [
            ("from the north-west corner", [west, eye, north], look),
            ("from the north-east corner", [east, eye, north], look),
            ("from the south-west corner", [west, eye, south], look),
            ("from the south-east corner", [east, eye, south], look),
        ]
    # Far enough for a 70 degree field of view to hold the longest side.
    reach = max(size) * 0.95 + 5
    height = mid[1] + size[1] * 0.3 + 2
    top = hi[1] + max(size[0], size[2]) * 0.85 + 6
    return [
        ("north side", [mid[0], height, lo[2] - reach], mid),
        ("east side", [hi[0] + reach, height, mid[2]], mid),
        ("from above, north is up", [mid[0], top, mid[2] + 0.05], [mid[0], lo[1], mid[2]]),
        ("south side", [mid[0], height, hi[2] + reach], mid),
        ("west side", [lo[0] - reach, height, mid[2]], mid),
        ("south-east, diagonal", [hi[0] + reach * 0.75, height + size[1] * 0.3, hi[2] + reach * 0.75], mid),
    ]


def sheet(shots: list[tuple[str, bytes]], columns: int) -> bytes:
    """One PNG with the shots in a grid, each under its label."""
    from PIL import Image, ImageDraw

    images = [(label, Image.open(io.BytesIO(data)).convert("RGB")) for label, data in shots]
    width = max(image.width for _, image in images)
    height = max(image.height for _, image in images)
    bar, gap = 18, 4
    rows = math.ceil(len(images) / columns)
    out = Image.new("RGB", (columns * width + (columns - 1) * gap, rows * (height + bar) + (rows - 1) * gap), (24, 24, 24))
    draw = ImageDraw.Draw(out)
    for n, (label, image) in enumerate(images):
        x = (n % columns) * (width + gap)
        y = (n // columns) * (height + bar + gap)
        draw.text((x + 6, y + 3), label, fill=(235, 235, 235))
        out.paste(image, (x, y + bar))
    buffer = io.BytesIO()
    out.save(buffer, "PNG")
    return buffer.getvalue()


def take(server, args) -> dict:
    """The views tool: photograph the box from each camera and return one contact sheet."""
    a, b = server.pos_arg(args, "from"), server.pos_arg(args, "to")
    mode = str(args.get("mode") or "outside").lower()
    if mode not in MODES:
        raise server.ToolInput("mode must be outside or inside")
    width = server.int_arg(args, "tile_width", 512, 256, 960)
    wait = server.int_arg(args, "wait_ticks", 30, 5, 200)
    server.require_clean_screenshots()
    server.settle()
    shots, failed = [], []
    for n, (label, pos, look_at) in enumerate(cameras(a, b, mode)):
        payload = {"max_width": width,
                   "camera": {"pos": [round(v, 2) for v in pos], "look_at": [round(v, 2) for v in look_at],
                              # The first picture waits for chunks that were not on screen yet.
                              "wait_ticks": wait * 2 if n == 0 else wait}}
        res = server.mod_tool_raw("take_screenshot", payload, timeout=45)
        image = next((c for c in res.get("content") or [] if c.get("type") == "image" and c.get("data")), None)
        if res.get("isError") or image is None:
            text = " ".join(c.get("text", "") for c in res.get("content") or [] if c.get("type") == "text")
            failed.append(f"{label}: {text[:200] or 'no picture came back'}")
        else:
            shots.append((label, base64.b64decode(image["data"])))
    if not shots:
        raise server.ToolInput("No picture could be taken.\n" + "\n".join(failed))
    meta = {"mode": mode, "from": a, "to": b, "views": [label for label, _ in shots]}
    if failed:
        meta["failed"] = failed
    try:
        pictures = [sheet(shots, 2 if mode == "inside" else 3)]
    except ImportError:
        meta["note"] = "Pillow is not installed, so the views come as separate pictures"
        pictures = [data for _, data in shots]
    content = [{"type": "text", "text": json.dumps(meta, ensure_ascii=False)}]
    content += [{"type": "image", "mimeType": "image/png", "data": base64.b64encode(p).decode()} for p in pictures]
    return {"content": content, "isError": False}
