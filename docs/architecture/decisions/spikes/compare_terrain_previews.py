"""Ask two deployments for terrain tiles nobody has opened, in turn, and print where each one's time went.

The measuring tool of the spike beside it,
`does-a-cold-terrain-tile-answer-faster-without-waiting-on-the-bucket.md`. Run it by hand:

    python3 compare_terrain_previews.py <base address> <new address> singles|screens

Each address is a preview, or the live site. A preview reads the live site's mirror and keeps its
tiles under its own prefix, so a tile is cold on each. A tile asked for once is cold no longer, so
change `WARM`, `SINGLE` and `SCREENS` to places nobody has opened before each use. It sends one
request a second, but for a screen, which is asked for at once as a browser would, and reads the
`Server-Timing` header. It saves no tile. Needs only Python and `curl`.
"""

import json
import math
import subprocess
import sys
import time

AGENT = "openantiquity-docs-check"
HOSTS = {"base": sys.argv[1].rstrip("/"), "new": sys.argv[2].rstrip("/")}
PART = sys.argv[3]
STYLE = "multi_shade"
# Places nobody had opened on 2026-12-20. A warm-up place first, whose numbers aren't kept.
WARM = (-1.05, 52.95, 14)
SINGLE = [
    (-1.85, 52.75, 14),
    (-0.45, 53.15, 14),
    (-2.45, 52.35, 15),
    (0.35, 51.85, 15),
    (-1.25, 51.45, 14),
    (-2.65, 54.05, 15),
    (-0.75, 50.95, 14),
    (-1.65, 53.65, 16),
]
SCREENS = [(-1.90, 52.20, 14, 4, 3), (-0.60, 52.80, 14, 4, 3)]
WRITE = "%{http_code} total %{time_total}s first-byte %{time_starttransfer}s %{size_download}B | %header{server-timing}\n"


def curl(*argv: str) -> str:
    done = subprocess.run(["curl", "-s", "-A", AGENT, *argv], capture_output=True, text=True, check=False)
    return done.stdout


def templates(host: str) -> dict[str, str]:
    meta = json.loads(curl("--max-time", "90", f"{host}/api/v1/meta"))
    views = [
        view["tiles"][0]
        for view in meta["layers"]["views"]
        if view.get("tiles") and f"/lidar/{STYLE}/" in view["tiles"][0]
    ]
    assert len(views) == 1, views
    return {STYLE: views[0], "dem": meta["layers"]["dem"]["tiles"][0]}


def tile(lng: float, lat: float, z: int) -> tuple[int, int]:
    n = 2**z
    return int((lng + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


def urls(host: str, given: dict[str, str], z: int, x: int, y: int) -> list[tuple[str, str]]:
    return [
        (
            f"{kind} {z}/{x}/{y}",
            host + path.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y)),
        )
        for kind, path in given.items()
    ]


def ask(who: str, label: str, url: str) -> None:
    said = curl("--max-time", "60", "-o", "/dev/null", "-w", WRITE, url)
    print(f"{who} {label}: {said.strip()}", flush=True)
    time.sleep(1)


def burst(who: str, pairs: list[tuple[str, str]]) -> None:
    argv = ["--max-time", "90", "--parallel", "--parallel-max", "24", "-w", f"{who} %{{url.path}}: " + WRITE]
    for _, url in pairs:
        argv += ["-o", "/dev/null", url]
    began = time.monotonic()
    print(curl(*argv).strip())
    print(f"{who} the whole screen: {time.monotonic() - began:.1f} s", flush=True)
    time.sleep(3)


GIVEN = {who: templates(host) for who, host in HOSTS.items()}
if PART == "singles":
    print("--- warm-up, not kept ---")
    for who, host in HOSTS.items():
        for label, url in urls(host, GIVEN[who], WARM[2], *tile(*WARM)):
            ask(who, label, url)
    print("--- one at a time, never opened ---")
    for n, (lng, lat, z) in enumerate(SINGLE):
        # The previews take turns to go first, so neither always meets a mirror file the other has just read.
        order = ["base", "new"] if n % 2 == 0 else ["new", "base"]
        for who in order:
            for label, url in urls(HOSTS[who], GIVEN[who], z, *tile(lng, lat, z)):
                ask(who, label, url)
if PART == "screens":
    for n, (lng, lat, z, wide, high) in enumerate(SCREENS):
        x0, y0 = tile(lng, lat, z)
        order = ["base", "new"] if n % 2 == 0 else ["new", "base"]
        for who in order:
            screen = [
                pair
                for dx in range(wide)
                for dy in range(high)
                for pair in urls(HOSTS[who], GIVEN[who], z, x0 + dx, y0 + dy)
            ]
            print(f"--- {who}: one screen at once, never opened: {len(screen)} tiles ---")
            burst(who, screen)
            print(f"--- {who}: the same screen again, cached ---")
            burst(who, screen)
