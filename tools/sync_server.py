"""mcp-server/ is the only place to edit the MCP server. This copies it out.

    python tools/sync_server.py            # copy to the live folder and the share folder
    python tools/sync_server.py --check    # only report copies that differ

A live file that is about to be overwritten is first saved as <name>.bak.
"""
import filecmp
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "mcp-server"
LIVE = pathlib.Path.home() / "mcp-servers" / "mcpbuilder"
SHARE = ROOT / "mcpbuilder-share" / "mcp-server"


def main() -> int:
    check = "--check" in sys.argv
    files = [(p, p.name) for p in sorted(SOURCE.iterdir()) if p.is_file() and p.suffix in (".py", ".md")]
    files.append((ROOT / "mcshape" / "colors.json", "colors.json"))
    mcshape_dir = ROOT / "mcshape"
    for p in sorted(mcshape_dir.iterdir()):
        if p.is_file() and p.suffix in (".py", ".json") and p.name != "scene_pavilion.json":
            files.append((p, f"mcshape/{p.name}"))
    differing = 0
    for target in (LIVE, SHARE):
        if not target.is_dir():
            print(f"skipped, folder not found: {target}")
            continue
        for src, rel in files:
            dst = target / rel
            if dst.is_file() and filecmp.cmp(src, dst, shallow=False):
                continue
            differing += 1
            if check:
                print(f"differs: {dst}")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if target == LIVE and dst.is_file():
                shutil.copy2(dst, dst.parent / (dst.name + ".bak"))
            shutil.copy2(src, dst)
            print(f"copied:  {dst}")
    print(f"{differing} file(s) {'differ' if check else 'updated'}")
    return 1 if check and differing else 0


if __name__ == "__main__":
    sys.exit(main())
