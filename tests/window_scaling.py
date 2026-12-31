"""Check real scaler negotiation with extreme input pixel aspect ratios."""
import io
import subprocess

from dbus_next import Variant
from PIL import Image

from portal import PROFILES, compatibility_filters, window_failure, window_stream


def check(profile, width, height, ratio, path):
    info = {"source_type": Variant("u", 2)}
    if path == "direct":
        _, filters = window_stream([(51, info)], profile)
    else:
        if path == "fixed":
            info["size"] = Variant("(ii)", [width, height])
        filters = compatibility_filters(info, profile, False)[1:]
    caps = f"video/x-raw,format=BGRx,width={width},height={height},pixel-aspect-ratio={ratio}"
    result = subprocess.run(["gst-launch-1.0", "-q", "videotestsrc", "pattern=white", "num-buffers=1",
                             "!", caps, "!", "identity", *filters],
                            capture_output=True, timeout=10)
    assert result.returncode == 0, (profile, path, ratio, result.stderr)
    with Image.open(io.BytesIO(result.stdout)) as image:
        image.load()
        assert max(image.size) <= PROFILES[profile][0]
        assert abs(image.width * height - image.height * width) <= 2 * max(width, height), image.size
        # Limited-range white can be below 235. Check the whole interior for black bars.
        inner = image.crop((4, 4, image.width - 4, image.height - 4))
        assert inner.convert("L").getextrema()[0] > 200, (profile, path, ratio, image.size)


if __name__ == "__main__":
    error = b"negotiation problem: Error calculating the output scaled size - integer overflow"
    assert window_failure(error) == "scale"
    assert window_failure(b'WARNING: erroneous pipeline: no element "capssetter"') == "caps"
    for profile in PROFILES:
        for path in ("direct", "fixed", "dynamic"):
            for size, ratio in [((640, 480), "1/10000000"), ((481, 1023), "1/2147483647"),
                                ((1921, 1081), "2147483647/1"), ((801, 555), "1/1")]:
                check(profile, *size, ratio, path)
    print("36 GStreamer window scaling regressions passed")
