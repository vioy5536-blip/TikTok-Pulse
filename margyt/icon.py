"""Swapping the launcher icon without touching a resource id.

The apk already has an icon: a resource id, a file for every density, and for
Android 8 and up an adaptive icon pointing at two more. Every one of those is
a path in the zip, so the icon changes by rewriting what is at those paths --
the id, the table entry and the density it was chosen for all stay exactly as
TikTok left them.

What goes back is shaped like what was there: a PNG path gets a PNG scaled to
the size the old one was, an XML path gets a compiled vector. The resource
table is only written to when a layer turns out to be a colour rather than a
file, and then only the four bytes of the colour itself.
"""

from __future__ import annotations

from typing import List, Optional

from . import artwork, png, vector
from .apkzip import Apk
from .arsc import Arsc, Value
from .axml import Axml, TYPE_REFERENCE

COLOUR_TYPES = (0x1C, 0x1D, 0x1E, 0x1F)


class Icon:
    """Replaces every file behind an icon resource, reporting as it goes."""

    def __init__(self, apk: Apk, arsc: Arsc, master_png: bytes, raster=None):
        self.apk = apk
        self.arsc = arsc
        self.master = png.decode(master_png)
        self.log: List[str] = []
        self._scaled = {}
        # a picture default icon (a gradient and a glow are no vector): {"background", "foreground", None} -> png
        self.raster = raster
        self._written = set()

    # ------------------------------------------------------------ the sizes

    def bitmap(self, size: int) -> bytes:
        if size not in self._scaled:
            self._scaled[size] = png.encode(self.master.resized(size))
        return self._scaled[size]

    # ------------------------------------------------------------- the work

    def replace(self, res_id: int) -> None:
        for value in self.arsc.values(res_id):
            path = self.arsc.file_path(value)
            if path is None:
                self.log.append("  0x%08x: not a file, left alone" % res_id)
                continue
            self._replace_file(path, value, layer=None)

    def _replace_file(self, path: str, value: Value, layer: Optional[str]) -> None:
        if path in self._written:
            return
        if not self.apk.has(path):
            self.log.append("  %s: named by the table, missing from the apk" % path)
            return
        if path.endswith(".png"):
            self._replace_png(path, layer)
        elif path.endswith(".xml"):
            self._replace_xml(path, value, layer)
        else:
            self.log.append("  %s: not a drawable this build knows" % path)

    def _replace_png(self, path: str, layer: Optional[str]) -> None:
        width, height = png.size_of(self.apk.read(path))
        size = max(width, height)
        self.apk.replace(path, self.bitmap(size))
        self.log.append("  %s: %dx%d bitmap" % (path, size, size))

    def _replace_xml(self, path: str, value: Value, layer: Optional[str]) -> None:
        """An XML drawable: an adaptive icon to follow, or a vector to replace."""
        if layer is None:
            try:
                axml = Axml.parse(self.apk.read(path))
                root = next(
                    (axml.pool.get(n.name) for n in axml.nodes if n.kind == 0x0102), None
                )
            except Exception:
                root = None
            if root == "adaptive-icon":
                self._replace_adaptive(path, axml)
                return

        if self.raster is not None and layer in self.raster:
            self._raster_layer(path, value, layer)
            return
        paths = {
            "background": artwork.BACKGROUND,
            "foreground": artwork.GLYPH,
            None: artwork.COMBINED,
        }[layer]
        self.apk.replace(path, vector.build(artwork.VIEWPORT, paths))
        self.log.append("  %s: vector (%s)" % (path, layer or "whole icon"))

    def _raster_layer(self, path: str, value: Value, layer: Optional[str]) -> None:
        """A layer that is a picture: written beside the XML under the same name with .png, which is the same
        length, so the table's string can be overwritten where it lies; Android reads a .png path as a bitmap."""
        twin = path[:-4] + ".png"
        while self.apk.has(twin):
            twin = twin[:-5] + chr(ord(twin[-5]) % 26 + 97 if twin[-5].isalpha() else 97) + ".png"
        self.apk.add(twin, self.raster[layer])
        self.arsc.replace_string(value.data, twin)
        self._written.add(twin)
        self.log.append("  %s: picture %s (%s)" % (path, twin, layer or "whole icon"))

    def _replace_adaptive(self, path: str, axml: Axml) -> None:
        self.log.append("  %s: adaptive icon, following its layers" % path)
        foreground_ref = None
        for layer in ("background", "foreground"):
            for node in axml.elements(layer):
                attr = axml.attr(node, "drawable")
                if attr is None:
                    self.log.append("    <%s> draws something inline, left alone" % layer)
                    continue
                if attr.kind != TYPE_REFERENCE:
                    self.log.append("    <%s> is not a reference, left alone" % layer)
                    continue
                if layer == "foreground":
                    foreground_ref = attr.data
                self._replace_layer(attr.data, layer)

        # Add <monochrome android:drawable="@mipmap/ic_launcher_foreground"/>
        # so Android's themed icons use the foreground glyph instead of
        # compressing full.png into a grey square.
        if foreground_ref is not None:
            root_nodes = axml.elements("adaptive-icon")
            if root_nodes:
                mono = axml.make_element("monochrome")
                axml.set_attr_ref(mono, "drawable", foreground_ref)
                axml.close_element(mono)
                axml.insert_into(root_nodes[0], [mono])
                self.apk.replace(path, axml.build())
                self.log.append("    added <monochrome android:drawable=\"@mipmap/ic_launcher_foreground\"/>")

    def _replace_layer(self, res_id: int, layer: str) -> None:
        values = self.arsc.values(res_id)
        if not values:
            self.log.append("    <%s> 0x%08x: nothing in the table" % (layer, res_id))
            return
        for value in values:
            if value.kind in COLOUR_TYPES:
                self.arsc.set_value(value, value.kind, artwork.MINT)
                self.log.append("    <%s> a colour, repainted mint" % layer)
                continue
            path = self.arsc.file_path(value)
            if path is None:
                self.log.append("    <%s> 0x%08x: not a file" % (layer, res_id))
                continue
            self._replace_file(path, value, layer)


def replace_everywhere(apk: Apk, arsc: Arsc, manifest: Axml, master_png: bytes, raster=None) -> List[str]:
    """Redraw every icon the manifest points the launcher at."""
    from . import manifest as manifest_module

    icon = Icon(apk, arsc, master_png, raster)
    for res_id in manifest_module.icon_ids(manifest):
        icon.log.append("  icon resource 0x%08x" % res_id)
        icon.replace(res_id)
    return icon.log
