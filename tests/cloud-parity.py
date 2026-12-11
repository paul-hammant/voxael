"""Compare the imported cloud's puffs, colors, and projection with QML."""

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
NUMBER = r"-?(?:\d+(?:\.\d*)?|\.\d+)"


def color(value, aliases):
    value = value.strip()
    if value in aliases:
        return aliases[value]
    value = value.strip('"').lower()
    if value.startswith("#"):
        value = value[1:]
    if value.startswith("0x"):
        value = value[2:]
    return value


def qml_puffs():
    source = (ROOT / "VoxelCloud.qml").read_text()
    compact_source = re.sub(r"\s+", "", source)
    assert "cloudBlocks.sort(function(a,b){return(a.gx+a.gz)-(b.gx+b.gz)})" in compact_source, \
        "QML cloud puff painter-order rule changed; review the native sort"
    assert "bx=cx+(b.gx-b.gz)*(s*0.8)" in compact_source, \
        "QML cloud horizontal projection changed; review the native projection"
    assert "by=cy+(b.gx+b.gz)*(sy*0.45)-b.gy*(h*0.85)" in compact_source, \
        "QML cloud vertical projection changed; review the native projection"
    body = source.split("var cloudBlocks = [", 1)[1].split("\n      ]", 1)[0]
    aliases = {
        name: value.lower()
        for name, value in re.findall(
            r'var (cTop|cLeft|cRight|cShadowTop|cShadowLeft|cShadowRight) = '
            r'"#([0-9A-Fa-f]{6})"', source
        )
    }
    expected = {"cTop", "cLeft", "cRight", "cShadowTop", "cShadowLeft", "cShadowRight"}
    if set(aliases) != expected:
        raise AssertionError(f"QML cloud base palette not found: {aliases}")
    pattern = re.compile(
        rf"\{{\s*gx:\s*({NUMBER}),\s*gy:\s*({NUMBER}),\s*gz:\s*({NUMBER}),"
        rf"\s*sz:\s*s\s*\*\s*({NUMBER}),\s*top:\s*([^,]+),"
        rf"\s*left:\s*([^,]+),\s*right:\s*([^}}]+)\}}"
    )
    puffs = []
    for row in pattern.findall(body):
        coords = tuple(float(value) for value in row[:4])
        palette = tuple(color(value, aliases) for value in row[4:])
        puffs.append((coords, palette))
    if len(puffs) != 10:
        raise AssertionError(f"expected ten QML cloud puffs, found {len(puffs)}")
    return sorted(puffs, key=lambda puff: puff[0][0] + puff[0][2])


def native_puffs():
    source = (ROOT / "lib/diorama/module.ae").read_text()
    qml_source = (ROOT / "VoxelCloud.qml").read_text()
    body = source.split("// QML sorts the puffs", 1)[1].split("\n}", 1)[0]
    pattern = re.compile(
        rf"cloud_canvas_puff\(b,\s*({NUMBER}),\s*({NUMBER}),\s*({NUMBER}),"
        rf"\s*({NUMBER}),\s*([^)]+)\)"
    )
    qml_colors = {
        name: value.lower()
        for name, value in re.findall(
            r'var (cTop|cLeft|cRight|cShadowTop|cShadowLeft|cShadowRight) = '
            r'"#([0-9A-Fa-f]{6})"', qml_source
        )
    }
    aliases = {"top": qml_colors["cTop"], "left": qml_colors["cLeft"],
               "right": qml_colors["cRight"]}
    puffs = []
    for row in pattern.findall(body):
        coords = tuple(float(value) for value in row[:4])
        palette = tuple(color(value, aliases) for value in row[4].split(","))
        if len(palette) != 3:
            raise AssertionError(("native puff face palette", row))
        puffs.append((coords, palette))
    if len(puffs) != 10:
        raise AssertionError(f"expected ten native cloud puffs, found {len(puffs)}")

    source_palette = tuple(qml_colors[name] for name in (
        "cTop", "cLeft", "cRight", "cShadowTop", "cShadowLeft", "cShadowRight"
    ))
    native_palette = re.search(
        r"cloud_shape\(batch,\s*(0x[0-9a-fA-F]+),\s*(0x[0-9a-fA-F]+),"
        r"\s*(0x[0-9a-fA-F]+),\s*(0x[0-9a-fA-F]+),"
        r"\s*(0x[0-9a-fA-F]+),\s*(0x[0-9a-fA-F]+)\)", source
    )
    if native_palette is None:
        raise AssertionError("native cloud base and shadow palettes were not found")
    assert tuple(color(value, {}) for value in native_palette.groups()) == source_palette, \
        "native cloud base or shadow palette drifted from VoxelCloud.qml"

    helper = source.split("cloud_canvas_puff(b:", 1)[1].split("\n}\n", 1)[0]
    compact = re.sub(r"\s+", "", helper)
    assert "x=cx+(gx-gz)*(s*0.8)" in compact, "native cloud horizontal projection drifted from QML"
    assert "y=cy+(gx+gz)*(sy*0.45)-gy*(s*0.85)" in compact, \
        "native cloud vertical projection drifted from QML"
    return puffs


def main():
    source = qml_puffs()
    native = native_puffs()
    assert source == native, ("QML/native cloud puff tuple mismatch", source, native)
    print("QML and native clouds match all puff tuples, painter order, face palettes, and projection formulas.")


if __name__ == "__main__":
    main()
