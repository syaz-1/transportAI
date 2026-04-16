from __future__ import annotations

import html
import math
import os
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


ROOT = Path(__file__).resolve().parent
DRAWIO_PATH = ROOT / "transportai-architecture.drawio"
PNG_PATH = ROOT / "transportai-architecture.png"

CANVAS_WIDTH = 2200
CANVAS_HEIGHT = 1400


@dataclass(frozen=True)
class Box:
    key: str
    x: int
    y: int
    w: int
    h: int
    fill: str
    stroke: str
    title: str
    body: tuple[str, ...] = ()
    round_radius: int = 28
    stroke_width: int = 3
    title_size: int = 22
    body_size: int = 14
    title_color: str = "#1f2937"
    body_color: str = "#4b5563"
    layout: str = "center"


@dataclass(frozen=True)
class Arrow:
    source: str
    target: str
    label: str
    color: str = "#5b6472"
    dashed: bool = False
    source_anchor: str = "right"
    target_anchor: str = "left"
    bend_x: Optional[int] = None
    bend_y: Optional[int] = None


BOXES = [
    Box(
        key="local",
        x=40,
        y=40,
        w=560,
        h=560,
        fill="#fce3bb",
        stroke="#d99b3d",
        title="Local Machine",
        body=("Browser access and optional ops workstation",),
        layout="top",
        title_size=26,
    ),
    Box(
        key="browser",
        x=90,
        y=150,
        w=460,
        h=140,
        fill="#d5e8ff",
        stroke="#6c9fe5",
        title="Browser",
        body=("React chat UI and dashboard", "Open app on port 5173"),
        title_color="#0b63ce",
        body_color="#0b63ce",
    ),
    Box(
        key="terminal",
        x=90,
        y=330,
        w=210,
        h=180,
        fill="#dfeaf4",
        stroke="#7a9bb5",
        title="Terminal",
        body=("SSH session", "restart scripts", "health checks and logs"),
        title_color="#0b63ce",
        body_color="#0b63ce",
    ),
    Box(
        key="vscode",
        x=340,
        y=330,
        w=210,
        h=180,
        fill="#dfeaf4",
        stroke="#7a9bb5",
        title="VS Code",
        body=("Optional Remote-SSH", "frontend / backend edits", "doc and config updates"),
        title_color="#0b63ce",
        body_color="#0b63ce",
    ),
    Box(
        key="vm",
        x=720,
        y=30,
        w=840,
        h=1320,
        fill="#f7f7f7",
        stroke="#ea8f1e",
        title="OCI Linux VM",
        body=("Oracle Linux VM running TransitGPT Malaysia",),
        layout="top",
        title_size=28,
    ),
    Box(
        key="frontend_section",
        x=790,
        y=150,
        w=700,
        h=240,
        fill="#dbeaf9",
        stroke="#6c9fe5",
        title="Web Frontend",
        body=("React + Vite session-aware UI",),
        layout="top",
        title_color="#0b63ce",
        body_color="#0b63ce",
    ),
    Box(
        key="react_card",
        x=840,
        y=235,
        w=260,
        h=120,
        fill="#ffffff",
        stroke="#6c9fe5",
        title="React + Vite",
        body=("port 5173", "Chat page + dashboard"),
        title_color="#0b63ce",
        body_color="#0b63ce",
    ),
    Box(
        key="ui_card",
        x=1130,
        y=235,
        w=310,
        h=120,
        fill="#ffffff",
        stroke="#6c9fe5",
        title="UI Components",
        body=("ChatPanel, Dashboard, Charts", "Insights, KPI cards, suggestion chips"),
        title_color="#0b63ce",
        body_color="#0b63ce",
    ),
    Box(
        key="backend_section",
        x=790,
        y=430,
        w=700,
        h=440,
        fill="#f8d9d9",
        stroke="#dd6c6c",
        title="Backend API",
        body=("FastAPI + session-aware transport analytics",),
        layout="top",
        title_color="#92400e",
        body_color="#92400e",
    ),
    Box(
        key="routes_card",
        x=830,
        y=530,
        w=190,
        h=150,
        fill="#ffffff",
        stroke="#dd6c6c",
        title="Routes",
        body=("GET /health", "POST /chat", "POST /ingest"),
        title_color="#b54747",
        body_color="#b54747",
    ),
    Box(
        key="services_card",
        x=1040,
        y=515,
        w=230,
        h=180,
        fill="#ffffff",
        stroke="#dd6c6c",
        title="Analytics Services",
        body=(
            "llm_service",
            "relationship_service",
            "insight_service",
            "session memory",
        ),
        title_color="#b54747",
        body_color="#b54747",
    ),
    Box(
        key="dbaccess_card",
        x=1290,
        y=530,
        w=160,
        h=150,
        fill="#ffffff",
        stroke="#dd6c6c",
        title="Data Access",
        body=("sql_service", "python-oracledb pool", "wallet-aware connection"),
        title_color="#b54747",
        body_color="#b54747",
    ),
    Box(
        key="etl_section",
        x=790,
        y=910,
        w=700,
        h=260,
        fill="#deefd7",
        stroke="#78b970",
        title="Data Load and Ops",
        body=("Python ETL, loaders, config, and test scripts",),
        layout="top",
        title_color="#6b4300",
        body_color="#6b4300",
    ),
    Box(
        key="etl_card",
        x=840,
        y=1010,
        w=270,
        h=130,
        fill="#ffffff",
        stroke="#78b970",
        title="ETL / Loaders",
        body=("fetch Data.gov.my", "normalize rows", "batch MERGE upsert"),
        title_color="#b54747",
        body_color="#b54747",
    ),
    Box(
        key="ops_card",
        x=1140,
        y=1010,
        w=300,
        h=130,
        fill="#ffffff",
        stroke="#78b970",
        title="Config / Scripts",
        body=("backend/.env", "start_backend_9000.sh", "test_*_chat.sh"),
        title_color="#b54747",
        body_color="#b54747",
    ),
    Box(
        key="datagov",
        x=1650,
        y=120,
        w=500,
        h=180,
        fill="#d5e8ff",
        stroke="#6c9fe5",
        title="Data.gov.my Sources",
        body=("ridership_headline", "Rapid Rail daily OD", "service and context datasets"),
        title_color="#0b63ce",
        body_color="#0b63ce",
    ),
    Box(
        key="genai",
        x=1650,
        y=390,
        w=500,
        h=170,
        fill="#eadcf7",
        stroke="#9566c9",
        title="OCI GenAI (Optional)",
        body=("SQL + answer generation", "LLM_PROVIDER=oci_genai", "rules fallback supported"),
        title_color="#6a4c93",
        body_color="#6a4c93",
    ),
    Box(
        key="adb",
        x=1650,
        y=980,
        w=500,
        h=220,
        fill="#f8d9d9",
        stroke="#dd6c6c",
        title="Oracle Autonomous Database 26ai",
        body=(
            "RIDERSHIP",
            "RIDERSHIP_RAPIDRAIL_OD",
            "python-oracledb + wallet mTLS",
            "hkt202602_high",
        ),
        title_color="#b54747",
        body_color="#b54747",
    ),
]

ARROWS = [
    Arrow("browser", "frontend_section", "HTTP :5173"),
    Arrow("terminal", "vm", "SSH / logs / restart", dashed=True),
    Arrow("vscode", "vm", "Remote-SSH edits", dashed=True),
    Arrow("frontend_section", "backend_section", "POST /chat + dashboard JSON", source_anchor="bottom", target_anchor="top"),
    Arrow("backend_section", "adb", "SELECT + MERGE via python-oracledb"),
    Arrow("backend_section", "genai", "optional LLM calls", dashed=True),
    Arrow("etl_section", "datagov", "CSV / JSON fetch"),
    Arrow("etl_section", "adb", "batch MERGE / upsert"),
]


def hex_to_rgba(value: str) -> tuple[int, int, int, int]:
    text = value.lstrip("#")
    if len(text) == 6:
        return tuple(int(text[i:i + 2], 16) for i in range(0, 6, 2)) + (255,)
    if len(text) == 8:
        return tuple(int(text[i:i + 2], 16) for i in range(0, 8, 2))
    raise ValueError(f"Unsupported color: {value}")


def blend_pixel(dst: tuple[int, int, int, int], src: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    sa = src[3] / 255.0
    da = dst[3] / 255.0
    out_a = sa + da * (1.0 - sa)
    if out_a <= 0:
        return (0, 0, 0, 0)
    out = []
    for idx in range(3):
        value = ((src[idx] * sa) + (dst[idx] * da * (1.0 - sa))) / out_a
        out.append(int(round(value)))
    out.append(int(round(out_a * 255)))
    return tuple(out)


class Canvas:
    def __init__(self, width: int, height: int, background: str = "#ffffff") -> None:
        self.width = width
        self.height = height
        base = hex_to_rgba(background)
        self.pixels = bytearray(base * (width * height))

    def _offset(self, x: int, y: int) -> int:
        return (y * self.width + x) * 4

    def get_pixel(self, x: int, y: int) -> tuple[int, int, int, int]:
        offset = self._offset(x, y)
        return tuple(self.pixels[offset: offset + 4])  # type: ignore[return-value]

    def set_pixel(self, x: int, y: int, color: tuple[int, int, int, int]) -> None:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return
        offset = self._offset(x, y)
        blended = blend_pixel(self.get_pixel(x, y), color)
        self.pixels[offset: offset + 4] = bytes(blended)

    def fill_rounded_rect(self, x: int, y: int, w: int, h: int, radius: int, color: str) -> None:
        rgba = hex_to_rgba(color)
        radius = max(0, min(radius, w // 2, h // 2))
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if self._inside_rounded_rect(xx, yy, x, y, w, h, radius):
                    self.set_pixel(xx, yy, rgba)

    @staticmethod
    def _inside_rounded_rect(px: int, py: int, x: int, y: int, w: int, h: int, radius: int) -> bool:
        if radius <= 0:
            return x <= px < x + w and y <= py < y + h
        inner_left = x + radius
        inner_right = x + w - radius
        inner_top = y + radius
        inner_bottom = y + h - radius
        if inner_left <= px < inner_right or inner_top <= py < inner_bottom:
            return x <= px < x + w and y <= py < y + h

        corners = [
            (inner_left, inner_top),
            (inner_right - 1, inner_top),
            (inner_left, inner_bottom - 1),
            (inner_right - 1, inner_bottom - 1),
        ]
        for cx, cy in corners:
            if (px - cx) ** 2 + (py - cy) ** 2 <= radius ** 2:
                return True
        return False

    def draw_box(self, box: Box) -> None:
        self.fill_rounded_rect(box.x, box.y, box.w, box.h, box.round_radius, box.stroke)
        inner_x = box.x + box.stroke_width
        inner_y = box.y + box.stroke_width
        inner_w = box.w - box.stroke_width * 2
        inner_h = box.h - box.stroke_width * 2
        self.fill_rounded_rect(
            inner_x,
            inner_y,
            inner_w,
            inner_h,
            max(0, box.round_radius - box.stroke_width),
            box.fill,
        )

    def draw_line(self, x1: int, y1: int, x2: int, y2: int, color: str, width: int = 4, dashed: bool = False) -> None:
        rgba = hex_to_rgba(color)
        steps = max(abs(x2 - x1), abs(y2 - y1), 1)
        dash_on = 12
        dash_off = 8
        for step in range(steps + 1):
            if dashed:
                cycle = dash_on + dash_off
                if step % cycle >= dash_on:
                    continue
            t = step / steps
            xx = int(round(x1 + (x2 - x1) * t))
            yy = int(round(y1 + (y2 - y1) * t))
            self._draw_disc(xx, yy, width // 2, rgba)

    def _draw_disc(self, cx: int, cy: int, radius: int, rgba: tuple[int, int, int, int]) -> None:
        for yy in range(cy - radius, cy + radius + 1):
            for xx in range(cx - radius, cx + radius + 1):
                if (xx - cx) ** 2 + (yy - cy) ** 2 <= radius ** 2:
                    self.set_pixel(xx, yy, rgba)

    def draw_arrow(self, x1: int, y1: int, x2: int, y2: int, color: str, dashed: bool = False) -> None:
        self.draw_line(x1, y1, x2, y2, color=color, width=4, dashed=dashed)
        angle = math.atan2(y2 - y1, x2 - x1)
        head = 18
        wing = math.pi / 7
        left_x = int(round(x2 - head * math.cos(angle - wing)))
        left_y = int(round(y2 - head * math.sin(angle - wing)))
        right_x = int(round(x2 - head * math.cos(angle + wing)))
        right_y = int(round(y2 - head * math.sin(angle + wing)))
        self.draw_line(x2, y2, left_x, left_y, color=color, width=4, dashed=False)
        self.draw_line(x2, y2, right_x, right_y, color=color, width=4, dashed=False)

    def composite(self, image: "RGBAImage", x: int, y: int) -> None:
        for yy in range(image.height):
            for xx in range(image.width):
                offset = (yy * image.width + xx) * 4
                pixel = tuple(image.pixels[offset: offset + 4])  # type: ignore[assignment]
                if pixel[3]:
                    self.set_pixel(x + xx, y + yy, pixel)

    def save_png(self, path: Path) -> None:
        rows = []
        for y in range(self.height):
            start = y * self.width * 4
            end = start + self.width * 4
            rows.append(b"\x00" + bytes(self.pixels[start:end]))
        raw = b"".join(rows)
        compressed = zlib.compress(raw, level=9)

        def chunk(tag: bytes, payload: bytes) -> bytes:
            return (
                struct.pack(">I", len(payload))
                + tag
                + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
            )

        ihdr = struct.pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0)
        data = b"".join(
            [
                b"\x89PNG\r\n\x1a\n",
                chunk(b"IHDR", ihdr),
                chunk(b"IDAT", compressed),
                chunk(b"IEND", b""),
            ]
        )
        path.write_bytes(data)


@dataclass
class RGBAImage:
    width: int
    height: int
    pixels: bytes

    def crop_transparent(self) -> "RGBAImage":
        min_x = self.width
        min_y = self.height
        max_x = -1
        max_y = -1
        for y in range(self.height):
            for x in range(self.width):
                offset = (y * self.width + x) * 4
                if self.pixels[offset + 3]:
                    min_x = min(min_x, x)
                    min_y = min(min_y, y)
                    max_x = max(max_x, x)
                    max_y = max(max_y, y)
        if max_x < min_x or max_y < min_y:
            return self
        new_w = max_x - min_x + 1
        new_h = max_y - min_y + 1
        out = bytearray(new_w * new_h * 4)
        for y in range(new_h):
            for x in range(new_w):
                src_offset = ((min_y + y) * self.width + (min_x + x)) * 4
                dst_offset = (y * new_w + x) * 4
                out[dst_offset: dst_offset + 4] = self.pixels[src_offset: src_offset + 4]
        return RGBAImage(new_w, new_h, bytes(out))


def decode_png(path: Path) -> RGBAImage:
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a PNG file")

    offset = 8
    width = height = None
    bit_depth = color_type = None
    idat_parts: list[bytes] = []
    while offset < len(raw):
        length = struct.unpack(">I", raw[offset: offset + 4])[0]
        tag = raw[offset + 4: offset + 8]
        payload = raw[offset + 8: offset + 8 + length]
        offset += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", payload)
            if interlace != 0:
                raise ValueError("Interlaced PNG is not supported")
            if bit_depth != 8 or color_type not in {2, 6}:
                raise ValueError("Unsupported PNG format")
        elif tag == b"IDAT":
            idat_parts.append(payload)
        elif tag == b"IEND":
            break

    if width is None or height is None or color_type is None:
        raise ValueError("Invalid PNG")

    decompressed = zlib.decompress(b"".join(idat_parts))
    channels = 4 if color_type == 6 else 3
    bytes_per_pixel = channels
    stride = width * channels
    pixels = bytearray(width * height * 4)
    scanline_len = stride + 1
    prev_line = bytearray(stride)

    for row in range(height):
        line = bytearray(decompressed[row * scanline_len + 1: (row + 1) * scanline_len])
        filter_type = decompressed[row * scanline_len]
        if filter_type == 1:
            for i in range(stride):
                left = line[i - bytes_per_pixel] if i >= bytes_per_pixel else 0
                line[i] = (line[i] + left) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                line[i] = (line[i] + prev_line[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = line[i - bytes_per_pixel] if i >= bytes_per_pixel else 0
                up = prev_line[i]
                line[i] = (line[i] + ((left + up) // 2)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                a = line[i - bytes_per_pixel] if i >= bytes_per_pixel else 0
                b = prev_line[i]
                c = prev_line[i - bytes_per_pixel] if i >= bytes_per_pixel else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        elif filter_type != 0:
            raise ValueError(f"Unsupported PNG filter: {filter_type}")

        for x in range(width):
            src_offset = x * channels
            dst_offset = (row * width + x) * 4
            if channels == 4:
                pixels[dst_offset: dst_offset + 4] = line[src_offset: src_offset + 4]
            else:
                pixels[dst_offset: dst_offset + 3] = line[src_offset: src_offset + 3]
                pixels[dst_offset + 3] = 255
        prev_line = line

    return RGBAImage(width, height, bytes(pixels))


TEXT_CACHE: dict[tuple[str, int, str], RGBAImage] = {}


def render_text(markup: str, width: int, align: str = "center") -> RGBAImage:
    cache_key = (markup, width, align)
    cached = TEXT_CACHE.get(cache_key)
    if cached is not None:
        return cached

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
        output_path = Path(handle.name)

    try:
        subprocess.run(
            [
                "pango-view",
                "-q",
                "--no-display",
                "--background=transparent",
                "--pixels",
                "--markup",
                f"--align={align}",
                "--font=DejaVu Sans 14",
                f"--width={max(40, width)}",
                "--margin=0",
                "-o",
                str(output_path),
                "-t",
                markup,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        image = decode_png(output_path).crop_transparent()
        TEXT_CACHE[cache_key] = image
        return image
    finally:
        if output_path.exists():
            output_path.unlink()


def make_markup(box: Box) -> str:
    title = html.escape(box.title)
    body = "\n".join(html.escape(line) for line in box.body)
    parts = [
        f"<span font_desc='DejaVu Sans Bold {box.title_size}' foreground='{box.title_color}'>{title}</span>",
    ]
    if body:
        parts.append(
            f"<span font_desc='DejaVu Sans {box.body_size}' foreground='{box.body_color}'>{body}</span>"
        )
    return "\n".join(parts)


def label_markup(text: str, color: str = "#5b6472", size: int = 14) -> str:
    safe = html.escape(text)
    return f"<span font_desc='DejaVu Sans {size}' foreground='{color}'>{safe}</span>"


def anchor_point(box: Box, anchor: str) -> tuple[int, int]:
    if anchor == "left":
        return box.x, box.y + box.h // 2
    if anchor == "right":
        return box.x + box.w, box.y + box.h // 2
    if anchor == "top":
        return box.x + box.w // 2, box.y
    if anchor == "bottom":
        return box.x + box.w // 2, box.y + box.h
    raise ValueError(f"Unsupported anchor: {anchor}")


def draw_diagram_png(path: Path) -> None:
    canvas = Canvas(CANVAS_WIDTH, CANVAS_HEIGHT, background="#ffffff")

    box_by_key = {box.key: box for box in BOXES}
    for box in BOXES:
        canvas.draw_box(box)

    for box in BOXES:
        markup = make_markup(box)
        image = render_text(markup, width=box.w - 40, align="center")
        if box.layout == "top":
            x = box.x + (box.w - image.width) // 2
            y = box.y + 22
        else:
            x = box.x + (box.w - image.width) // 2
            y = box.y + (box.h - image.height) // 2
        canvas.composite(image, x, y)

    for arrow in ARROWS:
        source = box_by_key[arrow.source]
        target = box_by_key[arrow.target]
        x1, y1 = anchor_point(source, arrow.source_anchor)
        x2, y2 = anchor_point(target, arrow.target_anchor)
        if arrow.bend_x is not None or arrow.bend_y is not None:
            bend_x = arrow.bend_x if arrow.bend_x is not None else x1
            bend_y = arrow.bend_y if arrow.bend_y is not None else y2
            canvas.draw_line(x1, y1, bend_x, bend_y, color=arrow.color, width=4, dashed=arrow.dashed)
            canvas.draw_arrow(bend_x, bend_y, x2, y2, color=arrow.color, dashed=arrow.dashed)
            label_x = min(x1, bend_x, x2) + (max(x1, bend_x, x2) - min(x1, bend_x, x2)) // 2
            label_y = min(y1, bend_y, y2) + (max(y1, bend_y, y2) - min(y1, bend_y, y2)) // 2 - 26
        else:
            canvas.draw_arrow(x1, y1, x2, y2, color=arrow.color, dashed=arrow.dashed)
            label_x = min(x1, x2) + abs(x2 - x1) // 2
            label_y = min(y1, y2) + abs(y2 - y1) // 2 - 26

        label_image = render_text(label_markup(arrow.label), width=260, align="center")
        bg_x = label_x - label_image.width // 2 - 10
        bg_y = label_y - 6
        canvas.fill_rounded_rect(bg_x, bg_y, label_image.width + 20, label_image.height + 12, 12, "#ffffffcc")
        canvas.composite(label_image, label_x - label_image.width // 2, label_y)

    canvas.save_png(path)


def drawio_style(fill: str, stroke: str, rounded: int = 1, font_color: str = "#1f2937") -> str:
    return (
        "rounded={rounded};whiteSpace=wrap;html=1;arcSize=12;"
        "strokeWidth=2;fillColor={fill};strokeColor={stroke};fontColor={font};"
        "verticalAlign=middle;align=center;spacingTop=18;spacingLeft=12;spacingRight=12;"
    ).format(rounded=rounded, fill=fill, stroke=stroke, font=font_color)


def drawio_value(box: Box) -> str:
    title = f"<b>{html.escape(box.title)}</b>"
    if not box.body:
        return title
    body = "<br/>".join(html.escape(line) for line in box.body)
    return f"{title}<br/><font color=\"{box.body_color}\">{body}</font>"


def add_vertex(root: ET.Element, cell_id: str, box: Box, parent: str = "1") -> None:
    cell = ET.SubElement(
        root,
        "mxCell",
        {
            "id": cell_id,
            "value": drawio_value(box),
            "style": drawio_style(box.fill, box.stroke, font_color=box.title_color),
            "vertex": "1",
            "parent": parent,
        },
    )
    ET.SubElement(
        cell,
        "mxGeometry",
        {
            "x": str(box.x),
            "y": str(box.y),
            "width": str(box.w),
            "height": str(box.h),
            "as": "geometry",
        },
    )


def add_edge(root: ET.Element, cell_id: str, arrow: Arrow, source_id: str, target_id: str, parent: str = "1") -> None:
    style = (
        "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;"
        f"strokeColor={arrow.color};endArrow=block;endFill=1;strokeWidth=2;"
    )
    if arrow.dashed:
        style += "dashed=1;"

    cell = ET.SubElement(
        root,
        "mxCell",
        {
            "id": cell_id,
            "value": html.escape(arrow.label),
            "style": style,
            "edge": "1",
            "parent": parent,
            "source": source_id,
            "target": target_id,
        },
    )
    geometry = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
    if arrow.bend_x is not None or arrow.bend_y is not None:
        array = ET.SubElement(geometry, "Array", {"as": "points"})
        ET.SubElement(
            array,
            "mxPoint",
            {
                "x": str(arrow.bend_x if arrow.bend_x is not None else 0),
                "y": str(arrow.bend_y if arrow.bend_y is not None else 0),
            },
        )


def write_drawio(path: Path) -> None:
    mxfile = ET.Element("mxfile", {"host": "app.diagrams.net", "modified": "2026-04-16T00:00:00.000Z", "agent": "Codex", "version": "24.7.17"})
    diagram = ET.SubElement(mxfile, "diagram", {"id": "transportai-architecture", "name": "TransitGPT Architecture"})
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        {
            "dx": "2200",
            "dy": "1400",
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": str(CANVAS_WIDTH),
            "pageHeight": str(CANVAS_HEIGHT),
            "math": "0",
            "shadow": "0",
        },
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})

    id_map: dict[str, str] = {}
    for index, box in enumerate(BOXES, start=2):
        cell_id = str(index)
        id_map[box.key] = cell_id
        add_vertex(root, cell_id, box)

    base_edge = len(BOXES) + 2
    for offset, arrow in enumerate(ARROWS):
        add_edge(root, str(base_edge + offset), arrow, id_map[arrow.source], id_map[arrow.target])

    xml = ET.tostring(mxfile, encoding="unicode")
    path.write_text(xml, encoding="utf-8")


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    write_drawio(DRAWIO_PATH)
    draw_diagram_png(PNG_PATH)
    print(f"Wrote {DRAWIO_PATH}")
    print(f"Wrote {PNG_PATH}")


if __name__ == "__main__":
    main()
