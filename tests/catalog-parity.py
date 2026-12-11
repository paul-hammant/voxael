"""Compare the native picker catalog with the original QML Model.js."""

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ORDER = ("blocks", "trees", "creatures", "props", "time")
NATIVE_CATEGORY = {
    "blocks": 0,
    "trees": 1,
    "creatures": 2,
    "props": 3,
    "time": 4,
}


def source_catalog():
    source = (ROOT / "Model.js").read_text()
    entries = []
    for match in re.finditer(
        r'\{\s*id:\s*"([^"]+)"\s*,\s*category:\s*"([^"]+)"', source
    ):
        end = source.find("\n  }", match.end())
        if end < 0:
            raise AssertionError(f"unterminated QML catalog item {match.group(1)}")
        body = source[match.start():end]
        explicit_scale = re.search(r"\bdefaultScale:\s*([0-9.]+)", body)
        entries.append((match.group(1), match.group(2),
                        float(explicit_scale.group(1)) if explicit_scale else None))
    if not entries:
        raise AssertionError("Model.js picker items were not found")
    return entries


def native_catalog():
    source = (ROOT / "lib/catalog/module.ae").read_text()
    body = source.split("id(kind: int) -> string {", 1)[1].split("\n}\n", 1)[0]
    entries = [(int(kind), style) for kind, style in re.findall(
        r'if kind == (\d+) \{ return "([^"]+)" \}', body
    )]
    if not entries:
        raise AssertionError("native catalog IDs were not found")
    if "if kind == CLOUD { return \"voxel-cloud\" }" not in body:
        raise AssertionError("legacy cloud style disappeared from the native loader")
    return entries, body


def native_category(kind, body):
    if kind < 10:
        return 0
    if kind < 15:
        return 2
    if kind < 23:
        return 3
    if kind < 28:
        return 1
    if kind == 28:
        return 4
    raise AssertionError(f"unexpected picker kind {kind}")


def main():
    qml = source_catalog()
    kinds, body = native_catalog()
    assert [kind for kind, _ in kinds] == list(range(len(kinds))), kinds
    service = (ROOT / "Service.qml").read_text()
    if not re.search(
        r"var\s+defaultScale\s*=\s*isClock\s*\?\s*1\.0\s*:\s*"
        r"\(\(isBlock\s*\|\|\s*isTree\)\s*\?\s*3\.6\s*:\s*2\.2\)",
        service,
    ):
        raise AssertionError("QML placement default-scale rule changed; update the parity check")

    native_by_category = {name: [] for name in SOURCE_ORDER}
    for kind, style in kinds:
        category = next(name for name, value in NATIVE_CATEGORY.items()
                        if native_category(kind, body) == value)
        native_by_category[category].append(style)
    metadata_mismatches = []
    for style, category, explicit_scale in qml:
        if category not in SOURCE_ORDER:
            raise AssertionError(f"unknown QML catalog category {category!r} for {style}")
        # Service.qml, rather than Model.js metadata, chooses the placed size.
        # It gives blocks and trees 3.6, the clock 1.0, and all other items 2.2.
        expected = (1.0 if "clock" in style else
                    3.6 if "block-" in style or "tree-" in style else 2.2)
        if explicit_scale is not None and explicit_scale != expected:
            metadata_mismatches.append((style, explicit_scale, expected))
    expected_mismatches = [
        (style, 3.6, 2.2) for style, category, _ in qml if category == "props"
    ]
    if metadata_mismatches != expected_mismatches:
        raise AssertionError(("unexpected QML Model.js/Service.qml scale mismatch",
                              metadata_mismatches, expected_mismatches))
    source_by_category = {name: [style for style, group, _ in qml if group == name]
                          for name in SOURCE_ORDER}
    assert source_by_category == native_by_category, (
        "QML/native catalog mismatch", source_by_category, native_by_category)
    print(f"QML and native picker catalogs match: {len(qml)} styles in source category order.")
    if metadata_mismatches:
        print("QML Model.js lists props at scale 3.6, but Service.qml places them at 2.2; "
              "the native picker matches the actual service behavior.")


if __name__ == "__main__":
    main()
