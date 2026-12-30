"""Raw sprite codecs. Widths are measured in bytes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    data: bytes
    width_bytes: int

    def __post_init__(self):
        if not isinstance(self.data, bytes) or not self.data or type(self.width_bytes) is not int:
            raise ValueError("expected nonempty bytes and an integer row width")
        if not 1 <= self.width_bytes <= 255 or len(self.data) % self.width_bytes:
            raise ValueError("expected whole rows of 1 to 255 bytes")


@dataclass(frozen=True)
class Bank:
    """A pixel section with byte offsets and decoded byte counts in tile order."""
    data: bytes
    offsets: tuple[int, ...]
    sizes: tuple[int, ...]
