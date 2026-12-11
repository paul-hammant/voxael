"""Print a deterministic scene for the CPU rendering benchmark."""

import json


pieces = []
trees = ("sakura", "oak", "autumn", "pine", "birch")
props = ("fountain", "campfire", "lamp")


def place(kind, x, y, z):
    pieces.append(dict(style=f"voxel-{kind}", x=x, y=y, z=z, bottom=y,
                       size=1, rotation=0, screen=""))


for x in range(26):
    for z in range(26):
        stream = x % 13 in (9, 10, 11)
        place("block-water" if stream else "block-grass", x, 0, z)
        place("block-stone", x, -1, z)
        tree_site = (13 * x + 7 * z) % 31 == 0
        if tree_site and not stream:
            place(f"tree-{trees[(x + z) % len(trees)]}", x, 1, z)
        if not tree_site and (7 * x + 13 * z) % 47 == 0:
            place(f"prop-{props[(x + z) % len(props)]}", x, 1, z)

print(json.dumps(dict(version=2, animationLevel="high", pieces=pieces)))
