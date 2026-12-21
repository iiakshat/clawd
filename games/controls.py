"""controls.py - remappable controls. Each action has up to 2 bindings: key names ("a", "left", "space",
"left shift"), mouse buttons ("mouse1" left, "mouse2" middle, "mouse3" right) or the wheel ("wheelup"/"wheeldown").

    c = Controls("commando", META["actions"], saved)
    c.down("left")            held right now?
    c.pressed(ev, "fire")     is this event a press of that action?
    c.released(ev, "fire")
    c.label("fire")           "Mouse 1 / F" for help text
"""
import pygame

WHEEL = {"wheelup", "wheeldown"}


def binding_of_event(ev):
    """The binding name a press event stands for, or None."""
    if ev.type == pygame.KEYDOWN:
        return pygame.key.name(ev.key) or None
    if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (1, 2, 3, 4, 5):
        return f"mouse{ev.button}" if ev.button <= 3 else None
    if ev.type == pygame.MOUSEWHEEL:
        return "wheelup" if ev.y > 0 else "wheeldown"
    return None


def pretty(b):
    if not b:
        return "-"
    if b.startswith("mouse"):
        return {"mouse1": "Left click", "mouse2": "Middle click", "mouse3": "Right click"}.get(b, b)
    if b in WHEEL:
        return "Wheel up" if b == "wheelup" else "Wheel down"
    return b.upper() if len(b) == 1 else b.title()


class Controls:
    def __init__(self, game_id, actions, saved=None):
        self.game_id = game_id
        self.actions = [(a, label) for a, label, _d in actions]
        self.defaults = {a: list(d)[:2] for a, _l, d in actions}
        self.binds = {a: list(d) for a, d in self.defaults.items()}
        for a, b in (saved or {}).items():
            if a in self.binds and isinstance(b, list):
                self.binds[a] = [x for x in b if isinstance(x, str)][:2]
        self._codes = {}
        self.rebuild()

    def rebuild(self):
        self._codes = {}
        for a, bs in self.binds.items():
            codes = []
            for b in bs:
                if b.startswith("mouse") or b in WHEEL:
                    continue
                try:
                    codes.append(pygame.key.key_code(b))
                except (ValueError, pygame.error):
                    pass
            self._codes[a] = codes

    def to_save(self):
        return {a: list(b) for a, b in self.binds.items() if b != self.defaults.get(a)}

    def set(self, action, slot, binding):
        """Bind slot 0/1 of an action (binding None/"" clears it). The same input is removed from other actions."""
        if binding:
            for a, bs in self.binds.items():
                if a != action and binding in bs:
                    bs.remove(binding)
        bs = list(self.binds.get(action, []))
        if slot < len(bs):
            if binding:
                bs[slot] = binding
            else:
                del bs[slot]
        elif binding:
            bs.append(binding)
        self.binds[action] = list(dict.fromkeys(bs))[:2]
        self.rebuild()

    def reset(self):
        self.binds = {a: list(d) for a, d in self.defaults.items()}
        self.rebuild()

    def down(self, action):
        keys = pygame.key.get_pressed()
        for code in self._codes.get(action, ()):
            try:
                if keys[code]:
                    return True
            except IndexError:
                pass
        buttons = None
        for b in self.binds.get(action, ()):
            if b.startswith("mouse"):
                if buttons is None:
                    buttons = pygame.mouse.get_pressed(3)
                i = int(b[5:]) - 1
                if 0 <= i < 3 and buttons[i]:
                    return True
        return False

    def pressed(self, ev, action):
        b = binding_of_event(ev)
        return b is not None and b in self.binds.get(action, ())

    def released(self, ev, action):
        if ev.type == pygame.KEYUP:
            b = pygame.key.name(ev.key)
        elif ev.type == pygame.MOUSEBUTTONUP and ev.button <= 3:
            b = f"mouse{ev.button}"
        else:
            return False
        return b in self.binds.get(action, ())

    def label(self, action):
        bs = self.binds.get(action, [])
        return " / ".join(pretty(b) for b in bs) if bs else "unbound"
