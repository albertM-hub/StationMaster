"""
tab_globe.py — Globe 3D des contacts (onglet Heatmap, bouton « 🌍 Globe 3D »).

Rendu en projection orthographique (vue de la Terre depuis l'espace), calculé
avec numpy à partir de la même image NASA que la carte 2D. Aucune dépendance
nouvelle : numpy + Pillow + Tkinter.

Interaction :
  - glisser avec le bouton gauche : faire tourner la Terre
  - molette : zoom
  - double-clic : recentrer sur la station

Les données (points colorés, légende, station) viennent de
StationMasterApp._heatmap_styled_points(), partagée avec la carte 2D.
"""

import math
import tkinter as tk

import numpy as np

try:
    from PIL import Image, ImageDraw, ImageTk

    import heatmap_overlay as hov
except ImportError:  # Pillow absent : l'onglet affiche un message
    Image = None

# Couleurs
_BG = (5, 10, 20)
_ARC_SEG = 40  # nombre de segments par arc
_ARC_LIFT = 0.12  # hauteur max des arcs (fraction du rayon), pour l'effet 3D


def _unit(lat, lon):
    """Vecteurs unitaires 3D (x vers lon 0, z vers le pôle Nord) — degrés, numpy."""
    la = np.radians(lat)
    lo = np.radians(lon)
    return np.stack(
        [np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1
    )


class TabGlobe:
    def __init__(self, parent, app):
        self.app = app
        self.frame = tk.Frame(parent, bg="#050a14")
        self.canvas = tk.Canvas(self.frame, bg="#050a14", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        # Vue : centre (lat0, lon0) en degrés, zoom (1 = globe dans la fenêtre)
        home = app._heatmap_home()
        self.lat0, self.lon0 = home if home else (30.0, 0.0)
        self.zoom = 1.0

        self._arcs = None  # arcs pré-calculés (N, segments, 3)
        self._arc_idx = None
        self._full = True
        self._data = None  # dernier résultat de _heatmap_styled_points()
        self._tex = None  # texture numpy (H, W, 3)
        self._grid_cache = {}  # cache des grilles pixels par (taille, rayon)
        self._photo = None
        self._pending = None
        self._drag = None
        self._dragging = False

        c = self.canvas
        c.bind("<Configure>", lambda e: self.schedule(full=True))
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_drag)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<Double-Button-1>", self._on_home)
        c.bind("<Button-4>", lambda e: self._on_zoom(1.15))  # Linux molette haut
        c.bind("<Button-5>", lambda e: self._on_zoom(1 / 1.15))  # Linux molette bas
        c.bind(
            "<MouseWheel>", lambda e: self._on_zoom(1.15 if e.delta > 0 else 1 / 1.15)
        )

    # ── API utilisée par station_master.py ───────────────────────────────────
    def show(self):
        self.frame.pack(fill="both", expand=True)

    def hide(self):
        self.frame.pack_forget()

    def refresh(self):
        """Recharge les QSO (mode, année) et redessine."""
        self._data = self.app._heatmap_styled_points()
        self._prepare_arcs()
        self.app.heatmap_info_var.set(self._data["status"])
        self.schedule(full=True)

    # ── Interaction ──────────────────────────────────────────────────────────
    def _on_press(self, e):
        self._drag = (e.x, e.y)
        self._dragging = True

    def _on_drag(self, e):
        if not self._drag:
            return
        dx, dy = e.x - self._drag[0], e.y - self._drag[1]
        self._drag = (e.x, e.y)
        r = self._radius()
        deg = math.degrees(1.0 / max(r, 1))  # 1 pixel ≈ 1/R radian au centre
        self.lon0 = (self.lon0 - dx * deg + 180) % 360 - 180
        self.lat0 = max(-89.0, min(89.0, self.lat0 + dy * deg))
        self.schedule(full=False)

    def _on_release(self, e):
        self._drag = None
        self._dragging = False
        self.schedule(full=True)

    def _on_zoom(self, f):
        self.zoom = max(0.5, min(6.0, self.zoom * f))
        self.schedule(full=True)

    def _on_home(self, e):
        home = (self._data or {}).get("home")
        if home:
            self.lat0, self.lon0 = home
            self.zoom = 1.0
            self.schedule(full=True)

    # ── Rendu ────────────────────────────────────────────────────────────────
    def schedule(self, full=True):
        """Regroupe les demandes de rendu (une seule à la fois)."""
        self._full = full
        if self._pending is None:
            self._pending = self.canvas.after(15, self._render)

    def _radius(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return 0.45 * min(w, h) * self.zoom

    def _texture(self):
        base = getattr(self.app, "_heatmap_map_base", None)
        if self._tex is None and base is not None:
            self._tex = np.asarray(base.convert("RGB"))
        return self._tex

    def _pixel_grid(self, w, h, r):
        """Coordonnées sphériques des pixels du disque (avant rotation), mises en cache."""
        key = (w, h, round(r, 1))
        g = self._grid_cache.get(key)
        if g is None:
            if len(self._grid_cache) > 8:
                self._grid_cache.clear()
            cx, cy = w / 2, h / 2
            ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
            x = (xs - cx) / r
            y = (cy - ys) / r
            rho2 = x * x + y * y
            mask = rho2 <= 1.0
            x, y = x[mask], y[mask]
            z = np.sqrt(1.0 - rho2[mask])
            g = (mask, x, y, z)
            self._grid_cache[key] = g
        return g

    def _render(self):
        self._pending = None
        if Image is None:
            self.canvas.delete("all")
            self.canvas.create_text(
                20,
                20,
                anchor="nw",
                fill="orange",
                text="⚠️ Pillow requis : pip install Pillow",
            )
            return
        W, H = self.canvas.winfo_width(), self.canvas.winfo_height()
        if W < 20 or H < 20:
            return
        if self._data is None:
            self._data = self.app._heatmap_styled_points()
            self._prepare_arcs()
            self.app.heatmap_info_var.set(self._data["status"])

        # Pendant la rotation : demi-résolution, puis agrandissement (fluidité)
        scale = 0.5 if (self._dragging and not self._full) else 1.0
        w, h = max(20, int(W * scale)), max(20, int(H * scale))
        r = self._radius() * scale

        img = self._draw_sphere(w, h, r)
        if scale != 1.0:
            img = img.resize((W, H), Image.BILINEAR)
        r = self._radius()

        draw = ImageDraw.Draw(img, "RGBA")
        self._draw_arcs(draw, W, H, r, light=not self._full)
        self._draw_points(draw, W, H, r)
        self._draw_overlay(draw, W, H)

        self._photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

    def _rotation(self):
        """Matrice monde → vue : la vue regarde (lat0, lon0) ; axes écran x, y, profondeur z."""
        la, lo = math.radians(self.lat0), math.radians(self.lon0)
        # Vecteur vers l'observateur, axe « est » et axe « nord » au centre de la vue
        n = np.array(
            [math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)]
        )
        east = np.array([-math.sin(lo), math.cos(lo), 0.0])
        north = np.cross(n, east)
        return np.stack([east, north, n])  # lignes : x écran, y écran, profondeur

    def _draw_sphere(self, w, h, r):
        img = np.empty((h, w, 3), dtype=np.uint8)
        img[:] = _BG
        mask, x, y, z = self._pixel_grid(w, h, r)
        if x.size == 0:
            return Image.fromarray(img)

        # Inverse orthographique : point de vue → vecteur monde (rotation transposée)
        R = self._rotation()
        vx = x * R[0, 0] + y * R[1, 0] + z * R[2, 0]
        vy = x * R[0, 1] + y * R[1, 1] + z * R[2, 1]
        vz = x * R[0, 2] + y * R[1, 2] + z * R[2, 2]
        lat = np.degrees(np.arcsin(np.clip(vz, -1, 1)))
        lon = np.degrees(np.arctan2(vy, vx))

        tex = self._texture()
        if tex is not None:
            th, tw = tex.shape[:2]
            u = ((lon + 180.0) / 360.0 * tw).astype(np.int32) % tw
            v = np.clip(((90.0 - lat) / 180.0 * th).astype(np.int32), 0, th - 1)
            col = tex[v, u].astype(np.float32)
        else:
            # Pas de carte : sphère bleue avec graticule tous les 30°
            col = np.empty((x.size, 3), np.float32)
            col[:] = (20, 45, 90)
            grid = (np.abs((lat + 90) % 30 - 15) > 14.3) | (
                np.abs((lon + 180) % 30 - 15) > 14.3
            )
            col[grid] = (60, 90, 140)

        # Ombrage doux (relief du globe) + liseré atmosphérique bleuté au bord
        shade = 0.35 + 0.65 * z
        col *= shade[:, None]
        rim = np.clip((0.35 - z) / 0.35, 0, 1) ** 2
        col = col * (1 - 0.5 * rim[:, None]) + np.array([90, 150, 255], np.float32) * (
            0.5 * rim[:, None]
        )
        img[mask] = np.clip(col, 0, 255).astype(np.uint8)
        return Image.fromarray(img)

    def _project(self, vec, w, h, r):
        """Vecteurs monde (…, 3) → (x, y écran, profondeur, visible)."""
        R = self._rotation()
        p = vec @ R.T
        sx = w / 2 + p[..., 0] * r
        sy = h / 2 - p[..., 1] * r
        # Visible si sur la face avant (les morceaux d'arcs derrière le globe sont masqués)
        vis = p[..., 2] > 0
        return sx, sy, p[..., 2], vis

    def _prepare_arcs(self):
        """Pré-calcule les arcs de grand cercle station → chaque locator (surélevés)."""
        self._arcs = None
        d = self._data or {}
        home, pts = d.get("home"), d.get("points") or []
        if not home or not pts:
            return
        a = _unit(*home)
        b = _unit(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
        omega = np.arccos(np.clip(b @ a, -1, 1))  # angle station → point
        keep = omega > 1e-3
        b, omega = b[keep], omega[keep]
        self._arc_idx = np.nonzero(keep)[0]
        t = np.linspace(0, 1, _ARC_SEG + 1)
        so = np.sin(omega)[:, None]
        # Interpolation sphérique (slerp) ; près de l'antipode, sin(ω) ≈ 0 → éviter
        so = np.where(so < 1e-6, 1e-6, so)
        wa = np.sin((1 - t)[None, :] * omega[:, None]) / so
        wb = np.sin(t[None, :] * omega[:, None]) / so
        arcs = wa[..., None] * a[None, None, :] + wb[..., None] * b[:, None, :]
        # Surélévation proportionnelle à la distance (arcs longs plus hauts)
        lift = 1 + _ARC_LIFT * np.sin(np.pi * t)[None, :] * (omega[:, None] / np.pi)
        self._arcs = arcs * lift[..., None]

    def _draw_arcs(self, draw, w, h, r, light=False):
        if self._arcs is None or not getattr(self.app, "heatmap_arcs_var", None):
            return
        if not self.app.heatmap_arcs_var.get():
            return
        pts = self._data["points"]
        sx, sy, _, vis = self._project(self._arcs, w, h, r)
        step = 3 if light else 1  # pendant la rotation : un arc sur trois
        alpha = 55 if len(self._arc_idx) < 400 else 30
        for k in range(0, len(self._arc_idx), step):
            col = pts[self._arc_idx[k]][2]
            v = vis[k]
            xs, ys = sx[k], sy[k]
            # Tracer les morceaux visibles de l'arc
            seg = []
            for i in range(len(v)):
                if v[i]:
                    seg.append((float(xs[i]), float(ys[i])))
                elif seg:
                    if len(seg) > 1:
                        draw.line(seg, fill=(*col, alpha), width=1)
                    seg = []
            if len(seg) > 1:
                draw.line(seg, fill=(*col, alpha), width=1)

    def _draw_points(self, draw, w, h, r):
        d = self._data
        pts = d["points"]
        if pts:
            vec = _unit(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
            sx, sy, depth, _ = self._project(vec, w, h, r)
            for i, p in enumerate(pts):
                if depth[i] <= 0:
                    continue  # face cachée
                s = p[3] * (0.6 + 0.4 * depth[i]) * min(1.6, max(0.8, self.zoom**0.5))
                x, y = sx[i], sy[i]
                draw.ellipse(
                    [x - s, y - s, x + s, y + s],
                    fill=(*p[2], 220),
                    outline=(255, 255, 255, 50),
                )

        home = d.get("home")
        if home:
            hx, hy, hd, _ = self._project(_unit(*home)[None, :], w, h, r)
            if hd[0] > 0:
                hov.draw_station(draw, hx[0], hy[0], d.get("call", ""))

    def _draw_overlay(self, draw, w, h):
        d = self._data
        arcs_on = self._arcs is not None and bool(
            getattr(self.app, "heatmap_arcs_var", None) and self.app.heatmap_arcs_var.get()
        )
        hov.draw_legend(draw, d.get("legend") or [], h, arc_color=(150, 180, 230) if arcs_on else None)
        hov.draw_banner(draw, w, d["info"])
        hint = "Glisser : tourner  |  Molette : zoom  |  Double-clic : station"
        f = hov.font(11)
        draw.text((w - 10 - draw.textlength(hint, font=f), h - 18), hint, font=f, fill=(150, 160, 180, 210))
