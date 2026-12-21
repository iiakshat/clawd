"""consts.py - numbers shared by the Clawd Commandos server and client: world size, crab physics, weapons."""

TILE = 24
MAP_W, MAP_H = 216, 60
WORLD_W, WORLD_H = MAP_W * TILE, MAP_H * TILE

# ---- crab body (x, y = the feet, centre bottom)
PW = 26                 # collision width
PH = 32                 # collision height standing
PH_CROUCH = 22
HB_W = 30               # hit box width (a little wider than the collision box)
HEAD = 12               # top pixels of the hit box that count as the head (standing)
HEAD_CROUCH = 9
GUN_X = 10              # shoulder: in front of the body centre
GUN_Y = 14              # shoulder height above the feet (standing)
GUN_Y_CROUCH = 9

GRAVITY = 1500.0
WALK = 235.0
CROUCH_WALK = 105.0
ACC_GROUND = 2300.0
ACC_AIR = 1300.0
JUMP_V = 565.0
JET_ACC = 2750.0
JET_MAX_UP = 390.0
MAX_FALL = 980.0
FUEL_MAX = 100.0
FUEL_BURN = 33.0        # per second of thrust (= 3 s of flight)
FUEL_REFILL = 60.0      # per second while standing
MAX_SPEED = 1400.0

HP_MAX = 100
ARMOR_MAX = 100
ARMOR_ABSORB = 0.6
RESPAWN = 3.0
PROTECT = 2.0
NADES_START = 2
NADES_MAX = 4
COUNTDOWN = 3.0
END_SHOW = 5.0          # seconds of the end-of-match moment before room.end()

# ---- weapons
# kind: hit (hitscan bullets), beam (piercing hitscan), proj (rocket / grenade shell), flame
# rate: shots per second; spread: degrees (half cone); mag/reserve (-1 = endless); reload: seconds
# hs: headshot multiplier; range: px; tier: how much bots want it
WEAPONS = {
    "pi": dict(name="Pistol", kind="hit", rate=4.6, dmg=22, spread=1.8, mag=12, reserve=-1, reload=1.0,
               range=1300, hs=1.6, recoil=5, kick=1.0, auto=False, sound="pistol", speed=3200, tier=0,
               tracer=(255, 226, 150), shell=True, shake=1.5),
    "sm": dict(name="SMG", kind="hit", rate=13.0, dmg=12, spread=5.0, mag=32, reserve=128, reload=1.5,
               range=900, hs=1.5, recoil=2.5, kick=0.6, auto=True, sound="smg", speed=3000, tier=2,
               tracer=(255, 214, 120), shell=True, shake=1.2),
    "ar": dict(name="Assault Rifle", kind="hit", rate=9.5, dmg=17, spread=2.4, mag=30, reserve=120, reload=1.8,
               range=1600, hs=1.7, recoil=3, kick=0.8, auto=True, sound="rifle", speed=3600, tier=3,
               tracer=(255, 236, 160), shell=True, shake=1.8),
    "sg": dict(name="Shotgun", kind="hit", rate=1.25, dmg=12, pellets=8, spread=11.0, mag=6, reserve=24,
               reload=2.0, range=560, hs=1.3, recoil=12, kick=3.5, auto=False, sound="shotgun", speed=2600,
               tier=3, tracer=(255, 200, 120), shell=True, shake=5.0),
    "sn": dict(name="Sniper", kind="hit", rate=0.8, dmg=85, spread=5.0, spread_zoom=0.25, mag=5, reserve=15,
               reload=2.4, range=3400, hs=2.0, recoil=14, kick=4.0, auto=False, sound="sniper", speed=6000,
               tier=4, tracer=(200, 240, 255), shell=True, shake=6.0),
    "rl": dict(name="Rocket Launcher", kind="proj", proj="rk", rate=0.85, dmg=120, radius=140, spread=0.6,
               mag=1, reserve=5, reload=1.6, speed=860, hs=1.0, recoil=10, kick=4.0, auto=False,
               sound="rocket_fire", tier=5, shake=4.0),
    "gl": dict(name="Grenade Launcher", kind="proj", proj="gl", rate=1.7, dmg=90, radius=115, spread=1.5,
               mag=6, reserve=18, reload=2.4, speed=760, hs=1.0, recoil=7, kick=2.5, auto=False,
               sound="grenade_throw", tier=4, fuse=1.6, shake=3.0),
    "ft": dict(name="Flamethrower", kind="flame", rate=20.0, dmg=4, spread=7.0, mag=100, reserve=100,
               reload=2.2, range=330, speed=560, hs=1.0, recoil=0.5, kick=0.2, auto=True, sound="flamethrower",
               tier=3, shake=0.4),
    "mg": dict(name="Minigun", kind="hit", rate=22.0, dmg=9, spread=6.0, mag=150, reserve=150, reload=3.0,
               range=1100, hs=1.4, recoil=1.5, kick=0.5, auto=True, sound="minigun", speed=3400, tier=5,
               spin=0.55, slow=0.7, tracer=(255, 220, 130), shell=True, shake=1.4),
    "lz": dict(name="Laser Rifle", kind="beam", rate=1.5, dmg=58, spread=0.5, mag=8, reserve=16, reload=2.0,
               range=2600, hs=1.5, recoil=4, kick=1.5, auto=False, sound="laser", speed=0, tier=4,
               tracer=(120, 255, 240), shake=2.5),
}
WEAPON_IDS = list(WEAPONS)
FLAME_LIFE = 0.55
BURN_TIME = 3.0
BURN_DPS = 9.0

MELEE_RANGE = 46
MELEE_DMG = 55
MELEE_BACKSTAB = 200
MELEE_COOLDOWN = 0.55

NADE = dict(dmg=110, radius=150, fuse=2.4, speed_min=330, speed_max=900)
BARREL = dict(hp=30, dmg=95, radius=130, respawn=25.0, w=22, h=30)

# projectile kinds: rk rocket, gl launcher shell, fr frag grenade
PROJ = {
    "rk": dict(grav=0.0, bounce=0.0, life=4.0, r=5),
    "gl": dict(grav=1100.0, bounce=0.55, life=1.6, r=5),
    "fr": dict(grav=1300.0, bounce=0.5, life=2.4, r=5),
}

ITEM_RESPAWN = {"hp": 20.0, "ar": 30.0, "gr": 25.0, "w": 22.0}
HEAVY = {"rl", "mg", "lz", "sn"}
DROP_TTL = 15.0

TEAM_COL = {1: (232, 72, 64), 2: (72, 140, 240)}
TEAM_NAME = {1: "Red", 2: "Blue"}

BOT_NAMES = ["Pinchy", "Clacker", "Barnacle", "Sandy", "Krill", "Shelly", "Scuttle", "Bubbles", "Snapper",
             "Coral", "Tidepool", "Nibbles"]
BOT_SKILL = {
    # reaction s, aim error deg, turn speed deg/s, fire hold chance, nade chance per s
    "easy": dict(react=0.75, err=9.0, turn=220, burst=0.55, nade=0.03, see=900),
    "normal": dict(react=0.42, err=5.0, turn=420, burst=0.8, nade=0.06, see=1100),
    "hard": dict(react=0.2, err=2.4, turn=800, burst=1.0, nade=0.1, see=1350),
}

STREAKS = {5: "Rampage!", 8: "Unstoppable!", 12: "Godlike!"}
MULTI = {2: "Double kill!", 3: "Triple kill!", 4: "Quad kill!", 5: "Mega kill!"}
MULTI_WINDOW = 4.0
ASSIST_MIN = 25
ASSIST_WINDOW = 8.0

# state flags (client -> server -> other clients)
F_LEFT, F_CROUCH, F_JET, F_GROUND, F_FIRE, F_DEAD, F_PROT, F_BURN, F_RELOAD, F_ZOOM = (
    1, 2, 4, 8, 16, 32, 64, 128, 256, 512)
