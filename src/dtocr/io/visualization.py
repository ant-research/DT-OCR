from io import BytesIO

from PIL import Image, ImageDraw, ImageFont


def draw_layout(path, page):
    colors = {"table": "#087f55", "formula": "#ba4600", "text": "#1955c1", "skip": "#665b81"}
    with Image.open(path) as image:
        canvas = image.convert("RGB")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=max(12, min(32, page.width // 72)))
    for block in page.blocks:
        color = colors[block.type]
        points = [tuple(p) for p in block.polygon_px]
        draw.line(points + points[:1], fill=color, width=max(2, page.width // 580))
        label = f"{block.id} {block.label}"
        x, y = block.bbox[:2]
        y = max(0, y - font.size - 4)
        draw.rectangle(draw.textbbox((x, y), label, font=font), fill=color)
        draw.text((x, y), label, fill="white", font=font)
    out = BytesIO()
    canvas.save(out, format="JPEG", quality=90)
    return out.getvalue()
