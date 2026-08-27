#!/usr/bin/env python3
"""Generate typed domain constants for the admin (TS) and mobile (Dart) apps.

The canonical definition lives in packages/shared/domain.json. The Django backend
reads that file directly at import time (see backend/api/core/domain.py), so only
the TypeScript and Dart mirrors need generating.

Usage:
    python3 scripts/gen_shared.py
    python3 scripts/gen_shared.py --check    # fail if generated files are stale
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "packages" / "shared" / "domain.json"
TS_OUT = ROOT / "apps" / "admin" / "src" / "domain" / "generated.ts"
DART_OUT = ROOT / "apps" / "mobile" / "lib" / "core" / "domain" / "generated.dart"

BANNER = "GENERATED FILE - do not edit. Source: packages/shared/domain.json"

# Enum groups that are plain {value,label} lists.
ENUM_KEYS = [
    "roles",
    "rideStates",
    "rideTypes",
    "verificationStates",
    "paymentStates",
    "paymentMethods",
    "subscriptionStates",
    "notificationKinds",
    "sosStates",
    "complaintStates",
    "alertChannels",
    "weekdays",
    "mapModes",
]


def _pascal(name: str) -> str:
    return name[0].upper() + name[1:]


def _singular(name: str) -> str:
    return name.removesuffix("s")


def render_ts(data: dict) -> str:
    lines = [f"// {BANNER}", f"// contract version: {data['version']}", ""]

    for key in ENUM_KEYS:
        entries = data[key]
        type_name = _pascal(_singular(key))
        union = " | ".join(f'"{e["value"]}"' for e in entries)
        lines.append(f"export type {type_name} = {union};")
        lines.append("")
        lines.append(
            f"export const {key}: ReadonlyArray<{{ value: {type_name}; label: string }}> = ["
        )
        for e in entries:
            lines.append(f'  {{ value: "{e["value"]}", label: "{e["label"]}" }},')
        lines.append("] as const;")
        lines.append("")
        lines.append(
            f"export const {key}Labels: Readonly<Record<{type_name}, string>> = {{"
        )
        for e in entries:
            lines.append(f'  {e["value"]}: "{e["label"]}",')
        lines.append("};")
        lines.append("")

    lines.append(
        "export const rideTransitions: Readonly<Record<RideState, ReadonlyArray<RideState>>> = {"
    )
    for state, nexts in data["rideTransitions"].items():
        rendered = ", ".join(f'"{n}"' for n in nexts)
        lines.append(f"  {state}: [{rendered}],")
    lines.append("};")
    lines.append("")
    lines.append(
        "export function canTransition(from: RideState, to: RideState): boolean {"
    )
    lines.append("  return rideTransitions[from].includes(to);")
    lines.append("}")
    lines.append("")
    terminal = [e["value"] for e in data["rideStates"] if e["terminal"]]
    lines.append(
        "export const terminalRideStates: ReadonlyArray<RideState> = ["
        + ", ".join(f'"{t}"' for t in terminal)
        + "];"
    )
    lines.append("")
    return "\n".join(lines)


def render_dart(data: dict) -> str:
    lines = [f"// {BANNER}", f"// contract version: {data['version']}", ""]

    for key in ENUM_KEYS:
        entries = data[key]
        class_name = _pascal(_singular(key))
        lines.append(f"enum {class_name} {{")
        for e in entries:
            const = _dart_ident(e["value"])
            lines.append(f"  {const}('{e['value']}', '{e['label']}'),")
        lines[-1] = lines[-1][:-1] + ";"
        lines.append("")
        lines.append(f"  const {class_name}(this.wire, this.label);")
        lines.append("  final String wire;")
        lines.append("  final String label;")
        lines.append("")
        lines.append(f"  static {class_name} fromWire(String value) =>")
        lines.append(f"      {class_name}.values.firstWhere((e) => e.wire == value,")
        lines.append(
            f"          orElse: () => throw ArgumentError('Unknown {class_name}: $value'));"
        )
        lines.append("}")
        lines.append("")

    lines.append("const Map<RideState, List<RideState>> rideTransitions = {")
    for state, nexts in data["rideTransitions"].items():
        rendered = ", ".join(f"RideState.{_dart_ident(n)}" for n in nexts)
        lines.append(f"  RideState.{_dart_ident(state)}: [{rendered}],")
    lines.append("};")
    lines.append("")
    lines.append("bool canTransition(RideState from, RideState to) =>")
    lines.append("    rideTransitions[from]?.contains(to) ?? false;")
    lines.append("")
    terminal = [e["value"] for e in data["rideStates"] if e["terminal"]]
    lines.append(
        "const List<RideState> terminalRideStates = ["
        + ", ".join(f"RideState.{_dart_ident(t)}" for t in terminal)
        + "];"
    )
    lines.append("")
    return "\n".join(lines)


def _dart_ident(wire: str) -> str:
    """DRIVER_ARRIVING -> driverArriving (lowerCamelCase Dart enum member)."""
    head, *rest = wire.lower().split("_")
    return head + "".join(p.capitalize() for p in rest)


def _dart_format(source: str) -> str:
    """Return `source` as `dart format` would write it, if the SDK is available.

    The formatter picks its style from the enclosing package's language version
    (pubspec `environment.sdk`), so the scratch file must live *inside*
    apps/mobile — formatting in a bare temp directory would use a newer style
    and disagree with `dart format lib`. `.dart_tool/` is gitignored and
    excluded from analysis, so nothing leaks.

    Without this, running `dart format` in apps/mobile would rewrite the
    generated file and `--check` would then call it stale on every run.
    """
    dart = shutil.which("dart")
    if dart is None:
        return source

    scratch_dir = DART_OUT.parents[2].parent / ".dart_tool" / "stcl_gen"
    scratch_dir.mkdir(parents=True, exist_ok=True)
    scratch = scratch_dir / "generated.dart"
    try:
        scratch.write_text(source)
        result = subprocess.run(
            [dart, "format", "--summary=none", str(scratch)],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,  # a formatter failure falls back to unformatted output
        )
        if result.returncode != 0:
            return source
        return scratch.read_text()
    except (OSError, subprocess.TimeoutExpired):
        return source
    finally:
        scratch.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check", action="store_true", help="verify files are up to date"
    )
    args = parser.parse_args()

    data = json.loads(CONTRACT.read_text())
    targets = {
        TS_OUT: render_ts(data),
        DART_OUT: _dart_format(render_dart(data)),
    }

    stale = []
    for path, content in targets.items():
        current = path.read_text() if path.exists() else None
        if current == content:
            continue
        if args.check:
            stale.append(path.relative_to(ROOT))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            print(f"wrote {path.relative_to(ROOT)}")

    if stale:
        for path in stale:
            print(f"STALE: {path}", file=sys.stderr)
        print("\nRun: python3 scripts/gen_shared.py", file=sys.stderr)
        return 1

    if args.check:
        print("shared domain constants are up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
