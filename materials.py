"""Cached native Tk scene layers; no third-party dependencies."""
import os
import math
import tkinter as tk


def clear_canvas_drawing(canvas):
    """Replace an icon without erasing its already-painted background."""
    for item in canvas.find_all():
        if "glitter_material" not in canvas.gettags(item):
            canvas.delete(item)


class SceneMaterial:
    def __init__(self, app, image_path):
        self.app = app
        self.image_path = image_path
        self.texture = None
        self._texture_theme = None
        self._texture_signature = None
        self._pixel_source = None
        self.layers = {}
        self._after_id = None
        # Initial mapping and re-mapping after docking must trigger a paint,
        # even if the earlier idle pass saw only hidden widgets.
        app.panel.bind("<Map>", self.schedule, add="+")
        app.panel.bind("<Configure>", self.schedule, add="+")
        app.panel._material_bound = True

    def schedule(self, _event=None):
        if self.app.theme != "newjeans":
            return
        if self._after_id is None:
            self._after_id = self.app.root.after_idle(self.refresh)

    def _add_scene_stars(self, width, height):
        # Native UI decoration over the cached scene, never an animation.
        positions = [(74, 18, 6), (width-77, 24, 5)]
        start = self.app.header.winfo_height() + self.app.title_height()
        positions.extend((7, start + index*self.app.row_height() + 35, 6)
                         for index in range(max(0, (height-start)//self.app.row_height()))
                         if start + index*self.app.row_height() + 42 < height)
        for x, y, radius in positions:
            # A subtle offset makes white visible against the pale scene.
            for dx, dy, color in ((1, 1, "#7FAAB8"), (0, 0, "#FFFFFF")):
                for x1, y1, x2, y2 in ((x-1, y-radius, x+2, y+radius+1),
                                       (x-radius, y-1, x+radius+1, y+2),
                                       (x-2, y-2, x+3, y+3)):
                    bounds = (max(0, x1+dx), max(0, y1+dy),
                              min(width, x2+dx), min(height, y2+dy))
                    if bounds[2] > bounds[0] and bounds[3] > bounds[1]:
                        self.texture.put(color, to=bounds)

    def _crop(self, widget):
        width, height = max(1, widget.winfo_width()), max(1, widget.winfo_height())
        width, height = min(width, 600), min(height, 1600)
        x = widget.winfo_rootx() - self.app.root.winfo_rootx()
        y = widget.winfo_rooty() - self.app.root.winfo_rooty()
        photo = tk.PhotoImage(master=self.app.root, width=width, height=height)
        tw, th = self.texture.width(), self.texture.height()
        dy = 0
        while dy < height:
            sy = (y + dy) % th
            h = min(height - dy, th - sy)
            dx = 0
            while dx < width:
                sx = (x + dx) % tw
                w = min(width - dx, tw - sx)
                photo.tk.call(str(photo), "copy", str(self.texture), "-from", sx, sy, sx+w, sy+h, "-to", dx, dy)
                dx += w
            dy += h
        return photo, (width, height, x, y, self._texture_signature)

    def refresh(self):
        if self._after_id is not None:
            self.app.root.after_cancel(self._after_id)
            self._after_id = None
        if self.app.theme != "newjeans":
            self.clear()
            return
        if self.app.is_collapsed or self.app._anim_after_id is not None:
            return
        width = max(1, self.app.panel.winfo_width())
        height = max(1, self.app.panel.winfo_height())
        # Anchor one scene to the display, so growing/shrinking a task list
        # reveals/hides pixels instead of rescaling the whole visible scene.
        _, top, _, bottom = self.app._work_area()
        scene_height = max(height, bottom-top)
        signature = (self.app.theme, width, scene_height)
        if self.texture is None or self._texture_signature != signature:
            image_path = self.image_path
            if not os.path.isfile(image_path):
                return
            if self._pixel_source is None:
                self._pixel_source = tk.PhotoImage(master=self.app.root, file=image_path)
            # Fit the scene using hard nearest-neighbour pixels.
            source = self._pixel_source
            sx = max(1, round(source.width() / math.ceil(width / 4)))
            sy = max(1, round(source.height() / math.ceil(scene_height / 4)))
            while math.ceil(source.width() / sx) * 4 < width:
                sx -= 1
            while math.ceil(source.height() / sy) * 4 < scene_height:
                sy -= 1
            self.texture = source.subsample(sx, sy).zoom(4, 4)
            self._add_scene_stars(width, scene_height)
            # Keep the previous painted layers visible until each replacement
            # crop is ready. Resizing must not destroy the entire scene first.
            self._texture_theme = self.app.theme
            self._texture_signature = signature
        for widget in list(self.layers):
            if not widget.winfo_exists():
                del self.layers[widget]

        def visit(widget):
            if (getattr(widget, "_is_material_layer", False) or getattr(widget, "_skip_material", False)
                    or not widget.winfo_ismapped()):
                return
            if isinstance(widget, (tk.Frame, tk.Canvas)) and widget not in (self.app.list_frame, self.app.scroll_canvas):
                if not getattr(widget, "_material_bound", False):
                    widget.bind("<Configure>", self.schedule, add="+")
                    widget._material_bound = True
                width, height = min(max(1, widget.winfo_width()), 600), min(max(1, widget.winfo_height()), 1600)
                x = widget.winfo_rootx() - self.app.root.winfo_rootx()
                y = widget.winfo_rooty() - self.app.root.winfo_rooty()
                key = (width, height, x, y, self._texture_signature)
                previous = self.layers.get(widget)
                stale_layer = previous is not None and isinstance(widget, tk.Frame) and not previous[0].winfo_exists()
                if previous is None or previous[2] != key or stale_layer or (isinstance(widget, tk.Canvas) and not widget.find_withtag("glitter_material")):
                    photo, key = self._crop(widget)
                    if isinstance(widget, tk.Canvas):
                        previous_items = widget.find_withtag("glitter_material")
                        new_item = widget.create_image(0, 0, anchor="nw", image=photo, tags="glitter_material")
                        widget.tag_lower(new_item)
                        for old_item in previous_items:
                            widget.delete(old_item)
                        layer = None
                    else:
                        layer = previous[0] if previous and previous[0].winfo_exists() else None
                        if layer is None:
                            layer = tk.Label(widget, bd=0, highlightthickness=0, anchor="nw", takefocus=False,
                                             cursor=widget.cget("cursor"))
                            layer._is_material_layer = True
                            # Blank areas retain their parent's drag and click bindings.
                            layer.bindtags(widget.bindtags())
                            layer.place(x=0, y=0, relwidth=1, relheight=1)
                        layer.configure(image=photo)
                        layer.lower()
                    self.layers[widget] = (layer, photo, key)
            for child in list(widget.winfo_children()):
                visit(child)

        visit(self.app.panel)

    def clear(self):
        if self._after_id is not None:
            self.app.root.after_cancel(self._after_id)
            self._after_id = None
        for widget, (layer, _photo, _key) in list(self.layers.items()):
            if not widget.winfo_exists():
                continue
            if layer is not None and layer.winfo_exists():
                layer.destroy()
            elif isinstance(widget, tk.Canvas):
                widget.delete("glitter_material")
        self.layers.clear()
