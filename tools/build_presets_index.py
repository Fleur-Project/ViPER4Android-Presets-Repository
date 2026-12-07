#!/usr/bin/env python3
"""Generate presets_index.json for ViPER4Android-Presets-Repository."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESET_DIR = ROOT / "Preset"
DDC_DIR = ROOT / "DDC"
KERNEL_DIR = ROOT / "Kernel"
OUT_FILE = ROOT / "presets_index.json"


def git_blob_sha(data: bytes) -> str:
    # Matches the GitHub Git Trees API blob SHA without spawning git per file.
    header = f"blob {len(data)}\0".encode("utf-8")
    return hashlib.sha1(header + data).hexdigest()


def strip_vdc(name: str) -> str:
    return name[:-4] if name.lower().endswith(".vdc") else name


def extract_deps(obj: dict) -> tuple[str | None, str | None]:
    ddc_name: str | None = None
    kernel_name: str | None = None

    ddc = obj.get("ddc")
    if isinstance(ddc, dict):
        if ddc.get("enable") is True:
            raw = strip_vdc(str(ddc.get("device") or "").strip())
            if raw:
                ddc_name = raw
    elif obj.get("ddcEnabled") is True:
        raw = strip_vdc(str(obj.get("ddcDevice") or "").strip())
        if raw:
            ddc_name = raw

    convolver = obj.get("convolver")
    if isinstance(convolver, dict):
        if convolver.get("enable") is True:
            raw = str(convolver.get("kernelFile") or "").strip()
            if raw:
                kernel_name = Path(raw.replace("\\", "/")).name
    elif obj.get("convolverEnabled") is True:
        raw = str(obj.get("convolverKernel") or "").strip()
        if raw:
            kernel_name = Path(raw.replace("\\", "/")).name

    return ddc_name, kernel_name


def build_index() -> dict[str, dict[str, str]]:
    index: dict[str, dict[str, str]] = {}
    for path in sorted(PRESET_DIR.glob("*.json"), key=lambda p: p.name):
        raw = path.read_bytes()
        obj = json.loads(raw.decode("utf-8"))
        entry: dict[str, str] = {"sha": git_blob_sha(raw)}

        ddc_name, kernel_name = extract_deps(obj)
        if ddc_name:
            entry["ddc"] = ddc_name
        if kernel_name:
            entry["kernel"] = kernel_name

        index[f"Preset/{path.name}"] = entry
    return index


def verify_index(
    index: dict[str, dict[str, str]],
    strict_head: bool = False,
) -> int:
    available_ddcs = {
        p.stem.lower() for p in DDC_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".vdc"
    }
    available_kernels = {
        p.name.lower()
        for p in KERNEL_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".irs", ".wav"}
    }

    missing_ddcs: list[tuple[str, str]] = []
    missing_kernels: list[tuple[str, str]] = []
    for preset_path, entry in index.items():
        ddc = entry.get("ddc")
        if ddc and ddc.lower() not in available_ddcs:
            missing_ddcs.append((preset_path, ddc))
        kernel = entry.get("kernel")
        if kernel and kernel.lower() not in available_kernels:
            missing_kernels.append((preset_path, kernel))

    git_shas: dict[str, str] = {}
    res = subprocess.run(
        ["git", "-C", str(ROOT), "ls-tree", "HEAD", "Preset/"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        for line in res.stdout.splitlines():
            meta, _, rel_path = line.partition("\t")
            parts = meta.split()
            if len(parts) == 3 and parts[1] == "blob":
                git_shas[rel_path] = parts[2]

    sha_mismatches = [
        p for p, entry in index.items() if p in git_shas and entry["sha"] != git_shas[p]
    ]

    print(
        f"Presets indexed: {len(index)} | "
        f"with DDC: {sum(1 for e in index.values() if 'ddc' in e)} | "
        f"with Kernel: {sum(1 for e in index.values() if 'kernel' in e)}"
    )
    if git_shas:
        print(f"Git HEAD blob SHA differences: {len(sha_mismatches)}")
    print(f"Missing DDC refs: {len(missing_ddcs)} | Missing Kernel refs: {len(missing_kernels)}")
    for preset_path, name in missing_ddcs[:10]:
        print(f"  [missing DDC] {preset_path} -> {name}")
    for preset_path, name in missing_kernels[:10]:
        print(f"  [missing Kernel] {preset_path} -> {name}")
    return 1 if (strict_head and sha_mismatches) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report manifest stats, git HEAD differences, and missing DDC/Kernel references.",
    )
    parser.add_argument(
        "--strict-head",
        action="store_true",
        help="Exit non-zero if any preset blob SHA differs from git HEAD.",
    )
    args = parser.parse_args()

    index = build_index()
    OUT_FILE.write_text(
        json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    if args.check:
        return verify_index(index, strict_head=args.strict_head)
    return 0


if __name__ == "__main__":
    sys.exit(main())
