"""Encode rendered PDFium pixels without opening user-supplied image files."""
import png


def write_png(bitmap, stream):
    """Write while the PDFium buffer is alive, skipping any row padding."""
    if bitmap.mode not in {"L", "RGB"}:
        raise ValueError("Expected a grayscale or RGB bitmap")
    gray = bitmap.mode == "L"
    row_bytes = bitmap.width * (1 if gray else 3)
    pixels = memoryview(bitmap.buffer).cast("B")
    try:
        rows = (
            pixels[start:start + row_bytes]
            for start in range(0, bitmap.stride * bitmap.height, bitmap.stride)
        )
        png.Writer(bitmap.width, bitmap.height, greyscale=gray, bitdepth=8).write(stream, rows)
    finally:
        pixels.release()
