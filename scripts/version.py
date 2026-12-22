"""Read the shared version from the Android manifest."""
from pathlib import Path
import re
import sys
from xml.etree import ElementTree

manifest = ElementTree.parse(Path(__file__).resolve().parents[1] / "android/AndroidManifest.xml").getroot()
ns = "{http://schemas.android.com/apk/res/android}"
version = manifest.attrib[ns + "versionName"]
if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version):
    sys.exit("Expected a major.minor.patch version")
if len(sys.argv) > 1 and sys.argv[1] != "v" + version:
    sys.exit("Tag must match v" + version)
if int(manifest.attrib[ns + "versionCode"]) < 1:
    sys.exit("Invalid versionCode")
if manifest.find("application").get(ns + "debuggable", "false") != "false":
    sys.exit("Remove debuggable from the release manifest")
print(version)
