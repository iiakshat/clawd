"""hud.py - Clawd Chess's small UI pieces: text with colour emoji, buttons (plain, accent, ghost, tab, icon, with
tooltips), clock digits that don't wobble, the chat box with its emoji picker, Clawd-face reactions, and the
overview's mini boards. Colours come from art's current palette at draw time (light / dark mode).

    rich(surf, "gg 🤝", (x, y), 18)            # text whose emoji come from Segoe UI Emoji (colour) on Windows
    wrap("long text...", 18, 300)              # -> lines that fit 300 px
    fit("a long name", 15, 180)                # -> "a long n..." (one line that fits)
    clock(surf, "4:48", (right, mid_y), 24, colour)   # tabular digits
    box = ChatInput(rect, on_send)             # a text box that shows emoji properly; box.add("🔥")
    face_img(2, 40)                            # Clawd's "wow" face, 40 px wide (FACES: the reactions players send)
"""
import os

import pygame

from games import avatar, ui

from . import art

EMOJI = ["😀", "😂", "😅", "😎", "🤔", "😮", "😱", "😭", "😡", "🥳", "😴", "🤯", "👍", "👎", "👏", "🙏",
         "🔥", "💯", "🎉", "🤝", "♟️", "👑", "🐴", "🏰", "⚔️", "🛡️", "⏰", "💀", "🍀", "🦀", "❤️", "💔"]

# Clawd-face reactions (keys 1-6): (label, sprite face). The index goes over the wire as g.emote's "e".
FACES = [("nice", {"eyes": "happy", "blush": True}), ("haha", {"eyes": "happy", "mouth": "open", "blush": True}),
         ("wow", {"eyes": "wide", "mouth": "o"}), ("oops", {"eyes": "worried", "mouth": "o"}),
         ("grr", {"eyes": "angry", "mouth": "flat"}), ("dizzy", {"eyes": "dizzy", "mouth": "open"})]

_emoji_fonts = {}
_faces = {}


def face_img(i, w=36, outfit=None):
    """Reaction i as Clawd's face (his body without arms and legs), w px wide (7/12 as tall). Cached."""
    i = max(0, min(len(FACES) - 1, int(i)))
    key = (i, int(w), avatar._key(outfit))
    img = _faces.get(key)
    if img is None:
        S = 4
        body, (ax, ay) = avatar.frame(outfit or {}, FACES[i][1], S, arms=False)
        crop = body.subsurface((ax - 6 * S, ay - 10 * S, 12 * S, 7 * S)).copy()
        img = _faces[key] = pygame.transform.scale(crop, (int(w), int(w * 7 / 12)))
    return img


def _emoji_font(size):
    f = _emoji_fonts.get(size)
    if f is None:
        path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguiemj.ttf")
        try:
            f = pygame.font.Font(path, size)
        except Exception:
            f = False
        _emoji_fonts[size] = f
    return f


def is_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF or o in (0xFE0F, 0x200D, 0x20E3) \
        or 0x2190 <= o <= 0x21FF or 0x2300 <= o <= 0x23FF


def runs(text):
    """Split text into [(is_emoji, chunk)] (a variation selector or joiner stays with its emoji)."""
    out = []
    for ch in text:
        e = is_emoji(ch)
        if out and out[-1][0] == e:
            out[-1] = (e, out[-1][1] + ch)
        else:
            out.append((e, ch))
    return out


def _render(text, size, color, bold=False):
    parts = []
    for e, chunk in runs(text):
        f = _emoji_font(size - 2) if e else None
        if e and f:
            try:
                parts.append(f.render(chunk, True, color))
                continue
            except Exception:
                pass
        parts.append(ui.font(size, bold).render(chunk, True, color))
    if not parts:
        return pygame.Surface((1, ui.font(size, bold).get_height()), pygame.SRCALPHA)
    h = max(p.get_height() for p in parts)
    img = pygame.Surface((sum(p.get_width() for p in parts), h), pygame.SRCALPHA)
    x = 0
    for p in parts:
        img.blit(p, (x, (h - p.get_height()) // 2))
        x += p.get_width()
    return img


_cache = {}


def rich_img(text, size=18, color=None, bold=False):
    color = art.TEXT if color is None else color
    key = (text, size, color, bold)
    img = _cache.get(key)
    if img is None:
        if len(_cache) > 600:
            _cache.clear()
        img = _cache[key] = _render(str(text), size, color, bold)
    return img


def rich(surf, text, pos, size=18, color=None, bold=False, anchor="topleft", alpha=None, shadow=False):
    img = rich_img(text, size, color, bold)
    r = img.get_rect(**{anchor: pos})
    if shadow:
        sh = rich_img(text, size, (0, 0, 0), bold).copy()
        sh.set_alpha(110)
        surf.blit(sh, r.move(1, 2))
    if alpha is not None:
        img = img.copy()
        img.set_alpha(alpha)
    surf.blit(img, r)
    return r


def width(text, size=18, bold=False):
    return rich_img(text, size, art.TEXT, bold).get_width()


def fit(text, size, max_w, bold=False):
    """text, cut with "..." so it fits max_w px."""
    text = str(text)
    if width(text, size, bold) <= max_w:
        return text
    while text and width(text + "...", size, bold) > max_w:
        text = text[:-1]
    return text.rstrip() + "..."


def wrap(text, size, max_w, bold=False):
    lines, cur = [], ""
    for word in str(text).split(" "):
        test = (cur + " " + word).strip()
        if width(test, size, bold) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def clock_text(secs):
    if secs is None:
        return "--:--"
    secs = max(0.0, secs)
    if secs < 10:
        return f"0:{secs:04.1f}"
    m, s = divmod(int(secs + 0.999), 60)
    return f"{m}:{s:02d}"


def clock(surf, text, right_mid, size, color):
    """Clock digits at a fixed width each (so the time doesn't wobble as it counts), right-aligned."""
    f = ui.font(size, True)
    adv = f.size("0")[0]
    w = sum(adv if ch.isdigit() else f.size(ch)[0] for ch in text)
    x, y = right_mid[0] - w, right_mid[1]
    for ch in text:
        img = rich_img(ch, size, color, True)
        cw = adv if ch.isdigit() else img.get_width()
        surf.blit(img, (x + (cw - img.get_width()) / 2, y - img.get_height() / 2))
        x += cw


def _nav_icon(surf, r, icon, color):
    """|< < > >| drawn as triangles (font glyphs for these vary between PCs)."""
    cx, cy, s = r.centerx, r.centery, 6
    if icon in ("prev", "first"):
        pygame.draw.polygon(surf, color, [(cx + s - (3 if icon == "first" else 0), cy - s),
                                          (cx + s - (3 if icon == "first" else 0), cy + s),
                                          (cx - s - (3 if icon == "first" else 0), cy)])
        if icon == "first":
            pygame.draw.rect(surf, color, (cx - s - 6, cy - s, 3, s * 2))
    else:
        d = 3 if icon == "last" else 0
        pygame.draw.polygon(surf, color, [(cx - s + d, cy - s), (cx - s + d, cy + s), (cx + s + d, cy)])
        if icon == "last":
            pygame.draw.rect(surf, color, (cx + s + 4, cy - s, 3, s * 2))


class Btn:
    """A button for the chess panels (rebuilt every frame; hover from the mouse position).
    accent: filled in the accent colour; kind "ghost" is borderless until hovered (toolbars), "tab" a tab
    (on = selected); badge = a dot for unread news; icon draws |< < > >|; face = a Clawd-face reaction index;
    tip shows on hover (call draw_tip after everything else)."""

    def __init__(self, rect, label, fn, accent=False, enabled=True, size=14, color=None, tip="", kind="",
                 on=False, badge=False, icon="", face=None):
        self.rect, self.label, self.fn = pygame.Rect(rect), label, fn
        self.accent, self.enabled, self.size, self.color, self.tip = accent, enabled, size, color, tip
        self.kind, self.on, self.badge, self.icon, self.face = kind, on, badge, icon, face

    def draw(self, surf, mouse):
        hover = self.rect.collidepoint(mouse) and self.enabled
        r = self.rect
        if self.kind == "tab":
            fg = art.TEXT if (self.on or hover) else art.MUTED
            if self.on:
                pygame.draw.rect(surf, art.PANEL_HI, r, border_radius=4)
            rich(surf, self.label, r.center, self.size, fg, self.on, "center")
        else:
            if not self.enabled:
                col, fg, line = art.PANEL, art.FAINT, art.PANEL_LINE
            elif self.color:
                col, fg, line = (art.mix(self.color, (255, 255, 255), 0.12) if hover else self.color), (20, 20, 18), None
            elif self.accent:
                col, fg, line = (art.ACCENT_HI if hover else art.ACCENT), art.ON_ACCENT, None
            elif self.kind == "ghost":
                col = art.PANEL_HI if (hover or self.on) else None
                fg, line = (art.ACCENT if self.on else (art.TEXT if hover else art.MUTED)), None
            else:
                col, fg, line = (art.PANEL_LINE if hover else art.PANEL_HI), art.TEXT, art.PANEL_LINE
            if col:
                pygame.draw.rect(surf, col, r, border_radius=4)
            if line and not hover:
                pygame.draw.rect(surf, line, r, 1, border_radius=4)
            if self.face is not None:
                img = face_img(self.face, min(r.w - 10, 30))
                surf.blit(img, img.get_rect(center=(r.centerx, r.centery - (1 if hover else 0))))
            elif self.icon:
                _nav_icon(surf, r, self.icon, fg)
            else:
                rich(surf, self.label, r.center, self.size, fg, bold=not self.kind, anchor="center")
        if self.badge:
            pygame.draw.circle(surf, art.PANEL, (r.right - 5, r.y + 5), 6)
            pygame.draw.circle(surf, art.ACCENT, (r.right - 5, r.y + 5), 4)

    def draw_tip(self, surf, mouse):
        if self.tip and self.rect.collidepoint(mouse):
            img = rich_img(self.tip, 13, art.TEXT)
            r = img.get_rect(midbottom=(self.rect.centerx, self.rect.y - 8)).inflate(16, 10)
            r.clamp_ip(surf.get_rect())
            pygame.draw.rect(surf, art.PANEL_HI, r, border_radius=4)
            pygame.draw.rect(surf, art.PANEL_LINE, r, 1, border_radius=4)
            surf.blit(img, img.get_rect(center=r.center))

    def click(self, pos, audio=None):
        if not self.rect.collidepoint(pos):
            return False
        if self.enabled and self.fn:
            if audio:
                audio.play("ui_click")
            self.fn()
        elif audio and not self.enabled:
            audio.play("ui_error", volume=0.6)
        return True


class ChatInput:
    """One line of chat that shows emoji. Enter sends, Esc leaves it, Ctrl+V pastes."""

    def __init__(self, rect, on_send, max_len=160):
        self.rect, self.on_send, self.max_len = pygame.Rect(rect), on_send, max_len
        self.value, self.focus, self.blink = "", False, 0.0

    def set_focus(self, on):
        if on and not self.focus:
            pygame.key.start_text_input()
        self.focus = on

    def add(self, s):
        self.value = (self.value + s)[:self.max_len]
        self.set_focus(True)

    def event(self, ev):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.set_focus(self.rect.collidepoint(ev.pos))
            return self.focus
        if not self.focus:
            return False
        if ev.type == pygame.TEXTINPUT:
            self.value = (self.value + ev.text)[:self.max_len]
            return True
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_BACKSPACE:
                v = self.value[:-1]
                while v and ord(v[-1]) in (0xFE0F, 0x200D):        # take the whole emoji
                    v = v[:-1]
                self.value = v
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                text = self.value.strip()
                self.value = ""
                if text:
                    self.on_send(text)
                else:
                    self.focus = False
            elif ev.key == pygame.K_ESCAPE:
                self.focus = False
            elif ev.key == pygame.K_v and ev.mod & pygame.KMOD_CTRL:
                try:
                    clip = pygame.scrap.get_text() if hasattr(pygame.scrap, "get_text") else ""
                except Exception:
                    clip = ""
                self.value = (self.value + (clip or "").replace("\n", " "))[:self.max_len]
            return True
        return ev.type in (pygame.KEYUP, pygame.TEXTEDITING)

    def draw(self, surf, dt):
        self.blink += dt
        r = self.rect
        pygame.draw.rect(surf, art.SOFT, r, border_radius=4)
        pygame.draw.rect(surf, art.ACCENT if self.focus else art.PANEL_LINE, r, 1, border_radius=4)
        shown = self.value or ("Type, Enter to send..." if self.focus else "Press Enter to chat")
        col = art.TEXT if self.value else art.MUTED
        img = rich_img(shown, 15, col)
        room = r.w - 24
        clip = pygame.Rect(max(0, img.get_width() - room), 0, min(room, img.get_width()), img.get_height())
        surf.blit(img, (r.x + 12, r.centery - img.get_height() // 2), clip)
        if self.focus and int(self.blink * 2) % 2 == 0:
            x = r.x + 12 + (min(room, img.get_width()) if self.value else 0) + 1
            pygame.draw.line(surf, art.TEXT, (x, r.centery - 9), (x, r.centery + 9), 1)


def emoji_grid(origin, cols=8, cell=36):
    """[(rect, emoji)] for the picker, laid out from origin (top-left)."""
    out = []
    for i, e in enumerate(EMOJI):
        c, r = i % cols, i // cols
        out.append((pygame.Rect(origin[0] + c * cell, origin[1] + r * cell, cell - 4, cell - 4), e))
    return out


def mini_board(surf, rect, pos, last=None, flip=False, look=None):
    """A small flat board for the table overview, in my board theme and piece set."""
    look = look or {}
    light, dark = art.theme(look.get("board", "orange"))
    x0, y0, w, _h = rect
    s = w / 8
    for sq in range(64):
        f, r = sq % 8, sq // 8
        c, row = (7 - f, r) if flip else (f, 7 - r)
        col = light if (f + r) % 2 == 1 else dark
        if last and sq in last:
            col = tuple(min(255, int(v * 0.6 + a * 0.4)) for v, a in zip(col, art.HILITE))
        pygame.draw.rect(surf, col, (x0 + c * s, y0 + row * s, s + 1, s + 1))
        p = pos.b[sq]
        if p != ".":
            surf.blit(art.piece_img(p, int(s), look.get("pieces", "clawd")), (x0 + c * s, y0 + row * s))
