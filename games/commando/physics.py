"""physics.py - crab movement shared by the client (your own crab) and the server (bots): walk, jump, jetpack,
crouch, gravity, one-way platforms, 1-tile step-up and tile collisions."""
from .consts import (ACC_AIR, ACC_GROUND, CROUCH_WALK, FUEL_BURN, FUEL_MAX, FUEL_REFILL, GRAVITY, JET_ACC,
                     JET_MAX_UP, JUMP_V, MAX_FALL, MAX_SPEED, PH, PH_CROUCH, PW, TILE, WALK, WORLD_W)

JUMPED, LANDED, STEPPED, JET_START = 1, 2, 4, 8
HALF = PW / 2


class Body:
    __slots__ = ("x", "y", "vx", "vy", "ground", "crouch", "fuel", "jet", "drop", "land_v", "step_dy", "air_t")

    def __init__(self, x=0.0, y=0.0):
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0
        self.ground = False
        self.crouch = False
        self.fuel = FUEL_MAX
        self.jet = False
        self.drop = 0.0           # seconds left of falling through one-way platforms
        self.land_v = 0.0         # vertical speed at the last landing
        self.step_dy = 0.0        # last step-up height (for smoothing the drawing)
        self.air_t = 0.0

    def height(self):
        return PH_CROUCH if self.crouch else PH


def _hits(lv, x0, y0, x1, y1):
    sol = lv.sol
    for ty in range(int(y0 // TILE), int((y1 - 0.001) // TILE) + 1):
        for tx in range(int(x0 // TILE), int((x1 - 0.001) // TILE) + 1):
            if sol(tx, ty) == 1:
                return True
    return False


def step(b, lv, dt, left=False, right=False, jump=False, jet=False, down=False, slow=1.0):
    """Advance one body by dt. jump is an edge (pressed this step). Returns event bits."""
    ev = 0
    # crouch (only on the ground, and only stand up when there is room)
    want_crouch = down and b.ground
    if b.crouch and not want_crouch:
        if not _hits(lv, b.x - HALF, b.y - PH, b.x + HALF, b.y - PH_CROUCH):
            b.crouch = False
    elif want_crouch:
        b.crouch = True
    # walking
    move = (1 if right else 0) - (1 if left else 0)
    speed = (CROUCH_WALK if b.crouch else WALK) * slow
    target = move * speed
    acc = ACC_GROUND if b.ground else ACC_AIR
    if not b.ground and move == 0:
        acc *= 0.35                                  # keep momentum in the air
    if abs(b.vx) > speed + 1 and (move == 0 or (move > 0) == (b.vx > 0)):
        acc *= 0.45 if not b.ground else 1.0         # knockback fades slowly in the air
    dv = target - b.vx
    lim = acc * dt
    b.vx += lim if dv > lim else (-lim if dv < -lim else dv)
    # jump / drop through
    if jump and b.ground:
        if down and _on_platform(lv, b):
            b.drop = 0.3
            b.ground = False
        else:
            b.vy = -JUMP_V
            b.ground = False
            b.crouch = False
            ev |= JUMPED
    # jetpack
    was = b.jet
    if jet and b.fuel > 0 and not b.crouch:
        b.vy -= JET_ACC * dt
        if b.vy < -JET_MAX_UP:
            b.vy = -JET_MAX_UP
        b.fuel = max(0.0, b.fuel - FUEL_BURN * dt)
        b.jet = True
        b.ground = False
        if not was:
            ev |= JET_START
    else:
        b.jet = False
    b.vy = min(MAX_FALL, b.vy + GRAVITY * dt)
    if b.ground and not b.jet:
        b.fuel = min(FUEL_MAX, b.fuel + FUEL_REFILL * dt)
    if b.drop > 0:
        b.drop -= dt
    # clamp crazy speeds (explosions)
    if b.vx > MAX_SPEED:
        b.vx = MAX_SPEED
    elif b.vx < -MAX_SPEED:
        b.vx = -MAX_SPEED
    if b.vy < -MAX_SPEED:
        b.vy = -MAX_SPEED
    ev |= _move(b, lv, b.vx * dt, b.vy * dt)
    b.air_t = 0.0 if b.ground else b.air_t + dt
    return ev


def _on_platform(lv, b):
    ty = int(b.y // TILE)
    return any(lv.sol(tx, ty) == 2 for tx in (int((b.x - HALF + 1) // TILE), int((b.x + HALF - 1) // TILE)))


def _move(b, lv, dx, dy):
    ev = 0
    h = b.height()
    b.step_dy = 0.0
    # split into steps no longer than 10 px so nothing tunnels
    n = int(max(abs(dx), abs(dy)) // 10) + 1
    sx, sy = dx / n, dy / n
    was_ground = b.ground
    b.ground = False
    for _ in range(n):
        # ---- horizontal
        if sx:
            nx = b.x + sx
            if nx < HALF:
                nx, b.vx = HALF, 0.0
            elif nx > WORLD_W - HALF:
                nx, b.vx = WORLD_W - HALF, 0.0
            if _hits(lv, nx - HALF, b.y - h, nx + HALF, b.y):
                # 1-tile step-up when walking on the ground
                stepped = False
                if was_ground or b.ground:
                    up = b.y - TILE
                    top_tile = int((b.y - 0.001) // TILE) * TILE
                    if b.y - top_tile <= TILE + 0.01:
                        up = top_tile
                        if not _hits(lv, nx - HALF, up - h, nx + HALF, up):
                            b.step_dy += b.y - up
                            b.y = up
                            b.x = nx
                            stepped = True
                            ev |= 4
                if not stepped:
                    if sx > 0:
                        b.x = int((nx + HALF) // TILE) * TILE - HALF - 0.01
                    else:
                        b.x = (int((nx - HALF) // TILE) + 1) * TILE + HALF + 0.01
                    b.vx = 0.0
                    sx = 0.0
            else:
                b.x = nx
        # ---- vertical
        if sy:
            ny = b.y + sy
            if sy > 0:
                landed = False
                if _hits(lv, b.x - HALF, ny - h, b.x + HALF, ny):
                    ny = int(ny // TILE) * TILE
                    landed = True
                elif b.drop <= 0:
                    # one-way platforms: only when crossing the top edge from above
                    row = int(ny // TILE)
                    top = row * TILE
                    if b.y <= top + 0.01 and ny >= top:
                        for tx in range(int((b.x - HALF) // TILE), int((b.x + HALF - 0.001) // TILE) + 1):
                            if lv.sol(tx, row) == 2:
                                ny = top
                                landed = True
                                break
                b.y = ny
                if landed:
                    if not was_ground:
                        b.land_v = b.vy
                        ev |= LANDED
                    b.vy = 0.0
                    b.ground = True
                    sy = 0.0
            else:
                if _hits(lv, b.x - HALF, ny - h, b.x + HALF, ny):
                    ny = (int((ny - h) // TILE) + 1) * TILE + h
                    b.vy = 0.0
                    sy = 0.0
                if ny - h < 0:
                    ny = h
                    b.vy = max(0.0, b.vy)
                b.y = ny
    if not b.ground and b.vy >= 0:
        # standing still on a floor: probe 1 px below
        if _hits(lv, b.x - HALF, b.y, b.x + HALF, b.y + 1):
            b.ground = True
            if not was_ground:
                b.land_v = b.vy
                ev |= LANDED
            b.vy = 0.0
        elif b.drop <= 0 and abs(b.y - round(b.y / TILE) * TILE) < 0.02:
            row = int(round(b.y / TILE))
            for tx in range(int((b.x - HALF) // TILE), int((b.x + HALF - 0.001) // TILE) + 1):
                if lv.sol(tx, row) == 2:
                    b.ground = True
                    b.vy = 0.0
                    break
    return ev


def place_free(lv, x, y):
    """Is a standing crab at feet (x, y) clear of solid tiles?"""
    return not _hits(lv, x - HALF, y - PH, x + HALF, y)
