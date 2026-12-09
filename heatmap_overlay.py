"""
heatmap_overlay.py — Habillage commun à la carte 2D et au globe 3D (onglet Heatmap) :
police lisible, marqueur de la station, légende et bandeau de statistiques.

La police bitmap par défaut de Pillow rend mal les accents (« entités ») :
on charge DejaVu Sans, sinon la police vectorielle intégrée de Pillow.
"""

from PIL import ImageFont

_FONTS = {}

STATION_RGB = (255, 255, 255)  # point de la station : blanc


def font(size=13, bold=False):
    """Police TrueType en cache (DejaVu Sans, repli sur la police de Pillow)."""
    key = (size, bold)
    if key not in _FONTS:
        name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        try:
            f = ImageFont.truetype(name, size)
        except OSError:
            try:
                f = ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{name}", size)
            except OSError:
                try:
                    f = ImageFont.load_default(size)
                except TypeError:  # Pillow < 10.1
                    f = ImageFont.load_default()
        _FONTS[key] = f
    return _FONTS[key]


def draw_station(draw, x, y, call):
    """Point de la station : petit, blanc, avec un anneau discret et l'indicatif."""
    draw.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(*STATION_RGB, 255))
    draw.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(*STATION_RGB, 150), width=1)
    f = font(12, bold=True)
    # Ombre légère pour rester lisible sur les zones claires (Sahara, Groenland)
    draw.text((x + 10, y - 8), call, font=f, fill=(0, 0, 0, 160))
    draw.text((x + 9, y - 9), call, font=f, fill=(255, 255, 255, 240))


def draw_legend(draw, legend, h, arc_color=None):
    """Légende en bas à gauche.
    legend : [(texte, couleur)] ; couleur = (r, g, b) ou "multi" (plusieurs couleurs).
    arc_color : si donné, ajoute une ligne « arc » (globe avec arcs affichés)."""
    items = list(legend)
    if arc_color is not None:
        items.append(("Arc : trajet station → contact", ("arc", arc_color)))
    if not items:
        return
    f = font(12)
    row = 18
    tw = max(draw.textlength(t, font=f) for t, _ in items)
    lx, ly = 12, h - len(items) * row - 14
    draw.rectangle(
        [lx - 6, ly - 6, lx + 26 + tw + 8, ly + len(items) * row + 2],
        fill=(0, 0, 0, 170),
    )
    pal = [(52, 152, 219), (231, 76, 60), (46, 204, 113), (243, 156, 18)]
    for i, (text, color) in enumerate(items):
        y0 = ly + i * row
        cy = y0 + 8
        if color == "multi":
            for k, c in enumerate(pal):
                cx = lx + 2 + k * 5
                draw.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=(*c, 255))
        elif isinstance(color, tuple) and color and color[0] == "arc":
            draw.line([(lx, cy + 3), (lx + 18, cy - 3)], fill=(*color[1], 220), width=2)
        else:
            draw.ellipse([lx + 4, cy - 4, lx + 12, cy + 4], fill=(*color, 255))
        draw.text((lx + 26, y0), text, font=f, fill=(215, 220, 230, 240))


def draw_banner(draw, w, text):
    """Bandeau de statistiques en haut de l'image."""
    f = font(13)
    draw.rectangle([0, 0, w, 22], fill=(0, 0, 0, 170))
    draw.text((8, 3), text.strip(), font=f, fill=(243, 156, 18, 240))
