"""Map tiles from elevation: rendered styles and Terrarium elevation, through two caches.

A tile's elevation is read once, with a buffer wide enough for every style at
its zoom, and kept in `Storage` under its source's edition. Every style, and
the Terrarium tile, is made from that one array, so switching style never
reads the mirror again. Rendered PNGs are kept too, under the style's version
and the edition. Nothing is cached when elevation can't be read: an error
propagates and the next request tries again.

Tiles with no data at all are a fully transparent PNG for the styles. The
Terrarium tile has alpha 255 everywhere, as MapLibre expects. A gap in the
data no wider than twice the tile's buffer takes the height of the nearest
pixel with data. Further out it takes the national overview's height where
the overview has one (the selection's `fill`), and `NODATA_ELEVATION_M`
where nothing does. The overview is built from the same mirror, so in a full
mirror it adds heights only where the 1 m data can't be read. What is left is
the sea, the land beyond England, and any gap inside England that neither
holds. Sea level is right for the sea. Elsewhere it is wrong, and visibly so
in 3D terrain and DEM hillshade:

- at the Welsh and Scottish borders it makes a step, until those nations have
  elevation of their own;
- the 2022 composite has no tiles over 351 km2 of the North York Moors (SE89
  and SE99sw, about 250 m high), so every DEM tile there draws a pit at sea
  level with cliffs of 200 to 400 m at its edge, and so does any void inside
  the data wider than twice the buffer. The remedy is Defra's post-2022
  tiles, which cover the gap (`docs/sources/lidar.md`). The styles draw such
  gaps transparent, so only the DEM shows them.

A rebuilt overview changes the URL token of every tile, high zooms included,
although tiles from zoom 13 up never read it: `/meta` gives one token per style
for all zooms, and the DEM tiles at those zooms do take the overview as their
fill. So a rebuild renews the browser's and any CDN's copies of high-zoom
tiles, while their server-side keys, which carry only their source's edition,
stay valid.

A tile's cacheability and version come from one `Selection`, chosen once per
request, so a tile is never stored or sent as immutable under a build other
than the one it was drawn from.

Every key carries `ELEVATION_FORMAT`, so a change to how elevation is read
(`sources.py`, the projection lattice, the sampler) renews every tile, and a
style's `version`, so a change to a style renews its tiles. `tile_version`
folds both, with the editions, into the token the tile URLs carry.
`tests/terrain/test_versions.py` fails when pixels change and these don't.
"""

from __future__ import annotations

import hashlib
import io
import logging
import time
import zlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

from fieldclub.errors import NotFoundError
from fieldclub.storage import Storage, StorageNotFoundError
from fieldclub.terrain.grid import TILE_SIZE, Window, check_tile
from fieldclub.terrain.sources import ElevationSource
from fieldclub.terrain.styles import MAXZOOM, MINZOOM, STYLES, Style, elevation_buffer
from fieldclub.terrain.workers import Later

logger = logging.getLogger(__name__)

# What a Terrarium tile says far from any data: sea level, which is what
# most of England's no-data is. MapLibre needs a number for every pixel, and
# any other constant would put a step at the coast instead of the borders.
# It is wrong inside England's interior gaps: see the module docstring.
NODATA_ELEVATION_M = 0.0
TERRARIUM_OFFSET = 32768.0
DEM_VERSION = "2"
# Bumped when the cached elevation's layout or values change: e2 is the B-spline sampler.
ELEVATION_FORMAT = "e2"
DEM_KIND = "dem"
_EMPTY = b"empty"
_PNG_LEVEL = 6


class UnknownStyleError(NotFoundError):
    code = "unknown_style"
    message = "There's no such terrain style."


def terrarium_encode(elevation: np.ndarray) -> np.ndarray:
    """Metres to Terrarium RGB, rounded to the nearest 1/256 m. NaN becomes `NODATA_ELEVATION_M`."""
    values = np.where(np.isfinite(elevation), elevation, NODATA_ELEVATION_M).astype(np.float64)
    steps = np.clip(np.round((values + TERRARIUM_OFFSET) * 256), 0, 2**24 - 1).astype(np.uint32)
    rgb = np.stack([(steps >> 16) & 255, (steps >> 8) & 255, steps & 255], axis=-1)
    return rgb.astype(np.uint8)


def fill_near_gaps(elevation: np.ndarray, reach: int) -> np.ndarray:
    """No-data within `reach` pixels of data takes the nearest data's height. The rest stays NaN.

    Every pixel with data within `reach` of a tile pixel lies in the tile's
    buffered window when `reach` is no more than the buffer, so neighbouring
    tiles fill a shared gap alike.
    """
    gaps = ~np.isfinite(elevation)
    if not gaps.any() or gaps.all():
        return elevation
    found = distance_transform_edt(gaps, return_indices=True)
    assert isinstance(found, tuple), "distance_transform_edt returns distances and indices"
    distance, (rows, cols) = found
    filled = elevation[rows, cols]
    return np.where(gaps & (distance > reach), np.float32(np.nan), filled).astype(np.float32)


def terrarium_decode(rgb: np.ndarray) -> np.ndarray:
    rgb = rgb.astype(np.float64)
    return rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - TERRARIUM_OFFSET


def to_png(pixels: np.ndarray) -> bytes:
    """A PNG of uint8 pixels: greyscale, grey and alpha, RGB or RGBA by the last axis."""
    assert pixels.dtype == np.uint8, f"expected uint8 pixels, got {pixels.dtype}"
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, format="PNG", compress_level=_PNG_LEVEL)
    return buffer.getvalue()


def to_pixels(values: np.ndarray) -> np.ndarray:
    """Rendered values from 0 to 1 as uint8, with an alpha channel only where some pixels have no data."""
    grey = values.ndim == 2
    valid = np.isfinite(values) if grey else np.isfinite(values).all(axis=-1)
    scaled = np.round(np.nan_to_num(np.clip(values, 0, 1), nan=0.0) * 255).astype(np.uint8)
    if valid.all():
        return scaled
    alpha = np.where(valid, 255, 0).astype(np.uint8)
    channels = [scaled] if grey else [scaled[..., band] for band in range(scaled.shape[-1])]
    return np.stack([*channels, alpha], axis=-1)


@cache
def transparent_png() -> bytes:
    return to_png(np.zeros((TILE_SIZE, TILE_SIZE, 2), dtype=np.uint8))


def _encode_array(array: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    np.save(buffer, array, allow_pickle=False)
    return zlib.compress(buffer.getvalue(), 1)


def _decode_array(data: bytes) -> np.ndarray:
    return np.load(io.BytesIO(zlib.decompress(data)), allow_pickle=False)


def tile_version(kind: str, editions: Sequence[str]) -> str:
    """The token a tile URL carries: it changes whenever a tile of this kind could.

    `kind` is a style id or `DEM_KIND`. A response is immutable only for a URL
    with the current token.
    """
    version = DEM_VERSION if kind == DEM_KIND else style(kind).version
    parts = [kind, version, ELEVATION_FORMAT, *editions]
    return hashlib.sha256("/".join(parts).encode()).hexdigest()[:12]


class Steps:
    """How long each step of making one tile took, in seconds, in the order taken, and when the making
    began."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self.clock = clock
        self.began = clock()
        self.took: list[tuple[str, float]] = []

    @contextmanager
    def step(self, name: str) -> Iterator[None]:
        began = self.clock()
        try:
            yield
        finally:
            self.took.append((name, self.clock() - began))

    def tile(self, png: bytes, *, cacheable: bool, version: str) -> RenderedTile:
        """The tile these steps made or found, with how long that took in all."""
        return RenderedTile(
            png,
            cacheable=cacheable,
            version=version,
            steps=tuple(self.took),
            seconds=self.clock() - self.began,
        )


@dataclass(frozen=True)
class RenderedTile:
    png: bytes
    # False when the same URL may draw differently later, so it mustn't be cached for long.
    cacheable: bool
    # The URL token of the editions it was drawn from. Only a URL carrying it may be cached for good.
    version: str
    # How long each step of making it took this time, and the whole making, on its thread. They say
    # nothing of what the tile is.
    steps: tuple[tuple[str, float], ...] = field(default=(), compare=False)
    seconds: float = field(default=0.0, compare=False)


def style(style_id: str) -> Style:
    found = STYLES.get(style_id)
    if found is None:
        raise UnknownStyleError(f"There's no terrain style called {style_id!r}.")
    return found


def render_values(style: Style, elevation: np.ndarray, window: Window, crop: int) -> np.ndarray:
    """A style's values from 0 to 1 over a buffered window, cropped by `crop` pixels on each side."""
    assert style.buffer(window.zoom) <= crop, f"{style.id} needs a buffer of {style.buffer(window.zoom)}"
    values = style.render(elevation, window.ground_resolution(), window.zoom)
    return values[crop : values.shape[0] - crop, crop : values.shape[1] - crop]


def _dem_key(editions: str, z: int, x: int, y: int) -> str:
    return f"dem/v{DEM_VERSION}/{ELEVATION_FORMAT}/{editions}/{z}/{x}/{y}.png"


@dataclass(frozen=True)
class Selection:
    """What one request draws a tile from, chosen once so its pixels, key and version agree."""

    source: ElevationSource
    # What a Terrarium tile shows beyond the reach of `source`'s data, before sea level. None for nothing.
    fill: ElevationSource | None
    # The editions the tile URLs are versioned by, as they were when this was chosen.
    editions: tuple[str, ...]


class TileRenderer:
    def __init__(
        self,
        select: Callable[[int], Selection],
        storage: Storage,
        *,
        editions: Callable[[], Sequence[str]],
        later: Later | None = None,
    ) -> None:
        """`select(zoom)` chooses a tile's sources. `editions()` names the editions they come from now.
        `later`, when given, is handed each write to the cache, so a tile is answered before it is
        cached. Without it a tile is cached before it is answered."""
        self._select = select
        self.storage = storage
        self._editions = editions
        self._later = later

    @property
    def editions(self) -> tuple[str, ...]:
        found = tuple(self._editions())
        assert found, "a renderer draws from at least one edition"
        return found

    def version(self, kind: str) -> str:
        """The current token for tile URLs of a style or `DEM_KIND`, as `/meta` gives them."""
        return tile_version(kind, self.editions)

    def _selection(self, z: int, x: int, y: int) -> Selection:
        """The sources of a valid tile, chosen once per request."""
        check_tile(z, x, y, minzoom=MINZOOM, maxzoom=MAXZOOM)
        selection = self._select(z)
        assert selection.source.edition in selection.editions, (
            f"{selection.source.edition} isn't one of {selection.editions}"
        )
        return selection

    def _elevation(
        self, source: ElevationSource, z: int, x: int, y: int, cacheable: bool, steps: Steps
    ) -> np.ndarray | None:
        """A tile's elevation with `elevation_buffer(z)` round it, None when it has no data."""
        buffer = elevation_buffer(z)
        window = Window.tile(z, x, y, buffer)
        key = f"elevation/{ELEVATION_FORMAT}/{source.edition}/b{buffer}/{z}/{x}/{y}.npy.z"
        data = self._get(key, cacheable, steps, "elev-cache")
        if data is None:
            with steps.step("read"):
                array = source.read(window.bounds, window.width, window.height)
            assert array.shape == (window.height, window.width), f"read {array.shape} for {window}"
            empty = not np.isfinite(array).any()
            # Never changed from here: it may be packed for the cache while the tile is drawn from it.
            array.setflags(write=False)
            if cacheable:
                # A tile with no data keeps no array waiting to be written.
                packed = (lambda: _EMPTY) if empty else (lambda: _encode_array(array))
                self._put(key, packed, "application/octet-stream", steps, "elev-store")
            return None if empty else array
        if data == _EMPTY:
            return None
        with steps.step("elev-decode"):
            array = _decode_array(data)
        assert array.shape == (window.height, window.width), f"cached {array.shape} for {window}"
        return array

    def _cacheable(self, source: ElevationSource, z: int, x: int, y: int) -> bool:
        window = Window.tile(z, x, y, elevation_buffer(z))
        return source.cacheable_for(window.bounds, window.width, window.height)

    def lidar_png(self, style_id: str, z: int, x: int, y: int) -> RenderedTile:
        found = style(style_id)
        steps = Steps()
        with steps.step("select"):
            selection = self._selection(z, x, y)
            source = selection.source
            cacheable = self._cacheable(source, z, x, y)
        key = f"lidar/{found.id}/v{found.version}/{ELEVATION_FORMAT}/{source.edition}/{z}/{x}/{y}.png"
        version = tile_version(found.id, selection.editions)
        cached = self._get(key, cacheable, steps, "cache")
        if cached is not None:
            return steps.tile(cached, cacheable=True, version=version)
        png = self._render_lidar(found, source, z, x, y, cacheable, steps)
        return self._made(key, png, cacheable, version, steps)

    def _render_lidar(
        self, found: Style, source: ElevationSource, z: int, x: int, y: int, cacheable: bool, steps: Steps
    ) -> bytes:
        elevation = self._elevation(source, z, x, y, cacheable, steps)
        if elevation is None:
            return transparent_png()
        buffer = elevation_buffer(z)
        with steps.step("draw"):
            values = render_values(found, elevation, Window.tile(z, x, y, buffer), buffer)
        if not np.isfinite(values).any():
            return transparent_png()
        with steps.step("encode"):
            return to_png(to_pixels(values))

    def dem_png(self, z: int, x: int, y: int) -> RenderedTile:
        """A Terrarium tile. Its key names the fill's edition only when the fill drew some of it."""
        steps = Steps()
        with steps.step("select"):
            selection = self._selection(z, x, y)
            source, fill = selection.source, selection.fill
            cacheable = self._cacheable(source, z, x, y)
        version = tile_version(DEM_KIND, selection.editions)
        key = _dem_key(source.edition, z, x, y)
        cached = self._get(key, cacheable, steps, "cache")
        if cached is not None:
            return steps.tile(cached, cacheable=True, version=version)
        buffer = elevation_buffer(z)
        elevation = self._elevation(source, z, x, y, cacheable, steps)
        if elevation is None:
            elevation = np.full((TILE_SIZE, TILE_SIZE), np.nan, dtype=np.float32)
        else:
            with steps.step("fill"):
                elevation = fill_near_gaps(elevation, buffer)
            elevation = elevation[buffer : buffer + TILE_SIZE, buffer : buffer + TILE_SIZE]
        gaps = np.isnan(elevation)
        if fill is not None and gaps.any():
            tile = Window.tile(z, x, y)
            cacheable = cacheable and fill.cacheable_for(tile.bounds, tile.width, tile.height)
            key = _dem_key(f"{source.edition}/{fill.edition}", z, x, y)
            cached = self._get(key, cacheable, steps, "fill-cache")
            if cached is not None:
                return steps.tile(cached, cacheable=True, version=version)
            # Each filled pixel is a function of its position alone, so neighbouring tiles agree.
            with steps.step("fill-read"):
                filled = fill.read(tile.bounds, tile.width, tile.height)
            elevation = np.where(gaps, filled, elevation).astype(np.float32)
        with steps.step("encode"):
            png = to_png(terrarium_encode(elevation))
        return self._made(key, png, cacheable, version, steps)

    def _get(self, key: str, cacheable: bool, steps: Steps, step: str) -> bytes | None:
        """What the cache holds under `key`, the look timed as `step`. None when it holds nothing, and
        when nothing of this tile may be cached, which takes no look."""
        if not cacheable:
            return None
        with steps.step(step):
            try:
                return self.storage.get(key)
            except StorageNotFoundError:
                return None

    def _put(self, key: str, data: Callable[[], bytes], content_type: str, steps: Steps, step: str) -> None:
        """Cache `data()` under `key`, timed as `step`: now, or handed to `later`, when the step times
        the handing on alone."""

        def write() -> None:
            self.storage.put(key, data(), content_type)

        with steps.step(step):
            if self._later is None:
                write()
            else:
                self._later(write)

    def _made(self, key: str, png: bytes, cacheable: bool, version: str, steps: Steps) -> RenderedTile:
        """A tile just made, cached under `key` when it may be."""
        if cacheable:
            self._put(key, lambda: png, "image/png", steps, "store")
        return steps.tile(png, cacheable=cacheable, version=version)

    def render_window(self, style_id: str, window: Window) -> np.ndarray:
        """A style over any window of a zoom level's grid, with no caching. For checks and tests."""
        found = style(style_id)
        buffer = found.buffer(window.zoom)
        grown = window.grow(buffer)
        elevation = self._select(window.zoom).source.read(grown.bounds, grown.width, grown.height)
        return render_values(found, elevation, grown, buffer)
