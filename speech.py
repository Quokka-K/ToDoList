"""Six pixel characters and editable, outlined speech-bubble typography."""
import json
import math
from pathlib import Path
import tkinter as tk

CHARACTER_ORDER = ("blue", "pink", "yellow", "green", "purple", "bunny")
CHARACTER_COUNT = len(CHARACTER_ORDER)
ROLE_COLORS = ("#39B6EE", "#F66DBA", "#E5C846", "#69C85A", "#B778E0", "#60CCBB")
ROLE_INKS = ("#157AA5", "#AB3C7D", "#887019", "#377C38", "#8050A3", "#287C70")


class CharacterSprites:
    def __init__(self, root, assets_dir):
        self.root, self.assets_dir = root, Path(assets_dir)
        self.source = None
        self.images = []

    def get(self, index):
        if not self.images:
            metadata = json.loads((self.assets_dir / "newjeans_sprites.json").read_text(encoding="utf-8"))
            self.source = tk.PhotoImage(master=self.root, file=str(self.assets_dir / metadata["image"]))
            sources = [(self.source, bounds) for bounds in metadata["bounds"]]
            for extra in metadata.get("extras", []):
                source = tk.PhotoImage(master=self.root, file=str(self.assets_dir / extra["image"]))
                sources.append((source, extra["bounds"]))
            for source, (left, top, right, bottom) in sources:
                target = metadata.get("display_size", 50)
                scale = max(1, math.ceil(max(right-left, bottom-top) / target))
                sprite = tk.PhotoImage(master=self.root)
                sprite.tk.call(str(sprite), "copy", str(source), "-from", left, top, right, bottom,
                               "-subsample", scale, scale)
                # Mirror only the cached character rendering; keep the atlas,
                # text and trail geometry intact. Tk preserves transparency.
                self.images.append(sprite.subsample(-1, 1))
            if len(self.images) != CHARACTER_COUNT:
                raise ValueError("女警主题的角色素材不完整，请保留五位角色及第六位兔子素材。")
        return self.images[index % len(self.images)]


def rounded_rectangle(canvas, left, top, right, bottom, radius=18, **kwargs):
    radius = min(radius, (right-left)/2, (bottom-top)/2)
    points = []
    for cx, cy, start in ((right-radius, top+radius, -90), (right-radius, bottom-radius, 0),
                           (left+radius, bottom-radius, 90), (left+radius, top+radius, 180)):
        for step in range(9):
            angle = math.radians(start + step*90/8)
            points.extend((cx + radius*math.cos(angle), cy + radius*math.sin(angle)))
    return canvas.create_polygon(*points, **kwargs)


def outlined_text(canvas, x, y, text, font, color, outline="#3D3046", tags="bubble_text", anchor="center"):
    for dx, dy in ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
        canvas.create_text(x+dx, y+dy, text=text, font=font, fill=outline, anchor=anchor, tags=tags)
    canvas.create_text(x, y, text=text, font=font, fill=color, anchor=anchor, tags=tags)


def pixel_rectangle(canvas, left, top, right, bottom, step=5, **kwargs):
    """A stepped outline, deliberately drawn without smoothed corners."""
    return canvas.create_polygon(left+step, top, right-step, top,
                                 right-step, top+step, right, top+step,
                                 right, bottom-step, right-step, bottom-step,
                                 right-step, bottom, left+step, bottom,
                                 left+step, bottom-step, left, bottom-step,
                                 left, top+step, left+step, top+step,
                                 smooth=False, joinstyle=tk.MITER, **kwargs)


def pixel_star(canvas, x, y, radius=6):
    """A hard-edged white cross, kept outside the text's vertical band."""
    points = (x-1, y-radius, x+1, y-radius, x+1, y-3, x+3, y-3,
              x+3, y-1, x+radius, y-1, x+radius, y+1, x+3, y+1,
              x+3, y+3, x+1, y+3, x+1, y+radius, x-1, y+radius,
              x-1, y+3, x-3, y+3, x-3, y+1, x-radius, y+1,
              x-radius, y-1, x-3, y-1, x-3, y-3, x-1, y-3)
    canvas.create_polygon(*points, fill="#FFFFFF", outline="", smooth=False,
                          tags=("speech", "trail_star"))


def game_dialog(canvas, focused=False):
    """Y2K game dialog: round silhouette built from hard pixel steps."""
    canvas.delete("note_dialog")
    width, height = canvas.winfo_width(), canvas.winfo_height()
    if width < 40 or height < 35:
        return

    def box(left, top, right, bottom, radius=12, **kwargs):
        # One stepped quarter-circle, reflected around all four corners.
        quarter = ((0, 12), (2, 12), (2, 7), (4, 7), (4, 4),
                   (7, 4), (7, 2), (12, 2), (12, 0))
        points = []
        for x, y in quarter:
            points.extend((left+round(x*radius/12), top+round(y*radius/12)))
        for x, y in reversed(quarter):
            points.extend((right-round(x*radius/12), top+round(y*radius/12)))
        for x, y in quarter:
            points.extend((right-round(x*radius/12), bottom-round(y*radius/12)))
        for x, y in reversed(quarter):
            points.extend((left+round(x*radius/12), bottom-round(y*radius/12)))
        return canvas.create_polygon(*points, smooth=False, joinstyle=tk.MITER,
                                     tags="note_dialog", **kwargs)

    box(5, 4, width-2, height-1, fill="#739BB6", outline="")
    box(2, 1, width-5, height-5, fill="#B5CAE8",
        outline="#5267A1" if focused else "#344C78", width=2)
    box(5, 4, width-8, height-8, radius=9, fill="#FFFFFF",
        outline="#98BFE1", width=1)
    canvas.create_line(15, 5, width-20, 5, fill="#F0EBFF", width=2, tags="note_dialog")
    canvas.create_line(6, 14, 6, height-18, fill="#D9F5FF", width=2, tags="note_dialog")
    # Small, static "continue" marker, below the editable text rather than
    # inside it. Clicking the frame still just focuses the sentence field.
    x, y = width-24, height-13
    canvas.create_polygon(x, y, x+10, y, x+10, y+2, x+8, y+2,
                          x+8, y+4, x+6, y+4, x+6, y+6, x+4, y+6,
                          x+4, y+4, x+2, y+4, x+2, y+2, x, y+2,
                          fill="#C76BAD", outline="", tags="note_dialog")


def character_trail(canvas, width, height, color):
    """The character stays on the left; its mirrored streak extends right."""
    points = (30, 8, width-17, 8, width-17, 12, width-7, 12,
              width-7, 20, width-2, 20, width-2, height-17,
              width-7, height-17, width-7, height-7, 21, height-7,
              21, height-13, 4, height-13, 4, height-19, 30, height-19,
              30, height-25, 12, height-25, 12, height-33, 24, height-33,
              24, height-40, 6, height-40, 6, height-46, 30, height-46)
    points = tuple(width-value if index % 2 == 0 else value
                   for index, value in enumerate(points))
    canvas.create_polygon(*points, fill=color, outline="", smooth=False,
                          tags=("speech", "character_trail"))
    for bounds in ((4, 8, 17, 13), (1, height-5, 13, height-2)):
        left, top, right, bottom = bounds
        canvas.create_rectangle(width-right, top, width-left, bottom,
                                fill=color, outline="", tags=("speech", "character_trail"))
    pixel_star(canvas, width-47, 11, 6)
    pixel_star(canvas, 27, height-9, 6)
    # A detached glint makes the streak legible even with an empty task.
    canvas.create_rectangle(width-22, 5, width-20, 7,
                            fill="#FFFFFF", outline="", tags=("speech", "trail_star"))


def speech_bubble(canvas, text, font, color, completed=False, tail=True):
    canvas.delete("speech")
    width, height = canvas.winfo_width(), canvas.winfo_height()
    if width < 20 or height < 20:
        return
    if tail:
        character_trail(canvas, width, height, color)
        left, top, right, bottom = 22, 8, width-42, height-7
        maximum = max(0, right-left)
    else:
        left, top, right, bottom = 8, 4, width-4, height-5
        pixel_rectangle(canvas, left+2, top+3, right+2, bottom+3,
                        fill="#77BFBF", outline="", tags="speech")
        pixel_rectangle(canvas, left, top, right, bottom,
                        fill="#FFFFFF", outline="#36596B", width=2, tags="speech")
        maximum = max(0, right-left-26)
    visible = text
    if font.measure(visible) > maximum:
        low, high = 0, len(text)
        while low < high:
            middle = (low+high+1)//2
            if font.measure(text[:middle] + "…") <= maximum:
                low = middle
            else:
                high = middle-1
        visible = text[:low] + "…"
    if visible:
        center_x, center_y = (left+right)/2, (top+bottom)/2
        outlined_text(canvas, center_x, center_y, visible, font,
                      "#C5D1D6" if completed else ("#FFFFFF" if tail else color),
                      outline="#526673" if completed else "#263B50", tags=("speech", "bubble_text"))
        if completed:
            span = min(font.measure(visible)+10, maximum+4)
            strike_y = center_y - max(1, font.metrics("descent")/3)
            canvas.create_line(center_x-span/2, strike_y, center_x+span/2, strike_y,
                               fill="#FFFFFF", width=5, capstyle=tk.ROUND, tags=("speech", "completed_strike"))
            canvas.create_line(center_x-span/2, strike_y, center_x+span/2, strike_y,
                               fill="#344E65", width=3, capstyle=tk.PROJECTING, tags=("speech", "completed_strike"))
