"""Overlapping native-resolution tiling for inference on full photographs.

Why: resizing a whole photograph to 128 x 128 can make a thin crack sub-pixel and erase
it. Tiling keeps each tile at native resolution (tile size = model input size), so a
crack that is a few pixels wide survives. Tile scores are aggregated per class by MAX:
one defective tile is enough to flag the image for review.

Tiling does not improve accuracy by itself. It changes what the model sees. Any benefit
must be measured on labelled data before it is claimed.
"""

from __future__ import annotations

from typing import List, Tuple

from PIL import Image

DEFAULT_MAX_TILES = 256


class TilingError(ValueError):
    """Tiling would exceed the tile budget, so coverage could not be guaranteed."""


def tile_origins(length: int, tile: int, stride: int) -> List[int]:
    """Start offsets covering [0, length). Always includes the last full-size window."""
    if tile <= 0 or stride <= 0:
        raise ValueError("tile and stride must be positive")
    if length <= tile:
        return [0]
    origins = list(range(0, length - tile + 1, stride))
    if origins[-1] != length - tile:
        origins.append(length - tile)
    return origins


def tile_boxes(width: int, height: int, tile: int, stride: int) -> List[Tuple[int, int, int, int]]:
    """(left, top, right, bottom) boxes covering the whole image."""
    xs = tile_origins(width, tile, stride)
    ys = tile_origins(height, tile, stride)
    boxes = []
    for top in ys:
        for left in xs:
            boxes.append((left, top, min(left + tile, width), min(top + tile, height)))
    return boxes


def extract_tiles(
    image: Image.Image,
    tile: int,
    stride: int,
    max_tiles: int = DEFAULT_MAX_TILES,
) -> Tuple[List[Image.Image], List[Tuple[int, int, int, int]]]:
    """Native-resolution RGB tiles of size `tile`, with their boxes.

    An image smaller than the tile in either direction cannot be tiled without padding,
    so it is rejected rather than silently resized.
    """
    rgb = image.convert("RGB")
    width, height = rgb.size
    if width < tile or height < tile:
        raise TilingError(
            f"image {width}x{height} is smaller than the {tile}px tile; tiling cannot cover it"
        )
    boxes = tile_boxes(width, height, tile, stride)
    if len(boxes) > max_tiles:
        raise TilingError(
            f"{len(boxes)} tiles exceed the budget of {max_tiles}; increase the stride or the budget"
        )
    tiles = [rgb.crop(box) for box in boxes]
    return tiles, boxes
