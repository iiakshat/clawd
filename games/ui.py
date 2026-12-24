"""ui.py - the look of the games window: colours, fonts, text and a few widgets drawn with pygame."""
import pygame

BG = (17, 19, 26)
PANEL = (28, 31, 41)
CARD = (39, 43, 56)
CARD_HI = (52, 57, 74)
LINE = (62, 67, 84)
FG = (241, 237, 230)
MUTED = (150, 156, 170)
ACCENT = (217, 119, 87)          # Clawd orange
ACCENT_HI = (238, 141, 108)
GOOD = (94, 201, 120)
BAD = (232, 84, 84)
GOLD = (242, 193, 78)
BLUE = (79, 139, 232)
RED = (224, 65, 58)

_fonts = {}


def reset():
    """Forget cached fonts (call after pygame.init when the window is reopened in the same process)."""
    _fonts.clear()
    _measure.clear()


def font(size, bold=False):
    key = (size, bold)
    f = _fonts.get(key)
    if f is None:
        f = None
        for name in ("bahnschrift", "segoeui", "arial"):
            try:
                f = pygame.font.SysFont(name, size, bold=bold)
                break
            except Exception:
                continue
        if f is None:
            f = pygame.font.Font(None, size + 6)
        _fonts[key] = f
    return f


_measure = {}
ELLIPSIS = "\u2026"


def width(s, size, bold=False):
    return font(size, bold).size(str(s))[0]


def fit(s, size, max_w, bold=False):
    """The text, cut with an ellipsis if it's wider than max_w pixels."""
    s = str(s)
    key = ("fit", s, size, max_w, bold)
    hit = _measure.get(key)
    if hit is not None:
        return hit
    f = font(size, bold)
    out = s
    if f.size(s)[0] > max_w:
        lo, hi = 0, len(s)                      # longest prefix that fits with the ellipsis
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.size(s[:mid].rstrip() + ELLIPSIS)[0] <= max_w:
                lo = mid
            else:
                hi = mid - 1
        out = s[:lo].rstrip() + ELLIPSIS
    if len(_measure) > 4000:
        _measure.clear()
    _measure[key] = out
    return out


def fit_size(s, size, max_w, bold=False, smallest=12):
    """The biggest font size (down to smallest) at which the text fits max_w."""
    while size > smallest and width(s, size, bold) > max_w:
        size -= 1
    return size


def wrap(s, size, max_w, bold=False):
    """Split text into lines no wider than max_w (whole words; a too-long word is cut). Keeps newlines."""
    key = ("wrap", str(s), size, max_w, bold)
    hit = _measure.get(key)
    if hit is not None:
        return hit
    f = font(size, bold)
    lines = []
    for para in str(s).split("\n"):
        cur = ""
        for word in para.split(" "):
            test = word if not cur else cur + " " + word
            if f.size(test)[0] <= max_w:
                cur = test
                continue
            if cur:
                lines.append(cur)
            cur = word if f.size(word)[0] <= max_w else fit(word, size, max_w, bold)
        lines.append(cur)
    if len(_measure) > 4000:
        _measure.clear()
    _measure[key] = lines
    return lines


def para(surf, s, pos, max_w, size=16, color=None, bold=False, line_h=None, max_lines=None, align="left"):
    """Draw wrapped text starting at pos (top-left; align "center" makes pos the top-centre).
    With max_lines the last shown line ends in an ellipsis if text was cut. Returns the y below the last line."""
    color = FG if color is None else color
    line_h = line_h or int(size * 1.3)
    lines = wrap(s, size, max_w, bold)
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        if lines:
            lines[-1] = fit(lines[-1] + ELLIPSIS * 2, size, max_w, bold) if lines[-1] else ELLIPSIS
    x, y = pos
    for ln in lines:
        text(surf, ln, (x, y), size, color, bold, anchor="midtop" if align == "center" else "topleft")
        y += line_h
    return y


def text(surf, s, pos, size=20, color=FG, bold=False, anchor="topleft", shadow=False, alpha=None, max_w=None):
    """Draw text; anchor is a pygame.Rect attribute name ("center", "midtop", "topright"...). Returns the rect.
    max_w: cut the text with an ellipsis so it's never wider than that."""
    if max_w is not None:
        s = fit(s, size, max_w, bold)
    f = font(size, bold)
    img = f.render(str(s), True, color)
    if alpha is not None:
        img.set_alpha(alpha)
    r = img.get_rect(**{anchor: pos})
    if shadow:
        sh = f.render(str(s), True, (0, 0, 0))
        sh.set_alpha(150 if alpha is None else alpha * 150 // 255)
        surf.blit(sh, r.move(2, 2))
    surf.blit(img, r)
    return r


def panel(surf, rect, color=PANEL, radius=14, border=None):
    pygame.draw.rect(surf, color, rect, border_radius=radius)
    if border:
        pygame.draw.rect(surf, border, rect, 2, border_radius=radius)


def shade(surf, alpha=160):
    s = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    s.fill((0, 0, 0, alpha))
    surf.blit(s, (0, 0))


class Button:
    def __init__(self, rect, label, on_click=None, accent=False, size=20, enabled=True, sound="ui_click", bold=True):
        self.rect = pygame.Rect(rect)
        self.label, self.on_click, self.accent, self.size, self.bold = label, on_click, accent, size, bold
        self.enabled, self.sound = enabled, sound
        self.hover = False

    def draw(self, surf):
        if not self.enabled:
            col, fg = CARD, MUTED
        elif self.accent:
            col, fg = (ACCENT_HI if self.hover else ACCENT), (30, 24, 20)
        else:
            col, fg = (CARD_HI if self.hover else CARD), FG
        pygame.draw.rect(surf, col, self.rect, border_radius=10)
        size = fit_size(self.label, self.size, self.rect.w - 16, self.bold, max(11, self.size - 5))
        text(surf, self.label, self.rect.center, size, fg, bold=self.bold, anchor="center", max_w=self.rect.w - 12)

    def event(self, ev, audio=None):
        if ev.type == pygame.MOUSEMOTION:
            was = self.hover
            self.hover = self.rect.collidepoint(ev.pos)
            if self.hover and not was and self.enabled and audio:
                audio.play("ui_hover", volume=0.5)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.rect.collidepoint(ev.pos):
            if self.enabled and self.on_click:
                if audio and self.sound:
                    audio.play(self.sound)
                self.on_click()
            elif not self.enabled and audio:
                audio.play("ui_error", volume=0.6)
            return True
        return False


def sync_hover(buttons):
    """Buttons rebuilt every frame: take their hover state from where the mouse is now (no hover-sound spam)."""
    pos = pygame.mouse.get_pos()
    for b in buttons:
        b.hover = b.rect.collidepoint(pos)


class TextInput:
    def __init__(self, rect, value="", placeholder="", max_len=16, on_enter=None, size=22):
        self.rect = pygame.Rect(rect)
        self.value, self.placeholder, self.max_len = value, placeholder, max_len
        self.on_enter, self.size = on_enter, size
        self.focus = False
        self.blink = 0.0

    def draw(self, surf, dt=0.0):
        self.blink += dt
        pygame.draw.rect(surf, CARD_HI if self.focus else CARD, self.rect, border_radius=10)
        if self.focus:
            pygame.draw.rect(surf, ACCENT, self.rect, 2, border_radius=10)
        room = self.rect.w - 30
        if self.value:
            shown = self.value
            if width(shown, self.size) > room:       # typing past the edge: show the end, like a normal text box
                f = font(self.size)
                cut = 0
                while cut < len(shown) and f.size(ELLIPSIS + shown[cut:])[0] > room:
                    cut += 1
                shown = ELLIPSIS + shown[cut:]
        else:
            shown = fit(self.placeholder, self.size, room)
        r = text(surf, shown, (self.rect.x + 14, self.rect.centery), self.size, FG if self.value else MUTED,
                 anchor="midleft")
        if self.focus and int(self.blink * 2) % 2 == 0:
            x = r.right + 2 if self.value else self.rect.x + 14
            pygame.draw.line(surf, FG, (x, self.rect.centery - 11), (x, self.rect.centery + 11), 2)

    def event(self, ev):
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            was = self.focus
            self.focus = self.rect.collidepoint(ev.pos)
            if self.focus and not was:
                pygame.key.start_text_input()
            return self.focus
        if not self.focus:
            return False
        if ev.type == pygame.TEXTINPUT:
            room = self.max_len - len(self.value)
            if room > 0:
                self.value += ev.text[:room]
            return True
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_BACKSPACE:
                self.value = self.value[:-1]
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.on_enter:
                    self.on_enter(self.value)
            elif ev.key == pygame.K_ESCAPE:
                self.focus = False
                return True
            elif ev.key == pygame.K_v and ev.mod & pygame.KMOD_CTRL:
                try:
                    clip = pygame.scrap.get_text() if hasattr(pygame.scrap, "get_text") else ""
                except Exception:
                    clip = ""
                self.value = (self.value + (clip or "").strip())[:self.max_len]
            return True
        return False
