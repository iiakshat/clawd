"""light.py - the vision / darkness layer.

The scene is drawn normally, then multiplied by a light map: ambient night colour everywhere, a soft disc of light
around the viewer, wall shadows cut out of it (a shadow quad behind every wall edge that faces the viewer), plus
small glows from lamps and screens. The map is built at half resolution and smooth-scaled (soft edges for free).
"""
import math

import pygame

from games.common import H, W

DIV = 2
LW, LH = W // DIV, H // DIV


def _radial(size, inner=(255, 255, 255), stops=((0.0, 1.0), (0.55, 0.93), (0.8, 0.62), (1.0, 0.0))):
    """A square radial gradient surface (no alpha): bright centre fading to black at the edge."""
    s = pygame.Surface((size, size))
    s.fill((0, 0, 0))
    r = size / 2
    steps = max(24, int(r))
    for i in range(steps, 0, -1):
        f = i / steps
        k = 0.0
        for (a, va), (b, vb) in zip(stops, stops[1:]):
            if a <= f <= b:
                k = va + (vb - va) * (f - a) / (b - a)
                break
        col = (int(inner[0] * k), int(inner[1] * k), int(inner[2] * k))
        pygame.draw.circle(s, col, (r, r), max(1, f * r))
    return s


class Light:
    def __init__(self):
        self.lm = pygame.Surface((LW, LH))
        self.big = pygame.Surface((W, H))
        self.base = _radial(256)
        self._grad = {}
        self._glow = {}

    def gradient(self, r):
        r = max(4, int(r))
        g = self._grad.get(r)
        if g is None:
            g = pygame.transform.smoothscale(self.base, (2 * r, 2 * r))
            if len(self._grad) > 64:
                self._grad.clear()
            self._grad[r] = g
        return g

    def glow(self, r, col):
        key = (int(r), col)
        g = self._glow.get(key)
        if g is None:
            g = _radial(max(8, int(r) * 2), col, ((0.0, 1.0), (0.5, 0.55), (1.0, 0.0)))
            self._glow[key] = g
        return g

    def render(self, screen, cam, viewer, radius, segs, ambient, glows=(), tint=None):
        """cam: world px of the screen's top-left. viewer: world px of the eye. radius: world px.
        segs: [(x0, y0, x1, y1)] world segments facing the viewer. glows: [(x, y, (r, g, b), radius)]."""
        lm = self.lm
        lm.fill(ambient)
        cx, cy = (viewer[0] - cam[0]) / DIV, (viewer[1] - cam[1]) / DIV
        rr = radius / DIV
        g = self.gradient(rr)
        lm.blit(g, (cx - rr, cy - rr), special_flags=pygame.BLEND_MAX)
        for (x, y, col, r) in glows:
            gx, gy = (x - cam[0]) / DIV, (y - cam[1]) / DIV
            r2 = r / DIV
            if -r2 < gx < LW + r2 and -r2 < gy < LH + r2:
                lm.blit(self.glow(r2, col), (gx - r2, gy - r2), special_flags=pygame.BLEND_ADD)
        far = rr * 1.12 + 10
        poly = pygame.draw.polygon
        for (x0, y0, x1, y1) in segs:
            ax, ay = (x0 - cam[0]) / DIV - cx, (y0 - cam[1]) / DIV - cy
            bx, by = (x1 - cam[0]) / DIV - cx, (y1 - cam[1]) / DIV - cy
            da, db = math.hypot(ax, ay), math.hypot(bx, by)
            if da < 0.5 or db < 0.5:
                continue
            ta, tb = math.atan2(ay, ax), math.atan2(by, bx)
            span = (ta - tb + math.pi) % (2 * math.pi) - math.pi      # from b round to a
            pts = [(cx + ax, cy + ay), (cx + bx, cy + by)]
            n = max(1, int(abs(span) / 0.45) + 1)
            for i in range(n + 1):
                t = tb + span * i / n
                pts.append((cx + math.cos(t) * far, cy + math.sin(t) * far))
            poly(lm, ambient, pts)
        if tint:
            lm.fill(tint, special_flags=pygame.BLEND_MULT)
        pygame.transform.smoothscale(lm, (W, H), self.big)
        screen.blit(self.big, (0, 0), special_flags=pygame.BLEND_MULT)
