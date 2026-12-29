"""Generate crisp supersampled Ingest app icon assets (ui/ingest.png and ui/ingest.ico)."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
UI_DIR = ROOT / "ui"
PNG_PATH = UI_DIR / "ingest.png"
ICO_PATH = UI_DIR / "ingest.ico"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _rounded_rect_mask(size: int, pad: float, radius: float) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (pad, pad, size - pad - 1, size - pad - 1),
        radius=radius,
        fill=255,
    )
    return mask


def render_icon(final_size: int = 512) -> Image.Image:
    """Render Ingest dark AMOLED squircle + neon-lime geometric download glyph."""
    ss = 4  # 4x supersampling (2048px canvas) for razor-sharp edges at 16px..256px
    s = final_size * ss
    pad = s * 0.055
    radius = s * 0.235

    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Base vertical depth gradient (#141916 top -> #0B0E0C bottom)
    grad = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    g_px = grad.load()
    top_rgb = (20, 25, 22)
    bot_rgb = (11, 14, 12)
    for y in range(s):
        t = y / max(1, s - 1)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t)
        for x in range(s):
            g_px[x, y] = (r, g, b, 255)

    squircle_mask = _rounded_rect_mask(s, pad, radius)
    canvas.paste(grad, (0, 0), squircle_mask)

    # Subtle radial neon-lime inner ambient glow near upper center
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx = s / 2
    cy = s * 0.42
    for step in range(20, 0, -1):
        frac = step / 20.0
        rx = s * 0.42 * frac
        ry = s * 0.36 * frac
        alpha = int(16 * (1.0 - frac) ** 1.7)
        if alpha > 0:
            gd.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(198, 255, 46, alpha))
    canvas.alpha_composite(glow)
    # Clip glow back cleanly inside the squircle
    clipped = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    clipped.paste(canvas, (0, 0), squircle_mask)
    canvas = clipped

    # Crisp subtle rim highlight (#273224) + inner top catchlight
    rim_draw = ImageDraw.Draw(canvas)
    rim_w = max(2, int(s * 0.018))
    rim_draw.rounded_rectangle(
        (pad + rim_w * 0.5, pad + rim_w * 0.5, s - pad - rim_w * 0.5 - 1, s - pad - rim_w * 0.5 - 1),
        radius=radius - rim_w * 0.35,
        outline=(39, 50, 36, 255),
        width=rim_w,
    )

    # Geometric neon-lime download arrow + bold pipeline tray (#C6FF2E -> #B4F024)
    glyph_mask = Image.new("L", (s, s), 0)
    md = ImageDraw.Draw(glyph_mask)

    stroke_w = int(s * 0.088)
    half_w = stroke_w / 2.0

    def _capsule(x1: float, y1: float, x2: float, y2: float, width: int) -> None:
        r = width / 2.0
        md.line((x1, y1, x2, y2), fill=255, width=width)
        md.ellipse((x1 - r, y1 - r, x1 + r, y1 + r), fill=255)
        md.ellipse((x2 - r, y2 - r, x2 + r, y2 + r), fill=255)

    # Vertical arrow shaft
    shaft_top = s * 0.24
    shaft_bot = s * 0.595
    _capsule(cx, shaft_top, cx, shaft_bot, stroke_w)

    # Crisp chevron head
    chev_wing_x = s * 0.195
    chev_wing_y = s * 0.435
    chev_tip_y = s * 0.615
    _capsule(cx - chev_wing_x, chev_wing_y, cx, chev_tip_y, stroke_w)
    _capsule(cx + chev_wing_x, chev_wing_y, cx, chev_tip_y, stroke_w)

    # Minimalist pipeline tray base (slightly sleeker open U-bar)
    tray_left = s * 0.245
    tray_right = s * 0.755
    tray_y = s * 0.745
    tray_lip_top = s * 0.675
    tray_w = int(s * 0.078)
    _capsule(tray_left, tray_lip_top, tray_left, tray_y, tray_w)
    _capsule(tray_right, tray_lip_top, tray_right, tray_y, tray_w)
    _capsule(tray_left, tray_y, tray_right, tray_y, tray_w)

    # Soft lime drop glow under glyph
    glyph_glow = Image.new("RGBA", (s, s), (198, 255, 46, 0))
    gg_px = glyph_glow.load()
    # Simple fast vertical gradient fill (#C6FF2E -> #B4F024) covering full glyph bounds
    lime_top = (198, 255, 46)
    lime_bot = (180, 240, 36)
    glyph_fill = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gf_px = glyph_fill.load()
    y_start = int(s * 0.12)
    y_end = int(s * 0.88)
    span = max(1, y_end - y_start)
    for y in range(y_start, min(s, y_end + 1)):
        t = (y - y_start) / span
        r = int(lime_top[0] + (lime_bot[0] - lime_top[0]) * t)
        g = int(lime_top[1] + (lime_bot[1] - lime_top[1]) * t)
        b = int(lime_top[2] + (lime_bot[2] - lime_top[2]) * t)
        for x in range(int(s * 0.12), int(s * 0.88)):
            gf_px[x, y] = (r, g, b, 255)
    del gg_px, glyph_glow

    canvas.paste(glyph_fill, (0, 0), glyph_mask)

    # Subtle outer lime corner accent dot? Keep minimalist and pure (no clutter).
    return canvas.resize((final_size, final_size), Image.Resampling.LANCZOS)


def main() -> None:
    UI_DIR.mkdir(parents=True, exist_ok=True)
    img_512 = render_icon(512)
    img_512.save(PNG_PATH, format="PNG", optimize=True)

    # Generate true multi-resolution ICO frames explicitly resized with LANCZOS
    frames = [img_512.resize((sz, sz), Image.Resampling.LANCZOS) for sz in ICO_SIZES]
    # Save largest frame with append_images containing all other explicit sizes
    frames[-1].save(
        ICO_PATH,
        format="ICO",
        sizes=[(sz, sz) for sz in ICO_SIZES],
        append_images=frames[:-1],
    )
    print(f"Saved {PNG_PATH} ({img_512.size[0]}x{img_512.size[1]})")
    print(f"Saved {ICO_PATH} with sizes={list(ICO_SIZES)}")


if __name__ == "__main__":
    main()
