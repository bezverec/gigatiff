"""Assess the reviewed JP2 corpus; never infer lossiness from a filename.

The trusted manifest records Grok-dump component metadata and source hashes.
Pixel measurements come from the full decoded-PNG comparison harness.
"""
import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path

POLICY = "jp2-lossy-rgb1-v1"
CASES = {"full512", "full1024", "512to512", "512to128", "top4096",
         "center4096", "edge4096", "odd-full", "odd-reduced", "thin-edge"}
VARIANTS = {"new-auto", "new-grok", "new-openjpeg", "old-grok", "old-auto"}
PAIRS = {("new-grok", "new-openjpeg"), ("new-grok", "old-grok"),
         ("new-auto", "new-openjpeg"), ("new-auto", "old-auto")}


def tolerance(profile):
    if profile["format"] == "tiff":
        return 0
    wavelet, quantization = profile["qmfbid"], profile["qntsty"]
    if profile["format"] != "jp2" or not wavelet or len(wavelet) != len(quantization):
        raise ValueError("Unreviewed source profile")
    if all(v == 0 for v in wavelet) and all(v == 2 for v in quantization):
        return 1
    if all(v == 1 for v in wavelet) and all(v == 0 for v in quantization):
        return 0
    raise ValueError("Mixed or unknown component profile requires separate review")


def pixel_passes(row, limit):
    for key in ("Pixels", "MaxRgb", "MaxAlpha", "NonOpaque"):
        value = row[key]
        if isinstance(value, bool) or not isinstance(value, (float, int)):
            return False
        if not math.isfinite(value) or value < 0:
            return False
    return (row["Pixels"] > 0 and row["MaxRgb"] <= limit
            and row["MaxAlpha"] == 0 and row["NonOpaque"] == 0)


def check_keys(rows, fields, expected):
    keys = [tuple(row[field] for field in fields) for row in rows]
    if len(keys) != len(set(keys)) or set(keys) != expected:
        raise ValueError("Incomplete or duplicate comparison matrix")


def load_profiles(manifest, directory):
    directory = directory.resolve()
    profiles = {}
    for item in manifest["fixtures"]:
        name = item["id"]
        if name in profiles:
            raise ValueError("Duplicate fixture")
        file = (directory / name).resolve()
        if not file.is_relative_to(directory):
            raise ValueError("Fixture escapes its directory")
        with file.open("rb") as source:
            actual = hashlib.file_digest(source, "sha256").hexdigest()
        if actual != item["sha256"].lower():
            raise ValueError(f"Fixture hash changed: {name}")
        tolerance(item)
        profiles[name] = item
    if not profiles:
        raise ValueError("Empty corpus")
    return profiles


def assess(results, fixtures, manifest):
    profiles = load_profiles(manifest, fixtures)
    read = lambda name: json.loads((results / name).read_text(encoding="utf-8-sig"))
    variants = read("variants.json")
    check_keys(variants, ("Name",), {(v,) for v in VARIANTS})
    if any(str(v["Mercury"]) != "0" for v in variants):
        raise ValueError("Release policy requires GRK_MERCURY=0")
    downloads = read("pixel-downloads.json")
    check_keys(downloads, ("Variant", "Image", "Case"),
               set(itertools.product(VARIANTS, profiles, CASES)))
    for row in downloads:
        if row["Status"] != 200 or "hit" in (row.get("Cache") or "").lower():
            raise ValueError("Failed or cached PNG request")
        if profiles[row["Image"]]["format"] == "jp2":
            expected = {"new-grok": "grok-ffi", "old-grok": "grok-ffi",
                        "new-openjpeg": "openjpeg-ffi"}.get(row["Variant"])
            if expected and row["Backend"] != expected:
                raise ValueError("Forced decoder unexpectedly fell back")
    pixels = read("pixels.json")
    expected = {(a, b, image, case) for (a, b), image, case
                in itertools.product(PAIRS, profiles, CASES)}
    check_keys(pixels, ("Candidate", "Reference", "Image", "Case"), expected)
    failures = [r for r in pixels if not pixel_passes(r, tolerance(profiles[r["Image"]]))]
    concurrent = read("concurrent-pixels.json")
    check_keys(concurrent, ("Round", "Image", "Case"), set(itertools.product(
        range(3), profiles, {"512to128", "odd-full", "odd-reduced", "thin-edge"})))
    bad_concurrent = [r for r in concurrent if r["Status"] != 200 or not pixel_passes(r, 0)]
    return {"Policy": POLICY, "Passed": not failures and not bad_concurrent,
            "Mercury": "0", "PngRequests": len(downloads),
            "RgbaComparisons": len(pixels), "ConcurrentPng": len(concurrent),
            "OriginalHarnessFailures": sum(not r["Passed"] for r in pixels),
            "RgbaFailures": len(failures), "ConcurrentFailures": len(bad_concurrent),
            "Failures": failures, "SourceProfiles": list(profiles.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parents[1]
                        / "docs/benchmarks/2026-12-09-fixtures.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = assess(args.results, args.fixtures,
                    json.loads(args.manifest.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{POLICY}: passed={report['Passed']}, failures={report['RgbaFailures']}, "
          f"concurrent_failures={report['ConcurrentFailures']}")
    return 0 if report["Passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
