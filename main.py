"""
BEAT THE BELL  -  a hand-inked 1930s-cartoon platformer made with 100% Python + tkinter.
No image files, no game engine: every character is vector shapes with boiling ink outlines.

Run:      python beat_the_bell.py
Controls: LEFT/RIGHT or A/D = move | SPACE/UP/W = jump (hold = higher) | P = pause | ENTER = confirm
          M = music on/off | N = sound effects on/off | D = difficulty (title) | LEFT/RIGHT = level select (title)
          C = change uniform (title): male / female student uniform or PE uniform
          H = how to play guide (title)
          F11 = toggle fullscreen | ESC = leave fullscreen
          Mouse/touch: left quarter = left, next quarter = right, right half = run + jump
Optional: pip install pygame  ->  lag-free audio, real volume control and gamepad support (works without it).
Goal:     find your ID, then reach the classroom door before the bell rings!

Sounds:   put your own .wav files in a "sounds" folder next to this script. They replace the built-in ones:
            bark.wav, bark2.wav          -> level 1 dog barks
            school1..4.wav               -> level 2 background loop (10.4 s chunks)
            room1..4.wav                 -> level 3 background loop (10.4 s chunks)
"""
import tkinter as tk
import math, random, time, os, sys, struct, wave, tempfile, shutil, subprocess, json, threading
from types import SimpleNamespace as NS
from functools import lru_cache

W, H, GY = 800, 480, 400            # window width/height, ground height
FONT = "Courier New"

# ---- tuning knobs
DT = 1 / 60                                  # fixed physics step (seconds)
SPEED, BOOST = 3.4, 1.45                     # run speed, coffee multiplier
JUMP_V, AIR_JUMP_V = -12.8, -11.2            # jump / spring-shoes jump velocity
GRAV, MAX_FALL, COYOTE = 0.62, 14, 0.1       # gravity, terminal velocity, coyote time (s)
SHORT_HOP, STOMP_BOUNCE = -4.5, -9.5         # released-early jump cap, bounce after a stomp
PUDDLE_COST, STOMP_SCORE = 3, 100            # seconds lost in a puddle, points per stomp
DROP_COST = 2                                # seconds lost when something drops on you
JUMP_BUFFER = .1                             # a jump pressed up to this long (s) before landing still counts
KEY_RELEASE_DELAY = 30 if sys.platform.startswith("linux") else 8   # ms before a released key stops counting (X11 auto-repeat fakes
                                             # release+press pairs; elsewhere a short delay is plenty and keeps movement snappy)
SNAP_DIST = 80                               # px: a bigger jump between two physics steps (respawn...) is never blended
ADAPTIVE_FX = True                           # slow machine / big screen: shed film grain, then vignette, to hold 60 fps
SFX_VOL, AMB_VOL = .35, .25                   # built-in (synthesised) sound effects / ambient sounds volume (0 to 1)
                                             # your own .wav files in sounds/ are NOT affected: they always play at full volume
MENU_MUSIC_VOL, PLAY_MUSIC_VOL, WIN_MUSIC_VOL = .3, .18, 1.0   # background music on menus / during levels / win screen
DIFFS = [dict(name="EASY", lives=5, time=1.3, spd=.8),
         dict(name="NORMAL", lives=3, time=1.0, spd=1.0),
         dict(name="HARD", lives=2, time=.85, spd=1.25)]
SAVE_FILE = os.path.join(os.path.expanduser("~"), ".beat_the_bell.json")
SOUND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")   # your own .wav files go here

# ------------------------------------------------------------------ LEVELS
def row(x, y, n, g=34):
    return [(x + i * g, y) for i in range(n)]


def arc(x, y, n, w=120, h=60):
    return [(x + i * w / (n - 1), y - h * math.sin(math.pi * i / (n - 1))) for i in range(n)]


LEVELS = [
    dict(name="DAWN STREET", time=55, len=3000,
         intro="The bell rings in {t} seconds!|Find your ID, then run to Room 101.",
         ground=[(0, 800), (900, 1500), (1600, 2300), (2400, 3000)],
         plats=[(300, 320, 110), (520, 260, 110), (1050, 320, 120), (1230, 260, 110), (1700, 320, 120),
                (1900, 260, 110), (2520, 320, 120)],
         en=[("dog", 600, 450, 780, None), ("dog", 1100, 1000, 1450, None), ("pigeon", 1750, 1650, 2000, 250),
             ("dog", 1950, 1700, 2250, None), ("dog", 2650, 2450, 2900, None)],
         pud=[(700, 50), (1380, 50), (2100, 50), (2700, 50)],
         coins=row(320, 285, 3) + row(545, 225, 3) + arc(790, 360, 4) + row(1070, 285, 3) + row(1250, 225, 3)
         + arc(1490, 360, 4) + row(1720, 285, 3) + row(1920, 225, 3) + arc(2290, 360, 4) + row(2540, 285, 3)
         + row(150, 360, 4) + row(1525, 295, 2) + row(2325, 335, 2),
         cups=[(560, 222)], id=(1260, 222), chk=[0, 900, 1600, 2400],
         mov=[("h", 805, 330, 90, 90, 1.1), ("fall", 1510, 335, 80, 0, 0), ("v", 2310, 380, 80, 80, 1.0)],
         pw=[(2000, 365, "dj")]),
    dict(name="CAMPUS GROUNDS", time=60, len=3600,
         intro="Watch out for runaway students!|No ID, no entry. Find it first!",
         ground=[(0, 700), (800, 1300), (1420, 2000), (2120, 2700), (2800, 3600)],
         plats=[(250, 320, 110), (450, 260, 100), (900, 330, 100), (1050, 270, 100), (1500, 320, 110),
                (1680, 260, 100), (1850, 320, 100), (2200, 320, 110), (2380, 260, 100), (2900, 320, 110),
                (3100, 260, 110)],
         en=[("student", 500, 350, 680, None), ("student", 1000, 820, 1280, None), ("pigeon", 1600, 1450, 1950, 250),
             ("student", 2300, 2150, 2680, None), ("pigeon", 2500, 2300, 2700, 230), ("student", 3000, 2830, 3300, None),
             ("student", 3300, 3150, 3500, None)],
         pud=[(420, 50), (1150, 50), (1900, 50), (2550, 50), (3400, 50)],
         coins=row(260, 285, 3) + row(460, 225, 3) + arc(690, 360, 4, 130) + row(910, 295, 3) + row(1060, 235, 3)
         + arc(1290, 360, 4, 140) + row(1510, 285, 3) + row(1690, 225, 3) + row(1860, 285, 3)
         + arc(1990, 360, 4, 140) + row(2210, 285, 3) + row(2390, 225, 3) + arc(2690, 360, 4, 130)
         + row(2910, 285, 3) + row(3110, 225, 3) + row(1315, 295, 2) + row(2715, 295, 2),
         cups=[(470, 222), (2410, 222)], id=(1070, 232), chk=[0, 800, 1420, 2120, 2800],
         mov=[("h", 705, 340, 90, 90, 1.2), ("fall", 1310, 335, 80, 0, 0), ("v", 2010, 380, 80, 90, 1.0),
              ("fall", 2710, 335, 80, 0, 0)],
         pw=[(2500, 365, "dj")]),
    dict(name="HALLWAY RUSH", time=60, len=3800,
         intro="Dodgeballs and paper planes!|Stomp the Principal 3 times!",
         ground=[(0, 3800)],
         plats=[(250, 320, 110), (420, 260, 100), (800, 330, 100), (950, 270, 100), (1450, 320, 110),
                (1600, 260, 100), (2000, 320, 110), (2200, 260, 110), (2650, 320, 110), (2800, 260, 100),
                (3300, 320, 110), (3480, 260, 100)],
         en=[("ball", 450, 300, 580, None), ("ball", 900, 740, 1230, None), ("plane", 1000, 780, 1230, 240),
             ("ball", 1550, 1390, 1780, None), ("plane", 1650, 1400, 1780, 230), ("ball", 2100, 1950, 2430, None),
             ("plane", 2300, 1950, 2430, 230), ("ball", 2750, 2590, 3080, None), ("ball", 3300, 3240, 3500, None),
             ("plane", 3400, 3240, 3780, 230), ("ball", 3650, 3500, 3780, None),
             ("janitor", 1700, 1480, 1760, None), ("janitor", 2900, 2700, 3050, None),
             ("principal", 3540, 3400, 3640, None)],
         pud=[],
         slip=[(350, 50), (1000, 50), (1500, 50), (2150, 50), (2900, 50), (3550, 50)],
         coins=row(260, 285, 3) + row(430, 225, 3) + arc(610, 360, 4) + row(810, 295, 3) + row(960, 235, 3)
         + arc(1260, 360, 4) + row(1460, 285, 3) + row(1610, 225, 3) + arc(1810, 360, 4) + row(2010, 285, 3)
         + row(2210, 225, 3) + arc(2460, 360, 4) + row(2660, 285, 3) + row(2810, 225, 3) + arc(3110, 360, 4)
         + row(3310, 285, 3) + row(3490, 225, 3) + row(1265, 295, 2) + row(2465, 295, 2),
         cups=[(440, 222), (2230, 222)], id=(970, 232), chk=[0, 720, 1370, 1930, 2570, 3220],
         mov=[("h", 610, 340, 90, 90, 1.3), ("v", 1810, 380, 80, 90, 1.0),
              ("h", 3110, 340, 90, 90, 1.3)],
         pw=[(1100, 365, "dj")]),
]

THEMES = [
    dict(sky=["#df6f86", "#e98796", "#f2a09b", "#f7b9a4", "#fad2b0", "#fbe4c2"], void="#2e211b"),   # dawn pink
    dict(sky=["#6aaed6", "#86c0e0", "#a9d3e4", "#cfe3e0", "#ecead2", "#f7ebc8"], void="#2e211b"),   # sunny
    dict(sky=["#efdcb0", "#ecd8a6"], void="#2e211b"),                                               # corridor wall
]
STOMP = ["Sorry po! Excuse me!", "Boink! Not today!", "Stomped it, still on time!", "Move, I'm LATE!"]
HURT = dict(dog="A stray dog chased you! -1 excuse", pigeon="Pigeon attack! -1 excuse",
            ball="Dodgeball to the face! -1 excuse", plane="Paper plane! Who threw that?",
            pit="You fell in a manhole!", time="THE BELL RANG! You're LATE!",
            student="A running student bumped you! -1 excuse",
            janitor="Mop attack! -1 excuse", principal="THE PRINCIPAL! -1 excuse")


# ------------------------------------------------------------------ SOUND
# All audio is synthesised in code (square/triangle waves) -> no sound files needed.
# Any .wav in the sounds/ folder with a matching name replaces the synthesised one.
# Music: quiet on title/intro, even quieter while playing a level, full volume on the win screen.
SR = 22050


def _osc(kind, ph):
    f = ph % 1.0
    if kind == "sq":
        return 1.0 if f < .5 else -1.0
    if kind == "tri":
        return 4 * abs(f - .5) - 1
    if kind == "noise":
        return random.uniform(-1, 1)
    return math.sin(2 * math.pi * f)


def note(freq, dur, kind="sq", vol=.3, end=None):
    n, ph, end = int(SR * dur), 0.0, (freq if end is None else end)
    out = []
    for i in range(n):
        ph += (freq + (end - freq) * i / n) / SR
        env = min(1.0, i / (SR * .004)) * (1 - i / n) ** .6
        out.append(_osc(kind, ph) * vol * env if freq else 0.0)
    return out


def seq(*notes):
    out = []
    for n in notes:
        out += note(*n)
    return out


def hz(m):
    return 440 * 2 ** ((m - 69) / 12)


def tune(lead, bass, step, k=1.0):         # lead (square) + bass (triangle) + light hi-hat; 0 = rest
    out = []
    for i, (l, b) in enumerate(zip(lead, bass)):
        a = note(hz(l) if l else 0, step, "sq", .13 * k)
        c = note(hz(b) if b else 0, step, "tri", .3 * k)
        h = note(1, step * .25, "noise", .05 * k) if i % 2 else []
        h = h + [0.0] * (len(a) - len(h))
        out += [x + y + z for x, y, z in zip(a, c, h)]
    return out


def music_intro(k=1.0):                                 # "Morning March": bouncy F - Dm - Bb - C loop
    lead = [69, 0, 72, 0, 77, 0, 72, 69,  74, 0, 77, 0, 81, 0, 77, 74,
            70, 0, 74, 0, 77, 74, 70, 74,  72, 0, 76, 0, 79, 76, 72, 0]
    bass = [41, 0, 48, 0, 41, 0, 48, 0,  38, 0, 45, 0, 38, 0, 45, 0,
            46, 0, 53, 0, 46, 0, 53, 0,  48, 0, 55, 0, 48, 0, 55, 0]
    return tune(lead, bass, .16, k)


def music_win():                                   # triumphant fanfare-arpeggio in C - G - Am - F/G
    lead = [72, 76, 79, 84, 79, 76, 79, 84,  71, 74, 79, 83, 79, 74, 79, 83,
            69, 72, 76, 81, 76, 72, 76, 81,  77, 81, 84, 89, 79, 83, 86, 91]
    bass = [48, 0, 55, 0, 48, 0, 55, 0,  43, 0, 50, 0, 43, 0, 50, 0,
            45, 0, 52, 0, 45, 0, 52, 0,  41, 0, 48, 0, 43, 0, 50, 0]
    return tune(lead, bass, .14)


VOW = ((700, 1200), (500, 1800), (300, 2300), (500, 900), (350, 800))   # vowel formants


def norm(x, vol):                                 # scale to a volume and fade the edges (no clicks)
    m = max(abs(v) for v in x) or 1.0
    y = [v / m * vol for v in x]
    for k in range(min(300, len(y) // 2)):
        g = k / 300
        y[k] *= g
        y[-1 - k] *= g
    return y


def voice(dur, f0, soft=False):                   # babble: syllables shaped by two vowel resonators
    n, i, ph = int(SR * dur), 0, 0.0
    out = [0.0] * n
    while i < n:
        syl = int(SR * random.uniform(.12, .26 if soft else .2))
        gap = int(SR * random.uniform(.03, .12))
        if random.random() < .15:
            gap += int(SR * random.uniform(.25, .5))          # pause between phrases
        pitch = f0 * random.uniform(.85, 1.25)
        coef = [(2 * .97 * math.cos(2 * math.pi * fr / SR), -.97 * .97) for fr in random.choice(VOW)]
        y = [[0.0, 0.0], [0.0, 0.0]]
        for k in range(min(syl, n - i)):
            ph += pitch / SR
            x = ((ph % 1.0) * 2 - 1) * .1
            v = 0.0
            for j in range(2):
                yn = x + coef[j][0] * y[j][0] + coef[j][1] * y[j][1]
                y[j][1], y[j][0] = y[j][0], yn
                v += yn
            out[i + k] = v * math.sin(math.pi * k / syl)
        i += syl + gap
    return out


def crowd(dur, f0s):                              # several people chatting at once
    voices = [voice(dur, f) for f in f0s]
    return norm([sum(v[i] for v in voices) for i in range(len(voices[0]))], .14)


def teacher(dur, f0):                             # one voice, muffled like it's behind a classroom wall
    y, out = 0.0, []
    for v in voice(dur, f0, True):
        y += .3 * (v - y)
        out.append(y)
    return norm(out, .1)


def car(dur):                                     # vehicle passing by: rumble + doppler pitch drop
    n, ph, y, out = int(SR * dur), 0.0, 0.0, []
    for i in range(n):
        t = i / n
        ph += (95 - 45 * t) / SR
        x = ((ph % 1.0) * 2 - 1) * .7 + random.uniform(-1, 1) * .5
        y += .1 * (x - y)
        out.append(y * math.sin(math.pi * t) ** 1.5)
    return norm(out, .22)


def crow():                                       # simple synthesised fallback if no rooster .wav is provided
    return seq((500, .12, "sq", .12, 850), (0, .04, "sq", 0), (650, .18, "sq", .12, 1100),
               (900, .4, "sq", .12, 450), (700, .15, "sq", .1, 500))


SFX = dict(
    jump=lambda: seq((300, .15, "sq", .25, 750)),
    coin=lambda: seq((988, .07, "sq", .25), (1319, .2, "sq", .25)),
    stomp=lambda: seq((260, .12, "sq", .3, 70)),
    hurt=lambda: seq((420, .35, "sq", .3, 100)),
    heartbeat=lambda: seq((82, .18, "sin", .4, 45), (0, .22, "sin", 0),
                          (92, .18, "sin", .4, 50), (0, .6, "sin", 0)),
    splash=lambda: seq((1, .25, "noise", .3)),
    cup=lambda: seq(*[(f, .07, "sq", .25) for f in (523, 659, 784, 1047)]),
    id=lambda: seq(*[(f, .09, "sq", .25) for f in (659, 784, 1047)]),
    life=lambda: seq(*[(f, .07, "sq", .25) for f in (523, 659, 784, 1047, 1319)]),
    nope=lambda: seq((200, .12, "sq", .3), (0, .05, "sq", 0), (160, .18, "sq", .3)),
    tick=lambda: seq((1100, .05, "sq", .2)),
    bell=lambda: seq((880, .45, "sin", .5), (660, .7, "sin", .5)),
    start=lambda: seq(*[(f, .1, "sq", .25) for f in (392, 523, 659, 784)]),
    clear=lambda: seq(*[(f, d, "sq", .25) for f, d in ((523, .1), (523, .1), (523, .1), (659, .25),
                                                       (523, .1), (659, .1), (784, .45))]),
    celebrate=music_win,
    over=lambda: seq(*[(f, .28, "tri", .45) for f in (392, 330, 262, 196)]),
    pow=lambda: seq(*[(f, .06, "sq", .25) for f in (392, 523, 659, 784, 1047)]),
    pop=lambda: seq((700, .12, "sq", .25, 200)),
    # ambient (kept quiet on purpose)
    bark=lambda: seq((380, .09, "sq", .12, 200), (0, .08, "sq", 0), (340, .12, "sq", .12, 160)),
    bark2=lambda: seq((300, .1, "sq", .12, 170), (0, .07, "sq", 0), (320, .09, "sq", .12, 180),
                      (0, .07, "sq", 0), (280, .13, "sq", .12, 140)),
    talk1=lambda: crowd(2.4, (110, 170, 230)),
    talk2=lambda: crowd(2.0, (125, 190, 260)),
    car=lambda: car(2.8),
    horn=lambda: seq((420, .16, "sq", .1), (0, .07, "sq", 0), (420, .22, "sq", .1)),
    teach1=lambda: teacher(3.0, 125),
    teach2=lambda: teacher(2.6, 190),
    rooster=crow, rooster2=crow, rooster3=crow,
)


ROOSTERS = ("rooster", "rooster2", "rooster3")
BEDS = {1: ("school1", "school2", "school3", "school4"),      # level 2: school-yard background, chunks overlap 0.4 s
        2: ("room1", "room2", "room3", "room4")}              # level 3: classroom / hallway background
BED_STEP = 10.0                                               # seconds between chunk starts (chunks are 10.4 s long)
SFX.update({n: (lambda: [0.0] * SR) for names in BEDS.values() for n in names})   # silent fallback if sounds/ is missing
AMBIENT = ("bark", "bark2", "talk1", "talk2", "car", "horn", "teach1", "teach2") + ROOSTERS + tuple(n for names in BEDS.values() for n in names)
TRACKS = ("music", "music_low", "win")


class Sound:
    """Audio backends, best first: pygame.mixer (optional: pip install pygame) -> Windows MCI -> afplay/paplay/aplay.
    The sound files are synthesised on a background thread the first time (the loading screen shows progress)."""

    def __init__(self):
        self.ok, self.kind, self.pg, self.cmd, self.proc = False, "", None, None, None
        self.music_on, self.sfx_on = True, True
        self.track, self.vol, self.playing, self.last_sfx = None, 1.0, None, 0.0
        self.amb_procs = []                               # external-player processes of ambient sounds (so they can be stopped)
        self.heartbeat_channel, self.heartbeat_proc = None, None
        self.low_health = False
        self.names = list(SFX) + list(TRACKS)
        self.done, self.total, self.state = 0, len(self.names), "building"
        self.dir = os.path.join(tempfile.gettempdir(), "beat_the_bell_snd_v5")
        try:
            os.makedirs(self.dir, exist_ok=True)
        except Exception:
            pass
        if all(os.path.exists(self.gen(n)) for n in self.names):
            self.done, self.state = self.total, "built"
        else:
            threading.Thread(target=self._build, daemon=True).start()

    def gen(self, n):                                     # where the built-in synthesised file lives
        return os.path.join(self.dir, n + ".wav")

    def path(self, n):                                    # what actually gets played: your file in sounds/ wins
        mine = os.path.join(SOUND_DIR, n + ".wav")
        return mine if os.path.exists(mine) else self.gen(n)

    def vol_for(self, n):                                 # your own .wav = untouched (1.0); built-in sounds are lowered
        if n == "heartbeat":
            return 1.0
        if os.path.exists(os.path.join(SOUND_DIR, n + ".wav")):
            return 1.0
        return AMB_VOL if n in AMBIENT else SFX_VOL

    def save(self, n, samples):
        tmp = self.gen(n) + ".tmp"                       # write + rename so a half-written file is never used
        with wave.open(tmp, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, x)) * 32000)) for x in samples))
        os.replace(tmp, self.gen(n))

    def _build(self):                                     # runs on a worker thread
        try:
            for name, fn in SFX.items():
                self.save(name, fn())
                self.done += 1
            m = music_intro()
            self.save("music", m)
            self.save("music_low", [x * .35 for x in m])   # quiet copy for the fallback backends
            self.save("win", music_win())
            self.done += 3
        except Exception:
            pass
        self.state = "built"

    def poll(self):                                       # call from the main thread; True once audio is ready
        if self.state == "built":
            self._setup()
            self.state = "ready"
        return self.state == "ready"

    def _setup(self):
        try:                                              # 1) pygame.mixer: low latency, real volume control
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
            import pygame
            pygame.mixer.pre_init(SR, -16, 1, 512)
            pygame.mixer.init()
            pygame.mixer.set_num_channels(24)
            pygame.mixer.set_reserved(1)                  # channel 0 is kept for the music
            self.mch = pygame.mixer.Channel(0)
            self.clips = {n: pygame.mixer.Sound(self.path(n)) for n in list(SFX) + ["music", "win"]}
            for n, c in self.clips.items():               # music/win are controlled by the music channel instead
                if n not in ("music", "win"):
                    c.set_volume(self.vol_for(n))
            self.pg, self.kind, self.ok = pygame, "pg", True
            return
        except Exception:
            self.pg = None
        try:
            if sys.platform.startswith("win"):            # 2) Windows: MCI for effects, winsound for music
                import winsound, ctypes
                self.ws, self.mci, self.kind = winsound, ctypes.windll.winmm.mciSendStringW, "win"
                for n in SFX:
                    self.mci('close sfx_%s' % n, None, 0, 0)
                    self.mci('open "%s" type waveaudio alias sfx_%s' % (self.path(n), n), None, 0, 0)
                    v = int(1000 * self.vol_for(n))
                    self.mci('setaudio sfx_%s volume to %d' % (n, v), None, 0, 0)
                self.ok = True
            else:                                         # 3) macOS / Linux: external players (no volume control)
                self.cmd = next(([c] + a for c, a in (("afplay", []), ("paplay", []), ("aplay", ["-q"]),
                                                      ("play", ["-q"])) if shutil.which(c)), None)
                self.kind, self.ok = "cmd", self.cmd is not None
        except Exception:
            self.ok = False

    def busy(self):                                       # True right after a gameplay sfx (coin, jump...) was played
        return time.perf_counter() - self.last_sfx < .7

    def play(self, n):
        if not (self.ok and self.sfx_on):
            return
        if n not in AMBIENT:
            self.last_sfx = time.perf_counter()
        try:
            if self.kind == "pg":
                channel = self.clips[n].play()
                if n == "heartbeat":
                    self.heartbeat_channel = channel
            elif self.kind == "win":
                self.mci('play sfx_%s from 0' % n, None, 0, 0)
            else:
                threading.Thread(target=self._spawn, args=(n,), daemon=True).start()   # fork off the main thread: no hitch
        except Exception:
            pass

    def _spawn(self, n):
        try:
            pr = subprocess.Popen(self.cmd + [self.path(n)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if n in AMBIENT:
                self.amb_procs = [q for q in self.amb_procs if q.poll() is None] + [pr]
            elif n == "heartbeat":
                self.heartbeat_proc = pr
        except Exception:
            pass

    def stop_heartbeat(self):
        try:
            if self.kind == "pg" and self.heartbeat_channel:
                self.heartbeat_channel.stop()
                self.heartbeat_channel = None
            elif self.kind == "win":
                self.mci('stop sfx_heartbeat', None, 0, 0)
            elif self.kind == "cmd" and self.heartbeat_proc:
                if self.heartbeat_proc.poll() is None:
                    self.heartbeat_proc.terminate()
                self.heartbeat_proc = None
        except Exception:
            pass

    def set_low_health(self, active):
        if active == self.low_health:
            return
        self.low_health = active
        if not self.ok:
            return
        for n in SFX:
            volume = self.vol_for(n)
            if active and n != "heartbeat":
                volume = min(volume, .2)
            if self.kind == "pg":
                self.clips[n].set_volume(volume)
            elif self.kind == "win":
                self.mci('setaudio sfx_%s volume to %d' % (n, int(volume * 1000)), None, 0, 0)

    def stop_ambient(self):                               # cut the background wavs / barks (level cleared, game over, new level)
        if not self.ok:
            return
        try:
            if self.kind == "pg":
                for n in AMBIENT:
                    self.clips[n].stop()
            elif self.kind == "win":
                for n in AMBIENT:
                    self.mci('stop sfx_%s' % n, None, 0, 0)
            else:
                for q in self.amb_procs:
                    if q.poll() is None:
                        q.terminate()
                self.amb_procs = []
        except Exception:
            pass

    def music(self, track, vol=1.0):                      # track = "music" | "win" | None (silence)
        self.track, self.vol = track, vol
        self._music()

    def _music(self):
        if not self.ok:
            return
        want = self.track if self.music_on else None
        if self.kind != "pg" and want == "music" and self.vol < .9:
            want = "music_low"                            # no volume control here -> use the quiet file
        try:
            if self.kind == "pg":                         # volume changes never restart the tune
                if want is None:
                    self.mch.stop()
                    self.playing = None
                else:
                    if self.playing != want:
                        self.mch.play(self.clips[want], loops=-1)
                        self.playing = want
                    self.mch.set_volume(self.vol)
                return
            if want == self.playing:
                return
            self.playing = want
            if self.kind == "win":
                if want:
                    self.ws.PlaySound(self.path(want), self.ws.SND_FILENAME | self.ws.SND_ASYNC | self.ws.SND_LOOP)
                else:
                    self.ws.PlaySound(None, self.ws.SND_PURGE)
            else:
                if self.proc and self.proc.poll() is None:
                    self.proc.terminate()
                self.proc = None
                if want:
                    self._start()
        except Exception:
            pass

    def _start(self):
        self.proc = subprocess.Popen(self.cmd + [self.path(self.playing)], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)

    def tick(self):                                       # macOS/Linux: restart the music loop when the player exits
        if self.ok and self.kind == "cmd" and self.playing and (self.proc is None or self.proc.poll() is not None):
            try:
                self._start()
            except Exception:
                pass

    def toggle_music(self):
        self.music_on = not self.music_on
        self._music()

    def toggle_sfx(self):
        self.sfx_on = not self.sfx_on

    def close(self):
        self.music_on = False
        self._music()
        try:
            if self.kind == "pg":
                self.pg.mixer.quit()
        except Exception:
            pass


class Pad:
    """Optional gamepad (needs pygame, plug it in before starting). Returns the virtual keys currently held."""

    def __init__(self, pg):
        self.pg, self.js = pg, None
        if pg:
            try:
                pg.display.init()                         # SDL needs the video subsystem to deliver joystick events
                pg.joystick.init()
                if pg.joystick.get_count():
                    self.js = pg.joystick.Joystick(0)
                    self.js.init()
            except Exception:
                self.js = None

    def keys(self):
        if not self.js:
            return set()
        try:
            self.pg.event.pump()
            j, k = self.js, set()
            ax = j.get_axis(0)
            hx = j.get_hat(0)[0] if j.get_numhats() else 0
            if ax < -.5 or hx < 0:
                k.add("left")
            if ax > .5 or hx > 0:
                k.add("right")
            if j.get_button(0) or j.get_button(1):
                k |= {"space", "return"}                  # A / B = jump and confirm
            if j.get_numbuttons() > 7 and j.get_button(7):
                k.add("p")                                # Start = pause
            return k
        except Exception:
            self.js = None
            return set()


class Raster:
    """Tiny software renderer: draws shapes into a PhotoImage once so a busy background tile
    costs a single canvas item per frame instead of dozens."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = tk.PhotoImage(width=w, height=h)

    def rect(self, x, y, w, h, c):
        x0, y0, x1, y1 = max(0, int(x)), max(0, int(y)), min(self.w, int(x + w)), min(self.h, int(y + h))
        if x1 > x0 and y1 > y0:
            self.img.put(tone(c), to=(x0, y0, x1, y1))

    def box(self, x, y, w, h, fill, edge):
        self.rect(x, y, w, h, edge)
        self.rect(x + 1, y + 1, w - 2, h - 2, fill)

    def oval(self, x0, y0, x1, y1, c):
        cx, cy, a, b = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        for y in range(int(y0), int(y1)):
            d = (y + .5 - cy) / b
            if abs(d) <= 1:
                dx = a * math.sqrt(1 - d * d)
                self.rect(cx - dx, y, 2 * dx, 1, c)

    def line(self, x0, y0, x1, y1, c):
        n = int(max(abs(x1 - x0), abs(y1 - y0))) or 1
        for i in range(n + 1):
            self.rect(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, 1, 1, c)


# ------------------------------------------------------------------ HAND-DRAWN LOOK
# 1930s cartoon style: thick ink outlines that "boil" (wobble at ~12 fps), rubber-hose limbs, white gloves,
# watercolor skies, warm faded colours, plus film grain, dust and a vignette on top. All vector shapes, no image files.
INK = "#17110d"
TFONT = "Georgia"                                  # (unused now: all lettering uses the pixel font below)
_tone_cache = {}


def _hex(c):
    c = c.lstrip("#")
    return int(("".join(ch * 2 for ch in c)) if len(c) == 3 else c, 16)


def tone(c):                                       # faded, warm, slightly desaturated "old cartoon" colour
    if not isinstance(c, str) or not c.startswith("#"):
        return c
    if c not in _tone_cache:
        try:
            v = _hex(c)
            r, g, b = v >> 16, (v >> 8) & 255, v & 255
            lum = .3 * r + .59 * g + .11 * b
            r, g, b = [lum + (x - lum) * .8 for x in (r, g, b)]
            r, g, b = r * 1.05 + 9, g * 1.0 + 6, b * .9 + 3
            _tone_cache[c] = "#%02x%02x%02x" % tuple(max(0, min(255, int(x))) for x in (r, g, b))
        except Exception:
            _tone_cache[c] = c
    return _tone_cache[c]


def mix(a, b, f):
    A, B = _hex(a), _hex(b)
    return "#%02x%02x%02x" % tuple(int(((A >> sh) & 255) * (1 - f) + ((B >> sh) & 255) * f) for sh in (16, 8, 0))


def _hires_timer(on=True):
    """Windows rounds every Tk timer up to ~15.6 ms, which turns a 60 fps loop into ~40 fps with uneven frames.
    Asking for 1 ms timer resolution fixes that (it is released again on exit)."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            (ctypes.windll.winmm.timeBeginPeriod if on else ctypes.windll.winmm.timeEndPeriod)(1)
        except Exception:
            pass


@lru_cache(maxsize=None)
def zoom_ratio(scale):                              # closest whole-number zoom / subsample pair for a scale factor
    best_k, best_n, best_error = 1, 1, abs(scale - 1)
    for n in range(1, 13):
        k = max(1, round(scale * n))
        error = abs(scale - k / n)
        if error < best_error:
            best_k, best_n, best_error = k, n, error
    common = math.gcd(best_k, best_n)
    return best_k // common, best_n // common


@lru_cache(maxsize=None)
def zoom_split(scale):
    """scale ~= z * p / q with p <= q: zoom p, subsample q (image gets smaller), then zoom z.
    For full-screen images a plain zoom-k-then-subsample-n builds a temporary image k times too big
    (12x for a 1080p screen = ~220 MB and a one-second freeze); this keeps it at a few MB."""
    best = None
    for z in range(1, math.ceil(scale) + 2):
        for q in range(1, 9):
            for p in range(1, min(6, q) + 1):
                v = z * p / q                              # never come out smaller than the screen (gap), a bit bigger is fine
                cost = (v < scale * .997, round(abs(v - scale) / scale, 4), p * p)
                if best is None or cost < best[0]:
                    best = (cost, (z, p, q))
    return best[1]


BIG_IMAGE = 150000                                  # pixels: images larger than this use the cheap two-stage scaling


class Cv(tk.Canvas):
    """Canvas that can tone every colour it is given (used while the painted background is drawn)."""
    tone_on = False

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.view_scale = 1.0
        self.scale_x = 1.0
        self.scale_y = 1.0
        self.view_x = 0.0
        self.view_y = 0.0
        self._zoom_cache = {}

    def configure_view(self, width, height):
        if (width / W, height / H) != (self.scale_x, self.scale_y):
            self._zoom_cache.clear()                  # old zoom levels are never used again: free the memory
        self.scale_x = width / W
        self.scale_y = height / H
        self.view_scale = math.sqrt(self.scale_x * self.scale_y)
        self.view_x = 0.0
        self.view_y = 0.0

    def logical_point(self, x, y):
        return ((x - self.view_x) / self.scale_x,
                (y - self.view_y) / self.scale_y)

    def _coords(self, coords):
        if len(coords) == 1 and isinstance(coords[0], (list, tuple)):
            coords = coords[0]
        return [v * self.scale_x + self.view_x if i % 2 == 0 else v * self.scale_y + self.view_y
                for i, v in enumerate(coords)]

    def _k(self, kw):
        kw = dict(kw)
        if self.tone_on:
            for key in ("fill", "outline"):
                if kw.get(key):
                    kw[key] = tone(kw[key])
        if "width" in kw:
            kw["width"] = max(1, kw["width"] * self.view_scale)
        return kw

    def create_rectangle(self, *a, **kw):
        return tk.Canvas.create_rectangle(self, *self._coords(a), **self._k(kw))
    def create_polygon(self, *a, **kw):
        return tk.Canvas.create_polygon(self, *self._coords(a), **self._k(kw))
    def create_oval(self, *a, **kw):
        return tk.Canvas.create_oval(self, *self._coords(a), **self._k(kw))
    def create_line(self, *a, **kw):
        return tk.Canvas.create_line(self, *self._coords(a), **self._k(kw))
    def create_arc(self, *a, **kw):
        return tk.Canvas.create_arc(self, *self._coords(a), **self._k(kw))
    def create_text(self, *a, **kw):
        if len(a) >= 2:
            x = a[0] * self.scale_x + self.view_x
            y = a[1] * self.scale_y + self.view_y
            a = (x, y) + a[2:]
        if "font" in kw:
            font = kw["font"]
            if isinstance(font, tuple) and len(font) >= 2:
                font = (font[0], max(1, round(font[1] * self.view_scale))) + font[2:]
                kw["font"] = font
        return tk.Canvas.create_text(self, *a, **self._k(kw))

    def scaled(self, image):                          # the PhotoImage zoomed to the current window size (cached)
        key = (str(image), self.scale_x, self.scale_y)
        s = self._zoom_cache.get(key)
        if s is None:
            if image.width() * image.height() > BIG_IMAGE:
                (zx, px, qx), (zy, py, qy) = zoom_split(self.scale_x), zoom_split(self.scale_y)
                s = image.zoom(px, py) if px > 1 or py > 1 else image
                s = s.subsample(qx, qy) if qx > 1 or qy > 1 else s
                s = s.zoom(zx, zy) if zx > 1 or zy > 1 else s
            else:
                kx, nx = zoom_ratio(self.scale_x)
                ky, ny = zoom_ratio(self.scale_y)
                s = image.zoom(kx, ky) if kx > 1 or ky > 1 else image
                s = s.subsample(nx, ny) if nx > 1 or ny > 1 else s
            self._zoom_cache[key] = s
        return s

    def create_image(self, x, y, **kw):
        if kw.get("image") is not None:
            kw["image"] = self.scaled(kw["image"])
        x = x * self.scale_x + self.view_x
        y = y * self.scale_y + self.view_y
        return tk.Canvas.create_image(self, x, y, **kw)



# ---- pixel font (5x7 bitmap, drawn in code so no font file is needed)
_G = """A 01110 10001 10001 11111 10001 10001 10001
B 11110 10001 10001 11110 10001 10001 11110
C 01110 10001 10000 10000 10000 10001 01110
D 11110 10001 10001 10001 10001 10001 11110
E 11111 10000 10000 11110 10000 10000 11111
F 11111 10000 10000 11110 10000 10000 10000
G 01110 10001 10000 10111 10001 10001 01111
H 10001 10001 10001 11111 10001 10001 10001
I 01110 00100 00100 00100 00100 00100 01110
J 00111 00010 00010 00010 00010 10010 01100
K 10001 10010 10100 11000 10100 10010 10001
L 10000 10000 10000 10000 10000 10000 11111
M 10001 11011 10101 10101 10001 10001 10001
N 10001 11001 10101 10011 10001 10001 10001
O 01110 10001 10001 10001 10001 10001 01110
P 11110 10001 10001 11110 10000 10000 10000
Q 01110 10001 10001 10001 10101 10010 01101
R 11110 10001 10001 11110 10100 10010 10001
S 01111 10000 10000 01110 00001 00001 11110
T 11111 00100 00100 00100 00100 00100 00100
U 10001 10001 10001 10001 10001 10001 01110
V 10001 10001 10001 10001 10001 01010 00100
W 10001 10001 10001 10101 10101 11011 10001
X 10001 10001 01010 00100 01010 10001 10001
Y 10001 10001 01010 00100 00100 00100 00100
Z 11111 00001 00010 00100 01000 10000 11111
0 01110 10001 10011 10101 11001 10001 01110
1 00100 01100 00100 00100 00100 00100 01110
2 01110 10001 00001 00010 00100 01000 11111
3 11110 00001 00001 01110 00001 00001 11110
4 00010 00110 01010 10010 11111 00010 00010
5 11111 10000 11110 00001 00001 10001 01110
6 00110 01000 10000 11110 10001 10001 01110
7 11111 00001 00010 00100 01000 01000 01000
8 01110 10001 10001 01110 10001 10001 01110
9 01110 10001 10001 01111 00001 00010 01100
. 00000 00000 00000 00000 00000 01100 01100
, 00000 00000 00000 00000 01100 00100 01000
! 00100 00100 00100 00100 00100 00000 00100
? 01110 10001 00001 00010 00100 00000 00100
' 00100 00100 01000 00000 00000 00000 00000
" 01010 01010 00000 00000 00000 00000 00000
: 00000 01100 01100 00000 01100 01100 00000
- 00000 00000 00000 11111 00000 00000 00000
+ 00000 00100 00100 11111 00100 00100 00000
/ 00001 00010 00010 00100 01000 01000 10000
[ 01110 01000 01000 01000 01000 01000 01110
] 01110 00010 00010 00010 00010 00010 01110
( 00010 00100 01000 01000 01000 00100 00010
) 01000 00100 00010 00010 00010 00100 01000
% 11001 11010 00010 00100 01000 01011 10011
< 00010 00100 01000 10000 01000 00100 00010
> 01000 00100 00010 00001 00010 00100 01000"""
PIX = {ln[0]: ln[2:].split() for ln in _G.splitlines()}


# ------------------------------------------------------------------ UNIFORMS (character customization)
# Colours and outfits follow the RTU Center for Student Affairs "University Uniform Guide 2023".
# self.look = (girl, pe): girl 0/1 picks the character, pe 0/1 picks the outfit. Purely cosmetic.
SKIN, HAIR = "#f6cda4", "#1b1b2b"
U_BLUE, U_BLUE_HI = "#9ec3eb", "#c6ddf5"                       # light-blue polo / blouse
U_NAVY, U_NAVY_HI = "#222c52", "#3d4b86"                       # pants, skirt, piping
U_GOLD, U_ROYAL, U_WHITE = "#f2b705", "#1e44d4", "#fbfaf2"     # cuff trim / PE blue / PE white
LOOKS = [
    dict(look=(0, 0), name="STUDENT UNIFORM", who="MALE", short="MALE UNIFORM", parts="MEN'S POLO AND PANTS",
         trim="LIGHT BLUE, NAVY, GOLD CUFFS"),
    dict(look=(1, 0), name="STUDENT UNIFORM", who="FEMALE", short="FEMALE UNIFORM", parts="WOMEN'S BLOUSE AND SKIRT",
         trim="NAVY PIPING, GOLD CUFFS"),
    dict(look=(0, 1), name="PE UNIFORM", who="MALE", short="PE - MALE", parts="BLUE AND WHITE JERSEY + PANTS",
         trim="ROYAL BLUE, WHITE AND YELLOW"),
    dict(look=(1, 1), name="PE UNIFORM", who="FEMALE", short="PE - FEMALE", parts="BLUE AND WHITE JERSEY + PANTS",
         trim="ROYAL BLUE, WHITE AND YELLOW"),
]
LOOK_BY = {l["look"]: l for l in LOOKS}


def clip_band(pts, cx, cy, nx, ny, lo, hi):
    """Cut a convex polygon down to the strip lo <= (p - c) . n <= hi (used for the PE jersey stripes)."""
    def cut(poly, f):
        out = []
        for i, p in enumerate(poly):
            q = poly[(i + 1) % len(poly)]
            fp, fq = f(p), f(q)
            if fp >= 0:
                out.append(p)
            if (fp >= 0) != (fq >= 0):
                t = fp / (fp - fq)
                out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
        return out
    s = lambda p: (p[0] - cx) * nx + (p[1] - cy) * ny
    return cut(cut(pts, lambda p: s(p) - lo), lambda p: hi - s(p))


class Art:
    # ---- primitives
    def wob(self, i, amp=1.0):                     # deterministic jitter that changes ~12x per second (line boil)
        b = self.tick // 5 % 4
        a = math.sin(i * 12.9898 + b * 78.233) * 43758.5453
        c = math.sin(i * 39.346 + b * 11.135) * 24634.6345
        return ((a - math.floor(a)) - .5) * 2 * amp, ((c - math.floor(c)) - .5) * 2 * amp

    def poly(self, pts, fill, w=3, seed=0, amp=.9, smooth=False):
        flat = []
        for i, (x, y) in enumerate(pts):
            dx, dy = self.wob(seed * 13 + i, amp)
            flat += [x + dx, y + dy]
        return self.cv.create_polygon(flat, fill=fill, outline=INK if w else "", width=w, smooth=smooth, joinstyle="round")

    def rectp(self, x, y, w, h, fill, wd=3, seed=0, amp=.9):
        return self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], fill, wd, seed, amp)

    def blob(self, cx, cy, rx, ry, fill, seed=0, w=3, n=10, amp=.8, rot=0.0):
        pts, cr, sr = [], math.cos(rot), math.sin(rot)
        for k in range(n):
            a = 2 * math.pi * k / n
            x, y = math.cos(a) * rx, math.sin(a) * ry
            dx, dy = self.wob(seed * 31 + k, amp)
            pts.append((cx + x * cr - y * sr + dx, cy + x * sr + y * cr + dy))
        self._bp = [c for p in pts for c in p]                    # last blob outline (the uniform code re-inks with it)
        return self.cv.create_polygon(self._bp, smooth=True, fill=fill,
                                      outline=INK if w else "", width=w, joinstyle="round")

    def hose(self, pts, color, w=6, seed=0, amp=.7, stripe=None):   # rubber-hose limb: inked tube (+ optional side stripe)
        flat = []
        for i, (x, y) in enumerate(pts):
            dx, dy = self.wob(seed * 17 + i, amp)
            flat += [x + dx, y + dy]
        self.cv.create_line(flat, width=w + 4, fill=INK, smooth=True, capstyle="round", joinstyle="round")
        self.cv.create_line(flat, width=w, fill=color, smooth=True, capstyle="round", joinstyle="round")
        if stripe:
            self.cv.create_line(flat, width=max(1.2, w * .22), fill=stripe, smooth=True, capstyle="round", joinstyle="round")

    def glove(self, x, y, r=4.5, seed=0):
        self.blob(x, y, r, r * .92, "#fffdf4", seed, 2, 8, .4)

    def eye(self, x, y, k, d, seed, angry=False):  # cartoon eye with a pupil and a little highlight
        self.blob(x, y, 3.8 * k, 5 * k, "#fffdf4", seed, 2, 8, .3)
        px, py = x + d * 1.3 * k, y + .8 * k
        self.blob(px, py, 2.1 * k, 3 * k, INK, seed + 1, 0, 8, .2)
        self.cv.create_oval(px - .2 * k, py - 1.8 * k, px + 1.2 * k, py - .4 * k, fill="#fffdf4", outline="")
        if angry:
            self.cv.create_line(x - 4.5 * k, y - 5.5 * k + 1.5 * k * d * -1, x + 4.5 * k, y - 5.5 * k + 1.5 * k * d,
                                width=2.5, fill=INK, capstyle="round")

    # ---- the student (also used big on the title screen and in the wardrobe). look = (girl, pe), see LOOKS
    def _draw_student_vector(self, ox, top, k=1.0, face=1, mode="idle", phase=0.0, look=None):
        d, u = face, k
        girl, pe = look or getattr(self, "look", (0, 0))
        run = mode == "run"
        s, c = (math.sin(phase), math.cos(phase)) if run else (0.0, 1.0)
        bob = (-abs(s) * 2.2 if run else math.sin(self.tick / 16) * .9) * u
        hy, by, hip = top + 12 * u + bob, top + 30 * u + bob, top + 37 * u + bob
        shirt = U_WHITE if pe else U_BLUE
        sleeve = U_ROYAL if pe else U_BLUE
        cuff = "#ffffff" if pe else U_GOLD
        pants = U_ROYAL if pe else SKIN if girl else U_NAVY            # school-uniform girl: skirt, so bare legs

        def foot(side):
            if mode == "air":
                return ox + d * (7 if side > 0 else -3) * u, top + (39 if side > 0 else 42) * u
            if run:
                return ox + d * s * side * 9 * u, top + 43 * u - max(0.0, c * side) * 5 * u
            return ox + side * 5 * u, top + 43 * u

        def hand(side):
            if mode == "air":
                return ox + side * 12 * u, by - 11 * u
            if run:
                return ox - d * s * side * 9 * u + side * 2 * u, by + 5 * u - abs(c) * 2 * u
            return ox + side * 11 * u, by + 8 * u

        def leg(side):
            fx, fy = foot(side)
            self.hose([(ox + side * 3 * u, hip), ((ox + fx) / 2 + d * 2 * u, (hip + fy) / 2), (fx, fy)],
                      pants, 7 * u, 1, stripe=U_GOLD if pe else None)
            self.blob(fx + d * 2 * u, fy, 6 * u, 3.4 * u, "#f4f1e6", 2, 2.5, 8, .4)

        def arm(side):
            hx, hy2 = hand(side)
            sh = (ox + side * 7 * u, by - 6 * u)
            m = ((sh[0] + hx) / 2 + side * 2 * u, (sh[1] + hy2) / 2 + 2 * u)
            e = (sh[0] + (m[0] - sh[0]) * .9, sh[1] + (m[1] - sh[1]) * .9)          # where the short sleeve ends
            self.hose([sh, m, (hx, hy2)], SKIN, 5.5 * u, 3)                          # bare forearm
            self.hose([sh, ((sh[0] + e[0]) / 2, (sh[1] + e[1]) / 2), e], sleeve, 6.8 * u, 3)
            self.cv.create_line(sh[0] + (e[0] - sh[0]) * .62, sh[1] + (e[1] - sh[1]) * .62, e[0], e[1],
                                width=6.8 * u, fill=cuff, capstyle="butt")           # trim band at the sleeve end
            self.glove(hx, hy2, 4 * u, 4)

        if girl:                                                          # long hair hanging behind the shoulders
            self.blob(ox - d * 7 * u, hy + 5 * u, 8 * u, 14 * u, HAIR, 15, 3)
        leg(-1)                                                           # far leg + arm
        arm(-1)
        self.blob(ox, by - 2 * u, 9.5 * u, 10.5 * u, shirt, 5, 3)         # torso
        outline = self._bp
        px, lw = ox - d * 1.2 * u, max(1.2, 1.3 * u)
        if pe:                                                            # diagonal blue + yellow swoosh across the jersey
            cx, cy, n = ox, by - 2 * u, .7071
            ell = [(cx + 10 * u * math.cos(i * math.pi / 16), cy + 11 * u * math.sin(i * math.pi / 16)) for i in range(32)]
            for lo, hi, col in ((-3.2, .8, U_ROYAL), (1.5, 2.9, U_GOLD)):
                band = clip_band(ell, cx, cy, n, -n * d, lo * u, hi * u)
                if len(band) > 2:
                    self.cv.create_polygon([v for p in band for v in p], fill=col, outline="")
        else:
            edge = U_NAVY if girl else INK                                # blouse has navy piping, polo has a plain collar
            for sx in (-1, 1):                                            # collar wings
                self.cv.create_polygon(px + sx * 6.2 * u, by - 11 * u, px + sx * .6 * u, by - 9.8 * u,
                                       px + sx * 2.6 * u, by - 4.2 * u, fill=U_BLUE_HI, outline=edge, width=lw,
                                       joinstyle="round")
            self.cv.create_line(px, by - 8 * u, px, by + 5 * u, width=lw, fill=U_NAVY if girl else U_NAVY_HI)
            if girl:                                                      # patch pocket with gold top edge
                x0, x1 = sorted((ox - d * 8.4 * u, ox - d * 3.6 * u))
                self.cv.create_rectangle(x0, by - 1.4 * u, x1, by + 4 * u, fill=shirt, outline=U_NAVY, width=lw)
                self.cv.create_line(x0, by - 1.4 * u, x1, by - 1.4 * u, fill=U_GOLD, width=lw)
        self.cv.create_polygon(outline, smooth=True, fill="", outline=INK, width=3, joinstyle="round")   # re-ink the edge
        leg(1)                                                            # near leg
        if girl and not pe:                                               # navy pleated skirt
            sw = s * 1.5 * u * d if run else 0.0                          # hem swings with the stride
            wy, hm = by + 4.6 * u, top + 40.4 * u + bob
            self.poly([(ox - 8 * u, wy), (ox + 8 * u, wy), (ox + 11.8 * u + sw, hm), (ox - 11.8 * u + sw, hm)],
                      U_NAVY, 3, 14)
            for t in (.34, .67):
                self.cv.create_line(ox + (-8 + 16 * t) * u, wy + 1.2 * u, ox + (-11.8 + 23.6 * t) * u + sw, hm - 1.2 * u,
                                    width=max(1.0, 1.1 * u), fill=U_NAVY_HI)
        self.hose([(ox + d * 1 * u, by - 11 * u), (ox + d * 3 * u, by - 6 * u)], "#1c2a6b", 2, 6)   # lanyard
        self.rectp(ox + d * 3 * u - 3.2 * u, by - 6 * u, 6.4 * u, 8.5 * u, "#eaf6ff", 2, 7, .3)     # ID card
        self.cv.create_rectangle(ox + d * 3 * u - 1.8 * u, by - 4.2 * u, ox + d * 3 * u + 1.8 * u, by - 1.2 * u,
                                 fill="#3a86d4", outline="")
        arm(1)                                                            # near arm
        hx = ox + d * u
        self.poly([(hx - 10 * u, hy - 7 * u), (hx - 4 * u, hy - 10 * u),
                   (hx + 7 * u, hy - 9 * u), (hx + 12 * u, hy - 3 * u),
                   (hx + 11 * u, hy + 8 * u), (hx + 5 * u, hy + 12 * u),
                   (hx - 7 * u, hy + 10 * u), (hx - 11 * u, hy + 3 * u)],
                  SKIN, 3, 8, .35)
        self.poly([(hx - 11 * u, hy - 8 * u), (hx - 7 * u, hy - 13 * u),
                   (hx + 4 * u, hy - 14 * u), (hx + 11 * u, hy - 9 * u),
                   (hx + 9 * u, hy - 4 * u), (hx - 8 * u, hy - 3 * u)],
                  HAIR, 3, 9, .35)
        self.poly([(hx - d * 12 * u, hy - 1 * u), (hx - d * 9 * u, hy - 5 * u),
                   (hx - d * 8 * u, hy + 5 * u), (hx - d * 11 * u, hy + 8 * u)],
                  SKIN, 2, 19, .25)
        self.blob(hx + d * 11.5 * u, hy + 3 * u, 2.3 * u, 3.2 * u, SKIN, 21, 1.5, 8, .25)
        self.rectp(hx - d * 8.5 * u, hy + 7 * u, 4 * u, 2.2 * u, "#e99b94", 0, 20, .12)
        if girl:                                                          # little gold hair bow
            bx, bz = ox - d * 8 * u, hy - 6.5 * u
            for sx in (-1, 1):
                self.blob(bx + sx * 2.8 * u, bz, 3.2 * u, 2.1 * u, U_GOLD, 16 + sx, 2, 8, .3, sx * .5)
            self.blob(bx, bz, 1.5 * u, 1.5 * u, U_GOLD, 18, 2, 6, .2)
        self.eye(ox + d * 3.5 * u, hy + 1 * u, .75 * u, d, 10)
        self.eye(ox + d * 8.8 * u, hy + 1.4 * u, .7 * u, d, 12)
        self.cv.create_line(ox + d * 5 * u, hy + 7 * u, ox + d * 7 * u, hy + 8.2 * u, ox + d * 9.5 * u, hy + 6.5 * u,
                            width=max(2, 2 * u), fill=INK, smooth=True, capstyle="round")

    def draw_student(self, ox, top, k=1.0, face=1, mode="idle", phase=0.0, look=None):
        d, u = (1 if face >= 0 else -1), k
        girl, pe = look or getattr(self, "look", (0, 0))
        grid = [[None for _ in range(16)] for _ in range(24)]
        shirt = U_WHITE if pe else U_BLUE
        trousers = U_ROYAL if pe else U_NAVY

        def rect(x1, y1, x2, y2, color):
            for yy in range(max(0, y1), min(24, y2)):
                for xx in range(max(0, x1), min(16, x2)):
                    grid[yy][xx] = color

        def shape(x1, y1, x2, y2, color):
            rect(x1, y1, x2, y2, INK)
            rect(x1 + 1, y1 + 1, x2 - 1, y2 - 1, color)

        run = mode == "run"
        leg_step = int(math.sin(phase) * 2) if run else (1 if mode == "air" else 0)
        arm_step = int(math.sin(phase) * 2) if run else (-3 if mode == "air" else 0)

        if girl:
            rect(2, 3, 5, 15, HAIR)
            rect(3, 12, 5, 16, HAIR)
        shape(4, 1, 12, 10, SKIN)
        rect(3, 1, 12, 3, HAIR)
        rect(4, 0, 11, 2, HAIR)
        rect(4, 3, 11, 4, HAIR)
        rect(6, 5, 7, 7, "#fffdf4")
        rect(9, 5, 10, 7, "#fffdf4")
        rect(6 + (1 if d > 0 else 0), 6, 7 + (1 if d > 0 else 0), 7, INK)
        rect(9 + (1 if d > 0 else 0), 6, 10 + (1 if d > 0 else 0), 7, INK)
        rect(10 if d > 0 else 5, 7, 11 if d > 0 else 6, 8, "#d88978")
        shape(4, 9, 12, 17, shirt)
        rect(4, 9, 6, 11, U_BLUE_HI if not pe else "#fffdf4")
        rect(9, 9, 11, 11, U_BLUE_HI if not pe else "#fffdf4")
        if pe:
            rect(8, 11, 9, 15, U_ROYAL)
            rect(9, 12, 10, 16, U_GOLD)
        else:
            rect(5, 13, 7, 15, U_BLUE_HI)
            rect(5, 13, 7, 14, U_GOLD if girl else U_NAVY_HI)
        shape(2, 10 + arm_step, 4, 14 + arm_step, U_ROYAL if pe else U_BLUE)
        rect(2, 14 + arm_step, 4, 17 + arm_step, SKIN)
        shape(12, 10 - arm_step, 14, 14 - arm_step, U_ROYAL if pe else U_BLUE)
        rect(12, 14 - arm_step, 14, 17 - arm_step, SKIN)
        if girl and not pe:
            shape(3, 16, 13, 19, U_NAVY)
            rect(7, 16, 8, 19, U_NAVY_HI)
            leg_color = SKIN
            leg_start = 18
        else:
            leg_color = trousers
            leg_start = 16
        shape(5 + leg_step, leg_start, 8 + leg_step, 22, leg_color)
        shape(9 - leg_step, leg_start, 12 - leg_step, 22, leg_color)
        rect(4 + leg_step, 22, 8 + leg_step, 24, "#f4f1e6")
        rect(9 - leg_step, 22, 13 - leg_step, 24, "#f4f1e6")
        rect(4 + leg_step, 23, 8 + leg_step, 24, "#56627a")
        rect(9 - leg_step, 23, 13 - leg_step, 24, "#56627a")
        rect(7, 10, 8, 12, "#eaf6ff")
        rect(7, 12, 8, 13, "#3a86d4")
        if girl:
            rect(2, 1, 4, 3, U_GOLD)

        cell = 2 * u
        left, y0 = ox - 8 * cell, top
        for row_index, row in enumerate(grid):
            start = 0
            while start < len(row):
                color = row[start]
                if color is None:
                    start += 1
                    continue
                end = start + 1
                while end < len(row) and row[end] == color:
                    end += 1
                self.cv.create_rectangle(left + start * cell, y0 + row_index * cell,
                                         left + end * cell, y0 + (row_index + 1) * cell,
                                         fill=color, outline="")
                start = end

    def draw_dog(self, ex, ey, d, ph, sd):
        cx = ex + 21
        X = lambda x: cx + d * x

        def leg(x0, sw):
            fx = x0 + math.sin(ph + sw) * 5
            fy = ey + 26 - max(0.0, math.cos(ph + sw)) * 4
            self.hose([(X(x0), ey + 17), (X((x0 + fx) / 2), ey + 22), (X(fx), fy)], "#b5753f", 5, sd)
            self.blob(X(fx + 1), fy, 4.2, 2.6, "#f4efe0", sd + 3, 2, 8, .4)
        leg(-11, 0)
        leg(-6, math.pi)
        self.hose([(X(-15), ey + 9), (X(-22), ey + 4 + math.sin(self.tick / 4) * 3), (X(-25), ey - 1)], "#b5753f", 4, sd + 9)
        self.blob(X(0), ey + 13, 16, 8.5, "#c98a52", sd, 3)
        leg(10, math.pi)
        leg(15, 0)
        self.blob(X(14), ey + 9, 9, 7.8, "#c98a52", sd + 1, 3)
        self.blob(X(21.5), ey + 12, 5.6, 4.2, "#f2dcc0", sd + 2, 2.5, 8, .5)
        self.blob(X(26), ey + 10.2, 2.4, 2, INK, sd + 5, 0, 8, .2)
        self.blob(X(21), ey + 17, 2.6, 2.8, "#ef7f8e", sd + 6, 2, 8, .3)             # tongue
        self.blob(X(9), ey + 6, 3.6, 7, "#7a4a24", sd + 4, 2.5, 8, .5, rot=.3 * d)    # floppy ear
        self.eye(X(16.5), ey + 6.5, .7, d, sd + 7, True)

    def draw_bird(self, ex, ey, d, sd):
        cx, cy = ex + 17, ey + 11
        X = lambda x: cx + d * x
        fl = math.sin(self.tick * .5)
        self.poly([(X(-9), cy - 1), (X(-21), cy - 5), (X(-20), cy + 4)], "#6a7287", 2.5, sd)
        self.hose([(X(-1), cy + 6), (X(-2), cy + 11)], "#f2a93b", 2, sd + 1, .3)
        self.blob(X(0), cy, 12, 7.5, "#b9c1d4", sd, 3)
        self.blob(X(-3), cy - 2 - fl * 4, 8.5, 3.6 + abs(fl) * 4.4, "#8892a6", sd + 2, 2.5, 10, .5, rot=-.25 * d)
        self.blob(X(10), cy - 4, 5.6, 5.4, "#b9c1d4", sd + 3, 3)
        self.poly([(X(14.5), cy - 5.5), (X(21.5), cy - 3), (X(14.5), cy - 1)], "#ffd23f", 2.5, sd + 4, .3)
        self.eye(X(11.5), cy - 5.3, .5, d, sd + 5, True)

    def draw_ball(self, ex, ey, sd):
        cx, cy, r = ex + 15, ey + 15, 15
        self.blob(cx, cy, r, r, "#f08a2a", sd, 3, 12, .5)
        a = ex / 14
        for q in (0, math.pi / 2):
            x1, y1 = math.cos(a + q) * (r - 1), math.sin(a + q) * (r - 1)
            self.cv.create_line(cx - x1, cy - y1, cx + x1, cy + y1, width=2, fill=INK, capstyle="round")
        self.blob(cx - 5, cy - 6, 3, 1.8, "#ffd9a6", sd + 1, 0, 8, 0, rot=-.6)

    def draw_plane(self, ex, ey, d, sd, pitch=0.0):
        cx = ex + 17
        def point(x, y):
            return cx + d * x, ey + y + d * x * pitch
        self.poly([point(-17, 9), point(17, 0), point(-5, 18)], "#fffdf4", 2.5, sd, .6)
        self.poly([point(-5, 18), point(0, 9), point(17, 0)], "#cdd8ea", 2.5, sd + 1, .6)
        self.cv.create_line(*point(-17, 9), *point(0, 9), width=1.5, fill=INK)

    def draw_plane_trail(self, ex, ey, d, pitch):
        cx, base_y = ex + 17, ey + 9
        scale = self.cv.view_scale
        for i in range(4):
            x = cx - d * (23 + i * 8)
            end_x = x - d * 5
            y = base_y + d * (x - cx) * pitch
            end_y = base_y + d * (end_x - cx) * pitch
            self.cv.create_line(x, y, end_x, end_y, fill="#b9ad96", width=1,
                                dash=(max(1, round(2 * scale)), max(1, round(3 * scale))))

    def draw_janitor(self, ex, ey, d, ph, sd):
        cx = ex + 17
        X = lambda x: cx + d * x
        for side in (-1, 1):
            fx = side * 5 + math.sin(ph + side) * 3
            self.hose([(X(side * 5), ey + 40), (X(fx), ey + 52)], "#3a5a8c", 6, sd + side)
            self.blob(X(fx + 1.5), ey + 52, 5, 2.8, "#2a2a2a", sd + 2 + side, 2, 8, .4)
        self.hose([(X(24), ey + 8), (X(26), ey + 52)], "#8a5a2e", 3, sd + 9, .3)                # mop handle
        self.blob(X(26), ey + 52, 8.5, 4, "#e4e0d0", sd + 8, 2.5, 8, .6)                       # mop head
        self.blob(X(0), ey + 32, 14, 13, "#4c78b0", sd, 3)
        self.rectp(X(-4) - 4, ey + 30, 8, 7, "#3d6396", 2, sd + 1, .3)
        self.hose([(X(8), ey + 27), (X(15), ey + 33), (X(24), ey + 34)], "#4c78b0", 5, sd + 3)
        self.glove(X(24), ey + 34, 4, sd + 4)
        self.blob(X(1), ey + 14, 10.5, 10, "#f0c19a", sd + 5, 3)
        self.blob(X(0), ey + 6, 11.5, 5, "#f2c14e", sd + 6, 2.5)
        self.poly([(X(2), ey + 6), (X(15), ey + 7), (X(3), ey + 10)], "#e0ad35", 2, sd + 7, .3)
        self.eye(X(5), ey + 14, .65, d, sd + 10, True)
        self.cv.create_line(X(2), ey + 20, X(8), ey + 19, width=2, fill=INK, capstyle="round")

    def draw_principal(self, ex, ey, d, ph, sd):
        cx = ex + 20
        X = lambda x: cx + d * x
        for side in (-1, 1):
            fx = side * 6 + math.sin(ph + side) * 4
            self.hose([(X(side * 6), ey + 48), (X(fx), ey + 61)], "#25253a", 7, sd + side)
            self.blob(X(fx + 2), ey + 61.5, 6, 3, "#111111", sd + 2 + side, 2, 8, .4)
        self.hose([(X(13), ey + 28), (X(20), ey + 34), (X(25), ey + 28 + math.sin(self.tick / 5) * 5)], "#34344a", 6, sd + 3)
        self.glove(X(25), ey + 28 + math.sin(self.tick / 5) * 5, 4.6, sd + 4)
        self.blob(X(0), ey + 36, 15.5, 17.5, "#34344a", sd, 3)
        self.poly([(X(-5), ey + 21), (X(5), ey + 21), (X(0), ey + 44)], "#fffdf4", 2, sd + 1, .3)
        self.poly([(X(-2), ey + 23), (X(2), ey + 23), (X(3), ey + 40), (X(0), ey + 44), (X(-3), ey + 40)], "#e8505b", 2, sd + 2, .3)
        self.hose([(X(-13), ey + 28), (X(-20), ey + 36), (X(-22), ey + 44)], "#34344a", 6, sd + 5)
        self.glove(X(-22), ey + 44, 4.6, sd + 6)
        self.blob(X(0), ey + 13, 13, 12, "#f0c19a", sd + 7, 3)
        self.blob(X(-.5), ey + 4, 13.5, 5.8, "#bdbdc8", sd + 8, 2.5)
        for gx in (3, 9.5):
            self.blob(X(gx), ey + 13, 4.2, 4.6, "#fffdf4", sd + 9, 2.5, 8, .3)
            self.blob(X(gx + 1.4), ey + 13.6, 1.8, 2.4, INK, sd + 10, 0, 8, .2)
        self.cv.create_line(X(6.5), ey + 13, X(6.5), ey + 13, width=2, fill=INK)
        self.cv.create_line(X(-1), ey + 8, X(13), ey + 11.5, width=3, fill=INK, capstyle="round")      # angry brow
        self.blob(X(7), ey + 20.5, 4.5, 2.6, "#8a1f2a", sd + 11, 2, 8, .3)

    # ---- items
    def draw_coin(self, cx, cy, ph, r=11):
        rx = max(2.5, r * abs(math.cos(ph)))
        self.blob(cx, cy, rx, r, "#ffcf3f", 21, 2.5, 10, .5)
        if rx > 5:
            self.blob(cx, cy, rx * .6, r * .62, "#f2a93b", 22, 0, 8, .3)
            self.cv.create_line(cx - rx * .25, cy - r * .35, cx - rx * .25, cy + r * .05, width=2, fill="#fff3b0", capstyle="round")

    def draw_cup(self, x, y):
        self.hose([(x + 9, y + 1), (x + 5, y - 5), (x + 10, y - 10)], "#e8e8f0", 2.5, 31, .6)
        self.hose([(x + 16, y + 1), (x + 12, y - 5 + math.sin(self.tick / 6) * 2), (x + 17, y - 11)], "#e8e8f0", 2.5, 32, .6)
        self.poly([(x + 2, y + 4), (x + 22, y + 4), (x + 18, y + 22), (x + 6, y + 22)], "#fffdf4", 3, 33, .5)
        self.blob(x + 12, y + 5, 10, 3, "#6b3f20", 34, 2, 8, .3)
        self.hose([(x + 21, y + 8), (x + 28, y + 11), (x + 20, y + 17)], "#fffdf4", 3, 35, .4)

    def draw_idcard(self, x, y, k=1.0, tilt=-.15):
        cx, cy = x + 12 * k, y + 13 * k
        cr, sr = math.cos(tilt), math.sin(tilt)
        P = lambda px, py: (cx + (px * cr - py * sr) * k, cy + (px * sr + py * cr) * k)
        self.hose([P(-3, -16), P(-1, -9)], "#2a3f9a", 2.5 * k, 41, .3)
        self.poly([P(-12, -9), P(12, -9), P(12, 12), P(-12, 12)], "#f4faff", 3, 42, .5)
        self.poly([P(-9, -5), P(-1, -5), P(-1, 3), P(-9, 3)], "#3a86d4", 2, 43, .3)
        for i in range(3):
            self.cv.create_line(*P(2, -5 + i * 4.5), *P(9, -5 + i * 4.5), width=1.8, fill="#55627a")

    def draw_heart(self, cx, cy, k=1.0):
        pts = [(0, 8), (-9, -1), (-8, -8), (-2, -8), (0, -4), (2, -8), (8, -8), (9, -1)]
        self.poly([(cx + x * k, cy + y * k) for x, y in pts], "#e8505b", 2.5, 51, .5, smooth=True)
        self.blob(cx - 4.5 * k, cy - 4.5 * k, 1.8 * k, 1.2 * k, "#ffc4c8", 52, 0, 8, 0)

    def draw_umbrella(self, cx, cy, r):
        pts = [(cx + math.cos(math.pi + math.pi * i / 8) * r, cy + math.sin(math.pi + math.pi * i / 8) * r * .8) for i in range(9)]
        self.hose([(cx, cy - 2), (cx, cy + r * .9), (cx - 3, cy + r * 1.05)], "#7a4a24", 2.5, 61, .3)
        self.poly(pts, "#e8505b", 3, 62, .5, smooth=True)
        for i in (-1, 1):
            self.cv.create_line(cx, cy - r * .78, cx + i * r * .55, cy - r * .1, width=1.5, fill=INK)

    def draw_power(self, ex, ey, kind):
        if kind == "umb":
            self.draw_umbrella(ex + 13, ey + 11, 13)
        else:
            self.blob(ex + 13, ey + 13, 13, 13, "#7be06f", 63, 3, 10, .5)
            self.cv.create_text(ex + 13, ey + 13, text="2J", font=(FONT, 9, "bold"), fill=INK)

    # ---- hand-drawn UI card and outlined type
    def card(self, x, y, w, h):
        self.rectp(x, y, w, h, "#2b1a14", 5, 71, 1.2)
        self.cv.create_rectangle(x + 8, y + 8, x + w - 8, y + h - 8, outline="#e9c98a", width=2)

    # ---- painted watercolor sky (pre-rendered once per level)
    def build_sky(self, lv):
        stops = THEMES[lv]["sky"]

        def col(yy):
            t = min(max(yy / GY, 0), 1) * (len(stops) - 1)
            i = min(int(t), len(stops) - 2)
            return mix(stops[i], stops[i + 1], t - i)
        gw, gh = 400, 200
        img = tk.PhotoImage(width=gw, height=gh)
        for gy in range(gh):
            img.put(col(gy * 2), to=(0, gy, gw, gy + 1))
        rnd = random.Random(lv * 11 + 3)
        for _ in range(16):                                  # soft brush-stroke smears
            cx, cy = rnd.uniform(0, gw), rnd.uniform(0, gh)
            rx, ry, f = rnd.uniform(40, 120), rnd.uniform(4, 14), rnd.choice((-.06, -.04, .05, .07))
            for yy in range(max(0, int(cy - ry)), min(gh, int(cy + ry))):
                hw = rx * math.sqrt(max(0, 1 - ((yy - cy) / ry) ** 2))
                c = col(yy * 2)
                img.put(mix(c, "#ffffff" if f > 0 else "#7a3040", abs(f)), to=(int(max(0, cx - hw)), yy, int(min(gw, cx + hw)), yy + 1))
        return img.zoom(2, 2)

    def sky(self, cam):
        self.cv.create_image(0, 0, image=self.tile("sky%d" % self.level), anchor="nw")
        self.R(0, GY, W, H - GY, THEMES[self.level]["void"])
        self.cv.tone_on = True
        (self.bg_street, self.bg_campus, self.bg_hall)[self.level](cam)
        self.cv.tone_on = False

    def cloud_layer(self, cam, par, spots, c1, c2):
        o = cam * par
        for cx, cy, sc in spots:
            x = (cx - o) % (W + 320) - 160
            for dx, dy, r in ((0, 8, 20), (26, -2, 26), (58, 4, 22), (84, 12, 16), (40, 14, 22)):
                self.cv.create_oval(x + (dx - r) * sc, cy + (dy - r * .72) * sc, x + (dx + r) * sc, cy + (dy + r * .72) * sc,
                                    fill=c1, outline="")
            self.cv.create_oval(x + 8 * sc, cy + 14 * sc, x + 100 * sc, cy + 28 * sc, fill=c2, outline="")

    def ridge(self, cam, par, base, col, seed, amp):                 # distant painted mesas / hills
        o, step = cam * par, 70
        pts, i0 = [], int(o // step) - 1
        for i in range(i0, i0 + W // step + 4):
            a = math.sin(i * 12.9898 + seed * 7.1) * 43758.5453
            pts += [i * step - o, base - ((a - math.floor(a)) * amp)]
        pts += [pts[-2], GY + 2, pts[0], GY + 2]
        self.cv.create_polygon(pts, fill=col, outline="", smooth=False)

    # ---- film look: grain, vignette, scratches
    def build_film(self):
        rnd = random.Random(5)
        self.grain = []
        for _ in range(3):                                           # 1-px film grain, three frames that flicker
            im = tk.PhotoImage(width=W, height=H)
            for _ in range(520):
                im.put("#5b4630", (rnd.randrange(W), rnd.randrange(H)))
            for _ in range(320):
                im.put("#fff6e2", (rnd.randrange(W), rnd.randrange(H)))
            self.grain.append(im)
        v = tk.PhotoImage(width=400, height=240)
        for y in range(240):
            for x in range(400):
                dd = math.hypot((x - 200) / 200, (y - 120) / 120)
                p = max(0.0, (dd - .85) / .56) ** 1.6 * .16
                if p > 0 and rnd.random() < p:
                    v.put("#4a2f1c", (x, y))
        self.vig = v.zoom(2, 2)

    def draw_film(self):
        lite = getattr(self, "lite", 0)
        if not hasattr(self, "vig") or lite >= 2:
            return
        self.cv.create_image(0, 0, image=self.vig, anchor="nw")
        if lite >= 1:                                                # struggling: no grain / scratches / dust
            return
        self.cv.create_image(0, 0, image=self.grain[(self.tick // 3) % 3], anchor="nw")
        if random.random() < .1:                                     # film scratch
            x = random.randint(0, W)
            self.cv.create_line(x, 0, x + random.randint(-4, 4), random.randint(150, H), fill="#f0e2c4", width=1)
        if random.random() < .06:                                    # dust speck
            x, y = random.randint(0, W), random.randint(0, H)
            self.cv.create_oval(x, y, x + random.randint(2, 4), y + random.randint(2, 4), fill="#2d2016", outline="")


# ------------------------------------------------------------------ GAME
class Game(Art):
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("BEAT THE BELL")
        self.root.resizable(False, False)
        self.fullscreen = False
        self.cv = Cv(self.root, width=W, height=H, highlightthickness=0, bg="#000")
        self.cv.configure_view(W, H)
        self.cv.pack(anchor="center")
        self.root.configure(bg="#000")
        self.root.geometry("%dx%d" % (W, H))
        self.keys, self.pressed, self.rel = set(), set(), {}
        self.vk, self.vk_pad = set(), set()               # virtual keys: mouse/touch and gamepad
        self.root.bind("<KeyPress>", self.kd)
        self.root.bind("<KeyRelease>", self.ku)
        self.cv.bind("<ButtonPress-1>", self.mouse_down)
        self.root.bind("<ButtonRelease-1>", self.mouse_up)
        self.root.bind("<Configure>", self.resize_fullscreen)
        self.tiles = {}
        self.tick = 0
        self.build_film()
        self.rng = random.Random(7)
        self.stars = [(self.rng.randint(0, W), self.rng.randint(0, 230)) for _ in range(45)]
        self.data = self.load_data()
        self.look = self.read_look()                      # chosen uniform: (girl 0/1, pe 0/1)
        self.diff = self.data.get("diff", 1) % len(DIFFS)
        self.sel = 0                                      # level chosen on the title screen
        self.state, self.tick, self.simt, self.score, self.lives, self.level = "loading", 0, 0, 0, 3, 0
        self.last, self.acc = time.perf_counter(), 0.0
        self.fade, self.fade_dir, self.fade_cb, self.shake = 0.0, 0, None, 0
        self.snd, self.pad, self.mus, self.secs, self.ncoins = Sound(), None, None, 99, 0
        self.heartbeat_at = 0.0
        self.heartbeat_active = False
        self.slip_t, self.slip_cd, self.slip_dir = 0, 0, 1
        self.newbest = False
        self.prev, self.jbuf, self.nocap = None, 0.0, 0   # last physics step's positions (for smooth drawing), jump buffer
        self.clock = 0.0                                  # animation clock: 60 ticks per real second, whatever the frame rate
        self.ft, self.slow, self.lite = 8.0, 0, 0         # average frame cost (ms), slow-frame counter, effects shed (0-2)
        _hires_timer(True)
        self.next_t = time.perf_counter()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.toggle_fullscreen()
        self.loop()

    def quit(self):
        _hires_timer(False)
        self.write_data()
        self.snd.stop_heartbeat()
        self.snd.close()
        self.root.destroy()

    # ---- save file (best score, unlocked levels, difficulty, chosen uniform)
    def load_data(self):
        try:
            with open(SAVE_FILE) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def read_look(self):
        try:
            g, p = self.data.get("look", (0, 0))
            return int(g) % 2, int(p) % 2
        except Exception:
            return 0, 0

    def write_data(self):
        self.data["diff"] = self.diff
        self.data["look"] = list(self.look)
        try:
            with open(SAVE_FILE, "w") as f:
                json.dump(self.data, f)
        except Exception:
            pass

    def finish(self):                                     # run ended (game over or win): update the best score
        if self.score > self.data.get("best", 0):
            self.data["best"], self.newbest = self.score, True
        self.write_data()

    # ---- input (keyboard, mouse/touch zones, gamepad)
    def kd(self, e):
        if e.keysym.lower() == "q" and self.state == "title":
            self.state = "confirm"                        # ask before quitting
            return
        if e.keysym.lower() == "y" and self.state == "confirm":
            self.quit()
            return
        k = e.keysym.lower()
        self.rel.pop(k, None)
        if k not in self.keys:
            self.pressed.add(k)
        self.keys.add(k)

    def ku(self, e):
        k = e.keysym.lower()
        self.rel[k] = 1
        self.root.after(KEY_RELEASE_DELAY, lambda: self.rel.pop(k, None) and self.keys.discard(k))

    def mouse_down(self, e):                              # touch-friendly: left quarter = left, next = right, right half = run+jump
        bx, by = self.cv.logical_point(e.x, e.y)
        if self.state == "title" and 680 <= bx <= 780 and 420 <= by <= 460:
            self.state = "confirm"
            return
        if self.state == "confirm":                       # only the YES / NO buttons respond
            if 250 <= by <= 300 and 250 <= bx <= 380:
                self.quit()
            elif 250 <= by <= 300 and 420 <= bx <= 550:
                self.state = "title"
            return
        if self.state == "play":
            lx, _ = self.cv.logical_point(e.x, e.y)
            self.vk = {"left"} if lx < W * .25 else {"right"} if lx < W * .5 else {"right", "space"}
            if "space" in self.vk:
                self.pressed.add("space")
        else:
            self.pressed.add("p" if self.state == "pause" else "return")

    def mouse_up(self, e):
        self.vk = set()

    def poll_pad(self):
        new = self.pad.keys() if self.pad else set()
        self.pressed |= new - self.vk_pad
        self.vk_pad = new

    def held(self, *ks): return any(k in self.keys or k in self.vk or k in self.vk_pad for k in ks)
    def tap(self, *ks): return any(k in self.pressed for k in ks)

    def toggle_fullscreen(self):
        self.lite, self.slow = 0, 0                       # new screen size: give the effects another chance
        self.fullscreen = not self.fullscreen
        self.root.attributes("-fullscreen", self.fullscreen)
        self.root.update_idletasks()
        if self.fullscreen:
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            self.cv.configure(width=sw, height=sh)
            self.cv.configure_view(sw, sh)
            self.cv.pack_configure(anchor="center", fill="both", expand=True)
        else:
            self.root.geometry("%dx%d" % (W, H))
            self.cv.configure(width=W, height=H)
            self.cv.configure_view(W, H)
            self.cv.pack_configure(anchor="center", fill="none", expand=False)

    def resize_fullscreen(self, event=None):
        if not self.fullscreen:
            return
        self.root.update_idletasks()
        sw = self.root.winfo_width()
        sh = self.root.winfo_height()
        if sw > 1 and sh > 1:
            self.cv.configure(width=sw, height=sh)
            self.cv.configure_view(sw, sh)

    # ---- level setup
    def new_game(self, start=0):
        self.score, self.ncoins, self.newbest = 0, 0, False
        self.lives = DIFFS[self.diff]["lives"]
        self.load(start)

    def load(self, n):
        L, D = LEVELS[n], DIFFS[self.diff]
        self.L, self.level = L, n
        self.t_total = L["time"] * D["time"]
        self.ground = [(a, GY, b - a) for a, b in L["ground"]]
        self.plats = list(L["plats"])
        self.solid4 = [(x, y, w, None) for x, y, w in self.ground + self.plats]
        dims = dict(dog=(42, 27), student=(34, 46), pigeon=(34, 20), ball=(30, 30),
                    plane=(34, 18), janitor=(34, 54), principal=(40, 64))
        speeds = dict(ball=2.2, dog=1.4, student=1.5, janitor=1.0, principal=1.6)
        self.en = []
        for k, x, lo, hi, y in L["en"]:
            w, h = dims[k]
            yy = GY - h if y is None else y
            spd = speeds.get(k, 1.8) * D["spd"]
            plane_state = {}
            if k == "plane":
                phase = random.random() * 2 * math.pi
                center = yy - math.sin(phase) * 10 - math.sin(phase * .43 + phase) * 2.5
                plane_state = dict(flight_t=0, flight_phase=phase, flight_center=center, pitch=0.0)
            self.en.append(NS(k=k, x=x, y=yy, by=yy, w=w, h=h, lo=lo, hi=hi, vx=spd * random.choice((1, -1)),
                              alive=True, hp=3 if k == "principal" else 1, flash=0, cd=random.randint(60, 150),
                              **plane_state))
        self.dyn = [NS(kind=k, x=x, y=y, x0=x, y0=y, w=w, rng=r, spd=sp, dx=0, dy=0, d=1, st="idle", t=0, vy=0)
                    for k, x, y, w, r, sp in L.get("mov", [])]          # moving / falling platforms
        self.coins = [[x, y, True] for x, y in L["coins"]]
        self.cups = [[x, y, True] for x, y in L["cups"]]
        self.pw = [[x, y, kind, True] for x, y, kind in L.get("pw", [])]  # power-ups: umbrella / spring shoes
        self.slip_t, self.slip_cd, self.slip_dir = 0, 0, 1
        self.idc = [L["id"][0], L["id"][1], True]
        self.has_id, self.door = False, L["len"] - 110
        self.p = NS(x=40, y=GY - 46, w=26, h=46, vx=0, vy=0, face=1, ground=False, inv=0, inv2=0, coy=0,
                    on=None, jumped=False)
        self.chk, self.tl, self.boost, self.fx, self.amb = 0, self.t_total, 0, [], 90
        self.snd.stop_ambient()                           # never carry the previous level's background into the next
        self.bed_i, self.bed_at = 0, 0
        self.roo_at = 150                                 # frame when the next rooster crows (level 1 only)
        self.shield, self.dj_t, self.acc, self.simt = False, 0.0, 0.0, 0
        self.drops = []                                   # things falling from pigeons / paper planes
        self.toast, self.tt, self.cam, self.st, self.nocd = "", 0, 0, 0, 0
        self.prev, self.jbuf, self.nocap = None, 0.0, 0
        self.state = "intro"

    def say(self, msg, t=2.2):
        self.toast, self.tt = msg, t

    def puff(self, x, y, col, n=7):
        for _ in range(n):
            self.fx.append([x, y, random.uniform(-3, 3), random.uniform(-5, -1), 25, col])

    def hurt(self, why, reset_time=False):
        self.lives -= 1
        self.shake = 14
        self.say(HURT[why], 2.6)
        self.snd.play("bell" if why == "time" else "hurt")
        if self.lives <= 0:
            self.state = "over"
            self.finish()
            self.snd.stop_ambient()
            self.snd.play("over")
            return
        p = self.p
        if reset_time:
            self.tl = self.t_total
        self.shield, self.drops = False, []
        p.x, p.y, p.vx, p.vy, p.inv, p.on = self.chk + 30, GY - 120, 0, 0, 100, None

    def ambient(self):                                    # background sounds that change per level
        self.amb -= 1
        if self.amb > 0 or self.snd.busy():               # wait until coin/jump/etc. sounds finish, never overlap them
            return
        p, lv = self.p, self.level
        if lv == 0 and self.simt >= self.roo_at:          # dawn street: a rooster crows now and then
            self.snd.play(random.choice(ROOSTERS))
            self.roo_at = self.simt + random.randint(1200, 1800)
            self.amb = 200
        elif lv == 0:                                     # stray dogs bark when you get close (bark.wav / bark2.wav)
            d = [abs(e.x - p.x) for e in self.en if e.alive and e.k == "dog"]
            if d and min(d) < 520:
                self.snd.play(random.choice(("bark", "bark2")))
                self.amb = random.randint(70, 150) if min(d) < 260 else random.randint(150, 280)
            else:
                self.amb = 30
        # levels 2 and 3: background sound comes from bed() instead of random one-shots

    def bed(self):                                        # looping background: plays overlapping chunks in turn
        names = BEDS.get(self.level)
        if names and self.simt >= self.bed_at:
            self.snd.play(names[self.bed_i % len(names)])
            self.bed_i += 1
            self.bed_at = self.simt + int(BED_STEP * 60)

    # ---- screen transitions (curtain wipe)
    def go(self, fn):
        if self.fade_dir <= 0:
            self.fade_dir, self.fade_cb = 1, fn

    def to_title(self):
        self.state = "title"

    # ---- wardrobe: pick one of the RTU uniforms (opened from the title screen with C)
    def to_custom(self):
        self.cpick = LOOKS.index(LOOK_BY[self.look])
        self.state = "customize"

    def draw_customize(self):
        self.level = 0
        self.sky(self.tick * 0.5 % 600)
        self.R(0, GY, W, H - GY, "#bf8a52")
        self.R(0, GY, W, 14, "#d9a86a")
        self.cv.create_line(0, GY, W, GY, width=5, fill=INK)
        info, cx = LOOKS[self.cpick], 535
        self.draw_student(165, GY - 140 + math.sin(self.tick / 12) * 4, 3.0, 1, "idle", look=info["look"])
        self.card(300, 60, 470, 300)
        self.T(cx, 84, "CHOOSE YOUR UNIFORM", 14, "#ffd23f", "n")
        self.T(cx, 122, "< %s >" % info["name"], 16, "#ffffff", "n")
        self.T(cx, 152, info["who"], 14, "#ff8a94" if info["look"][0] else "#5aa9ff", "n")
        self.T(cx, 186, info["parts"], 12, "#ffffff", "n")
        self.T(cx, 212, info["trim"], 10, "#f3e6c8", "n")
        for i in range(len(LOOKS)):                                        # page dots
            x, on = cx + (i - (len(LOOKS) - 1) / 2) * 24, i == self.cpick
            self.cv.create_oval(x - 6, 240, x + 6, 252, fill="#ffd23f" if on else "#4a3326", outline=INK, width=2)
        self.T(cx, 268, "IN-GAME SIZE", 10, "#f3e6c8", "n")
        self.cv.create_line(cx - 70, 329, cx + 70, 329, width=3, fill=INK)
        self.draw_student(cx, 283, 1.0, 1, "run", self.tick / 3.5, look=info["look"])
        self.T(cx, 372, "ARROWS CHANGE  ENTER SAVE  ESC BACK", 10, "#f3e6c8", "n")

    def to_win(self):
        self.finish()
        self.state = "win"

    def to_cutscene(self):
        self.cut_t = 0
        self.state = "cutscene"
        self.snd.stop_ambient()
        self.snd.play("celebrate")

    def draw_cutscene(self):
        self.cut_t = getattr(self, "cut_t", 0) + 1
        self.R(0, 0, W, H, "#d8c89f")
        self.R(0, 0, W, 42, "#f0e2bd")
        self.R(0, 42, W, 10, "#b38a55")
        for x in (24, 716):
            self.cv.create_rectangle(x, 78, x + 60, 198, fill="#83b5c5", outline="#6b4a32", width=5)
            self.cv.create_line(x + 30, 80, x + 30, 196, fill="#6b4a32", width=3)
            self.cv.create_line(x + 2, 137, x + 58, 137, fill="#6b4a32", width=3)

        self.cv.create_rectangle(112, 62, 688, 282, fill="#704a2e", outline=INK, width=5)
        self.cv.create_rectangle(126, 76, 674, 260, fill="#244b3a", outline="#b98a55", width=4)
        self.cv.create_rectangle(126, 260, 674, 275, fill="#9b7045", outline=INK, width=2)
        self.cv.create_text(400, 100, text="CLASSROOM 101", font=(FONT, 18, "bold"), fill="#f3edcb")
        self.cv.create_text(185, 143, text="WELCOME!", font=(FONT, 12, "bold"), fill="#e8e1bd")
        self.cv.create_line(158, 158, 300, 158, fill="#e8e1bd", width=2)
        self.cv.create_text(570, 148, text="A + B = ?", font=(FONT, 12, "bold"), fill="#f0d998")
        self.cv.create_line(153, 212, 213, 212, fill="#d8e2c5", width=2)
        self.cv.create_line(168, 224, 272, 224, fill="#d8e2c5", width=2)
        self.cv.create_oval(612, 188, 637, 213, outline="#e8e1bd", width=2)
        self.cv.create_line(624, 200, 637, 188, fill="#e8e1bd", width=2)
        self.R(0, 330, W, 150, "#9a704a")
        self.R(0, 330, W, 10, "#61442f")
        for x in (58, 556):
            self.cv.create_rectangle(x, 348, x + 184, 365, fill="#805632", outline=INK, width=3)
            self.cv.create_rectangle(x + 14, 365, x + 24, 419, fill="#583d2b", outline=INK, width=2)
            self.cv.create_rectangle(x + 160, 365, x + 170, 419, fill="#583d2b", outline=INK, width=2)
            self.cv.create_rectangle(x + 54, 323, x + 130, 346, fill="#875d39", outline=INK, width=2)
        self.cv.create_rectangle(364, 385, 436, 410, fill="#805632", outline=INK, width=3)
        cheer = "air" if (self.cut_t // 18) % 2 else "run"
        bob = abs(math.sin(self.cut_t / 10)) * 5
        look = getattr(self, "look", (0, 0))
        self.draw_student(400, GY - 104 - bob, 2.15, 1, cheer, self.cut_t / 5, look)
        for i in range(18):
            x = (i * 83 + self.cut_t * (i % 3 + 1)) % (W + 40) - 20
            y = 70 + (i * 47 + self.cut_t * 2) % 300
            col = ("#ffd23f", "#ff8a94", "#7be06f", "#5aa9ff")[i % 4]
            self.cv.create_rectangle(x - 3, y - 3, x + 3, y + 3, fill=col, outline="")
        self.panel([("YOU MADE IT INSIDE!", 22, "#7be06f"),
                    ("The student is finally safe.", 13, "#fff"),
                    ("PRESS ENTER", 13, "#5aa9ff")], top=12)

    def draw_fade(self):
        if self.fade_dir:
            self.fade = max(0.0, min(1.0, self.fade + self.fade_dir * .07))
            if self.fade_dir > 0 and self.fade >= 1:
                cb, self.fade_cb, self.fade_dir = self.fade_cb, None, -1
                if cb:
                    cb()
            elif self.fade_dir < 0 and self.fade <= 0:
                self.fade_dir = 0
        if self.fade > 0:
            w = W / 2 * self.fade
            self.R(0, 0, w, H, "#000")
            self.R(W - w, 0, w, H, "#000")

    # ---- main loop
    def loop(self):
        now = time.perf_counter()
        real = min(now - self.last, 0.1)
        self.last = now
        self.clock += real * 60                           # animations run at the same speed on any machine
        self.tick = int(self.clock)
        self.cv.delete("all")
        self.poll_pad()
        if self.fade_dir > 0:
            self.pressed.clear()                          # ignore input while the screen is closing
        st, steps = self.state, 0
        if self.tap("f11"):
            self.toggle_fullscreen()
        if self.tap("escape"):
            if st == "play":
                self.state = "pause"
            elif st == "pause":
                pass
            elif st in ("help", "confirm"):
                self.state = "title"
            elif st in ("intro", "clear", "cutscene", "over", "win"):
                self.snd.stop_ambient()
                self.go(self.to_title)
            elif self.fullscreen:
                self.toggle_fullscreen()
        if self.tap("m"):
            self.snd.toggle_music()
        if self.tap("n"):
            self.snd.toggle_sfx()
        self.update_heartbeat(now)
        self.pressed -= {"m", "n"}
        play_track = None if self.lives == 1 and self.snd.sfx_on else "music"
        mus = {"title": ("music", MENU_MUSIC_VOL), "intro": ("music", MENU_MUSIC_VOL), "customize": ("music", MENU_MUSIC_VOL),
               "confirm": ("music", MENU_MUSIC_VOL),
               "play": (play_track, PLAY_MUSIC_VOL), "pause": ("music", PLAY_MUSIC_VOL),
               "win": ("win", WIN_MUSIC_VOL)}.get(st, (None, 0))
        if mus != self.mus:                               # quiet on menus, quieter in levels
            self.mus = mus
            self.snd.music(*mus)
        self.snd.tick()
        if st != "loading":
            self.warm(2 if st == "play" else 10)          # pre-build zoomed images in the background (ms budget per frame)
        if st == "loading":
            self.draw_loading()
            if self.snd.poll():
                self.pad = Pad(self.snd.pg)
                self.state = "title"
        elif st == "title":
            self.draw_title()
            top = min(self.data.get("unlocked", 0), len(LEVELS) - 1)
            self.sel = min(self.sel, top)
            if self.tap("h"):
                self.state = "help"
            if self.tap("d"):
                self.diff = (self.diff + 1) % len(DIFFS)
                self.write_data()
            if self.tap("c"):
                self.go(self.to_custom)
            if self.tap("left"):
                self.sel = max(0, self.sel - 1)
            if self.tap("right"):
                self.sel = min(top, self.sel + 1)
            if self.tap("return"):
                self.snd.play("start")
                lv = self.sel
                self.go(lambda: self.new_game(lv))
        elif st == "confirm":
            self.draw_title()
            self.card(220, 150, 360, 180)
            self.T(400, 190, "QUIT THE GAME?", 18, "#ffd23f", "n")
            self.card(250, 250, 130, 50)
            self.T(315, 275, "YES (Y)", 12, "#ff8a94", "center")
            self.card(420, 250, 130, 50)
            self.T(485, 275, "NO (ESC)", 12, "#7be06f", "center")
        elif st == "help":
            self.draw_title()
            self.panel([
                ("HOW TO PLAY", 22, "#ffd23f"),
                ("A / D or LEFT / RIGHT  -  Move", 13, "#fff"),
                ("SPACE / UP / W  -  Jump (hold for a higher jump)", 13, "#fff"),
                ("Stomp enemies from above to clear your path.", 13, "#fff"),
                ("Find your ID, then reach ROOM 101 before the bell.", 13, "#fff"),
                ("P or ESC  -  Pause   |   B on pause screen  -  Menu", 13, "#fff"),
                ("M  -  Music   |   N  -  Sound effects", 13, "#fff"),
                ("D  -  Difficulty   |   C  -  Uniform", 13, "#fff"),
                ("Press H, ENTER, or ESC to close this guide.", 13, "#5aa9ff"),
            ])
            if self.tap("h", "return", "escape"):
                self.state = "title"
        elif st == "customize":
            self.draw_customize()
            if self.tap("left", "a"):
                self.cpick = (self.cpick - 1) % len(LOOKS)
                self.snd.play("coin")
            if self.tap("right", "d"):
                self.cpick = (self.cpick + 1) % len(LOOKS)
                self.snd.play("coin")
            if self.tap("return"):                        # save the choice
                self.look = LOOKS[self.cpick]["look"]
                self.write_data()
                self.snd.play("start")
                self.go(self.to_title)
            elif self.tap("escape"):                      # leave without changing anything
                self.go(self.to_title)
        elif st == "intro":
            self.st += 1
            self.draw_world()
            t = str(int(self.t_total))
            self.panel([("LEVEL %d - %s" % (self.level + 1, self.L["name"]), 22, "#ffd23f")] +
                       [(x.replace("{t}", t), 13, "#fff") for x in self.L["intro"].split("|")] +
                       [("PRESS ENTER", 14, "#5aa9ff")])
            if self.tap("return") or self.st > 200:
                self.state = "play"
        elif st == "play":
            if self.tap("p"):
                self.state = "pause"
            else:
                self.acc += real                          # fixed 60 Hz physics, however fast the machine renders
                while self.acc >= DT and steps < 5 and self.state == "play":
                    self.update()
                    self.pressed.clear()
                    self.acc -= DT
                    steps += 1
                if steps >= 5:
                    self.acc = 0.0
            self.pressed.discard("p")
            self.draw_smooth()
        elif st == "pause":
            self.acc = 0.0
            self.draw_world()
            self.panel([("PAUSED", 28, "#ffd23f"), ("Press P to continue", 14, "#fff"),
                        ("M - MUSIC OFF" if self.snd.music_on else "M - MUSIC ON", 11, "#7be06f"),
                        ("N - SFX OFF" if self.snd.sfx_on else "N - SFX ON", 11, "#5aa9ff"),
                        ("B - BACK TO MENU", 11, "#ff8a94")])
            if self.tap("p"):
                self.state = "play"
            if self.tap("b"):
                self.snd.stop_ambient()
                self.go(self.to_title)
        elif st == "clear":
            self.draw_world()
            self.panel([("YOU MADE IT IN TIME!", 22, "#7be06f"), ("Time bonus: +%d" % self.bonus, 14, "#fff"),
                        ("Teacher: \"Okay, sit down.\"", 13, "#fff"), ("PRESS ENTER", 14, "#5aa9ff")])
            if self.tap("return"):
                nxt = self.level + 1
                self.go((lambda: self.load(nxt)) if nxt < len(LEVELS) else self.to_cutscene)
        elif st == "cutscene":
            self.draw_cutscene()
            if self.tap("return") or getattr(self, "cut_t", 0) > 420:
                self.go(self.to_win)
        elif st == "over":
            self.draw_world()
            lines = [("LATE SLIP ISSUED!", 26, "#e8505b"), ("Teacher: \"Detention. Again.\"", 13, "#fff"),
                     ("Score: %d" % self.score, 14, "#ffd23f")]
            if self.newbest:
                lines.append(("NEW BEST SCORE!", 14, "#7be06f"))
            self.panel(lines + [("PRESS ENTER", 14, "#5aa9ff")])
            if self.tap("return"):
                self.go(self.to_title)
        elif st == "win":
            self.draw_title(True)
            rank = "STUDENT OF THE MONTH" if self.score > 4500 else "ALWAYS ON TIME" if self.score > 3000 else "JUST IN TIME"
            lines = [("YOU BEAT THE BELL!", 26, "#7be06f"), ("Final score: %d" % self.score, 16, "#ffd23f"),
                     ("Rank: " + rank, 14, "#fff")]
            if self.newbest:
                lines.append(("NEW BEST SCORE!", 14, "#ffd23f"))
            self.panel(lines + [("PRESS ENTER", 14, "#5aa9ff")])
            if self.tap("return"):
                self.go(self.to_title)
        self.update_heartbeat(now)
        self.draw_film()
        if self.state == "play" and self.lives == 1:
            self.draw_heartbeat_effect()
        self.draw_fade()
        if not (st == "play" and steps == 0):             # keep a jump tap alive if no physics step ran this frame
            self.pressed.clear()
        t = time.perf_counter()
        self.ft += ((t - now) * 1000 - self.ft) * .05
        if ADAPTIVE_FX:
            self.adapt()
        self.next_t += DT                                 # aim for fixed 60 Hz ticks: no drift, no rounding error per frame
        if self.next_t < t - .05:
            self.next_t = t                               # fell far behind: don't try to catch up
        self.root.after(max(1, int((self.next_t - t) * 1000)), self.loop)

    def update_heartbeat(self, now):
        active = self.state == "play" and self.lives == 1 and self.snd.sfx_on
        self.snd.set_low_health(active)
        if not active:
            if self.heartbeat_active:
                self.snd.stop_heartbeat()
            self.heartbeat_active = False
            self.heartbeat_at = 0.0
            return
        if not self.heartbeat_active:
            self.heartbeat_at = 0.0
        self.heartbeat_active = True
        if now >= self.heartbeat_at:
            self.snd.play("heartbeat")
            self.heartbeat_at = now + 20.0

    # ---- smooth drawing: physics runs in fixed 1/60 s steps, drawing blends between the last two of them
    def snapshot(self):
        p = self.p
        self.prev = (p.x, p.y, self.cam, [(e.x, e.y) for e in self.en], [(m.x, m.y) for m in self.dyn])

    def draw_smooth(self):
        pv = self.prev
        if pv is None or len(pv[3]) != len(self.en) or len(pv[4]) != len(self.dyn):
            return self.draw_world()
        a, p = max(0.0, min(1.0, self.acc / DT)), self.p
        lerp = lambda old, new: old + (new - old) * a if abs(new - old) < SNAP_DIST else new
        real = (p.x, p.y, self.cam, [(e.x, e.y) for e in self.en], [(m.x, m.y) for m in self.dyn])
        try:
            p.x, p.y, self.cam = lerp(pv[0], p.x), lerp(pv[1], p.y), lerp(pv[2], self.cam)
            for e, (x, y) in zip(self.en, pv[3]):
                e.x, e.y = lerp(x, e.x), lerp(y, e.y)
            for m, (x, y) in zip(self.dyn, pv[4]):
                m.x, m.y = lerp(x, m.x), lerp(y, m.y)
            self.draw_world()
        finally:                                          # the simulation always continues from the true positions
            p.x, p.y, self.cam = real[0], real[1], real[2]
            for e, (x, y) in zip(self.en, real[3]):
                e.x, e.y = x, y
            for m, (x, y) in zip(self.dyn, real[4]):
                m.x, m.y = x, y

    def adapt(self):                                      # can't hold 60 fps? shed the film grain first, then the vignette
        if self.state != "play":
            return
        self.slow = self.slow + 1 if self.ft > 15.5 else max(0, self.slow - 2)
        if self.slow > 120 and self.lite < 2:
            self.lite, self.slow = self.lite + 1, 0

    def warm(self, ms):                                   # build zoomed images a little at a time so nothing hitches mid-level
        key = (self.cv.scale_x, self.cv.scale_y, self.level, self.look)
        w = getattr(self, "_warm", None)
        if w is None or w[0] != key:
            cv, lv = self.cv, self.level
            jobs = [lambda n=n: cv.scaled(self.tile(n)) for n in ("sky%d" % lv, (None, "campus", "hall")[lv]) if n]
            jobs += [lambda im=im: cv.scaled(im) for im in [self.vig] + self.grain]
            extra = getattr(self, "skin_jobs", None)
            if extra:
                jobs += extra()
            w = self._warm = [key, jobs, 0]
        end = time.perf_counter() + ms / 1000
        while w[2] < len(w[1]) and time.perf_counter() < end:
            job, w[2] = w[1][w[2]], w[2] + 1
            try:
                job()
            except Exception:
                pass

    # ---- moving / falling platforms
    def step_dyn(self):
        for m in self.dyn:
            m.dx = m.dy = 0
            if m.kind == "h":
                nx = m.x + m.spd * m.d
                if nx > m.x0 + m.rng:
                    nx, m.d = m.x0 + m.rng, -1
                elif nx < m.x0:
                    nx, m.d = m.x0, 1
                m.dx, m.x = nx - m.x, nx
            elif m.kind == "v":
                ny = m.y - m.spd * m.d
                if ny < m.y0 - m.rng:
                    ny, m.d = m.y0 - m.rng, -1
                elif ny > m.y0:
                    ny, m.d = m.y0, 1
                m.dy, m.y = ny - m.y, ny
            elif m.st == "shake":                         # falling platform: shakes, drops, comes back later
                m.t -= 1
                if m.t <= 0:
                    m.st, m.vy = "fall", 0
            elif m.st == "fall":
                m.vy = min(m.vy + .5, 12)
                m.y += m.vy
                if m.y > H + 40:
                    m.st, m.t = "gone", 180
            elif m.st == "gone":
                m.t -= 1
                if m.t <= 0:
                    m.st, m.y = "idle", m.y0

    # ---- gameplay update (always one fixed 1/60 s step)
    def update(self):
        p, L = self.p, self.L
        self.snapshot()
        self.simt += 1
        self.tl -= DT
        self.boost = max(0, self.boost - DT)
        self.dj_t = max(0, self.dj_t - DT)
        self.tt = max(0, self.tt - DT)
        self.slip_t = max(0, self.slip_t - 1)
        self.slip_cd = max(0, self.slip_cd - 1)
        p.inv, p.inv2, self.nocd = max(0, p.inv - 1), max(0, p.inv2 - 1), max(0, self.nocd - 1)
        self.step_dyn()
        ax = int(self.held("right", "d")) - int(self.held("left", "a"))
        p.vx = (self.slip_dir * SPEED * 1.7 if self.slip_t > 0
                else ax * SPEED * (BOOST if self.boost > 0 else 1))
        if ax:
            p.face = ax
        want = self.tap("space", "up", "w")
        can = p.ground or p.coy > 0
        self.jbuf, self.nocap = max(0.0, self.jbuf - DT), max(0, self.nocap - 1)
        if want and not can and not (self.dj_t > 0 and not p.jumped):
            self.jbuf = JUMP_BUFFER                       # pressed a hair too early: remember it until we land
        if want or self.jbuf > 0:
            if can:
                p.vy, p.coy = JUMP_V, 0
                if not want:                              # buffered jump: the key may already be up, so keep a full hop
                    self.nocap = 6
                self.jbuf = 0.0
                self.snd.play("jump")
            elif want and self.dj_t > 0 and not p.jumped: # spring shoes: one extra jump in the air
                p.vy, p.jumped = AIR_JUMP_V, True
                self.puff(p.x + 13, p.y + p.h, "#bfe6ff", 6)
                self.snd.play("jump")
        if not self.held("space", "up", "w") and p.vy < SHORT_HOP and self.nocap <= 0:
            p.vy = SHORT_HOP                              # short hop when jump released early
        p.vy = min(p.vy + GRAV, MAX_FALL)
        if p.on and p.on.st in ("idle", "shake"):         # ride the platform we were standing on
            p.x += p.on.dx
            p.y += p.on.dy
        p.x = max(0, min(L["len"] - p.w, p.x + p.vx))
        old = p.y + p.h
        p.y += p.vy
        p.ground, p.on = False, None
        if p.vy >= 0:                                     # one-way platforms
            for x, y, w, m in self.solid4 + [(m.x, m.y, m.w, m) for m in self.dyn if m.st in ("idle", "shake")]:
                if p.x + p.w > x + 4 and p.x < x + w - 4 and old <= y + 2 and p.y + p.h >= y:
                    p.y, p.vy, p.ground, p.on = y - p.h, 0, True, m
                    if m and m.kind == "fall" and m.st == "idle":
                        m.st, m.t = "shake", 30
                    break
        if p.ground:
            p.jumped = False
        p.coy = COYOTE if p.ground else p.coy - DT
        if p.ground:
            for c in L["chk"]:
                if c <= p.x and c > self.chk:
                    self.chk = c
        if p.y > H + 60:
            self.hurt("pit")
            return
        for e in self.en:                                 # enemies
            if not e.alive:
                continue
            e.flash = max(0, e.flash - 1)
            if e.flash > 0:
                continue                                  # dizzy enemies stop completely
            e.x += e.vx
            if e.x < e.lo:
                e.x, e.vx = e.lo, abs(e.vx)
            if e.x > e.hi:
                e.x, e.vx = e.hi, -abs(e.vx)
            if e.k == "pigeon":
                e.y = e.by + math.sin(self.simt / 18 + e.x / 60) * 28
            elif e.k == "plane":
                e.flight_t += 1
                phase = e.flight_t / 84 + e.flight_phase
                old_y = e.y
                e.y = e.flight_center + math.sin(phase) * 10 + math.sin(phase * .43 + e.flight_phase) * 2.5
                e.pitch = max(-.32, min(.32, (e.y - old_y) / e.vx * 2.0))
            if p.x < e.x + e.w and p.x + p.w > e.x and p.y < e.y + e.h and p.y + p.h > e.y:
                if p.vy > 0 and p.y + p.h - p.vy <= e.y + 12:
                    e.hp -= 1
                    p.vy = STOMP_BOUNCE
                    self.puff(e.x + e.w / 2, e.y, "#ffffff")
                    self.snd.play("stomp")
                    if e.k in ("student", "janitor"):
                        e.flash = 90
                        self.score += STOMP_SCORE
                        self.say("Dizzy! Give them a moment.", 1.4)
                    elif e.hp > 0:                        # boss survives: stun + faster
                        e.flash = 45
                        e.vx = math.copysign(abs(e.vx) + .5, e.vx)
                        self.score += 100
                        self.say("OW! %d more stomp%s!" % (e.hp, "" if e.hp == 1 else "s"), 1.6)
                    else:
                        e.alive = False
                        if e.k == "principal":
                            self.score += 500
                            self.snd.play("life")
                            self.say("Principal: \"Fine... go in.\"", 2.4)
                        else:
                            self.score += STOMP_SCORE
                            self.say(random.choice(STOMP), 1.4)
                elif p.inv <= 0:
                    if self.shield:
                        self.shield, p.inv = False, 60
                        self.puff(p.x + 13, p.y + 10, "#e8505b", 10)
                        self.snd.play("pop")
                        self.say("Umbrella saved you!", 1.6)
                    else:
                        self.hurt(e.k)
                        return
        for e in self.en:                                 # pigeons drop things on you
            if e.alive and e.k == "pigeon":
                e.cd -= 1
                if e.cd <= 0:
                    e.cd = random.randint(110, 200)
                    if abs(e.x + e.w / 2 - p.x - 13) < 260:
                        self.drops.append([e.x + e.w / 2, e.y + e.h, 0.0, e.k])
        for d in self.drops:
            d[2] = min(d[2] + .25, 6)
            d[1] += d[2]
            if abs(d[0] - p.x - 13) < 15 and p.y - 4 < d[1] < p.y + 30:
                d[1] = H + 99                             # used up
                self.puff(d[0], p.y, "#ffffff", 5)
                if self.shield:
                    self.snd.play("pop")
                    self.say("Umbrella blocked it!", 1.4)
                else:
                    self.tl -= DROP_COST
                    self.snd.play("splash")
                    self.say("SPLAT! %s... -2 sec" % ("Pigeon poop" if d[3] == "pigeon" else "Spit wad"), 1.6)
        self.drops = [d for d in self.drops if d[1] < GY + 6]
        if self.level == 2:
            for x, w in L.get("slip", []):
                if (self.slip_cd <= 0 and p.x + p.w > x and p.x < x + w
                        and p.ground and p.y + p.h >= GY - 6):
                    self.slip_t, self.slip_cd, self.slip_dir = 42, 90, p.face
                    self.puff(p.x + 12, GY - 6, "#ffd23f", 6)
                    self.snd.play("splash")
                    self.say("SLIPPERY! You're sliding!", 1.3)
                    break
        else:
            for x, w in L["pud"]:                         # puddles cost time (umbrella = dry socks)
                if p.inv2 <= 0 and p.x + p.w > x and p.x < x + w and p.y + p.h >= GY - 6:
                    p.vy, p.inv2 = -6, 40
                    self.puff(p.x + 12, GY - 6, "#4aa8ff")
                    self.snd.play("splash")
                    if self.shield:
                        self.say("Umbrella! Socks stay dry!", 1.6)
                    else:
                        self.tl -= PUDDLE_COST
                        self.say("SPLASH! Wet socks... -3 sec", 1.6)
        for c in self.coins:
            if c[2] and abs(c[0] + 12 - p.x - 13) < 24 and abs(c[1] + 12 - p.y - 23) < 34:
                c[2] = False
                self.score += 10
                self.ncoins += 1
                self.puff(c[0] + 12, c[1] + 12, "#ffd23f", 4)
                self.snd.play("coin")
                if self.ncoins % 25 == 0 and self.lives < 5:     # 25 pesos = baon refill = +1 excuse
                    self.lives += 1
                    self.snd.play("life")
                    self.say("25 pesos! Baon refill: +1 excuse!", 2.2)
        for c in self.cups:
            if c[2] and abs(c[0] + 12 - p.x - 13) < 24 and abs(c[1] + 12 - p.y - 23) < 34:
                c[2], self.boost = False, 6
                self.tl += 5
                self.score += 50
                self.snd.play("cup")
                self.say("KAPE! +5 sec and super speed!", 2)
        for c in self.pw:
            if c[3] and abs(c[0] + 12 - p.x - 13) < 24 and abs(c[1] + 12 - p.y - 23) < 34:
                c[3] = False
                self.score += 50
                self.snd.play("pow")
                if c[2] == "umb":
                    self.shield = True
                    self.say("UMBRELLA! Blocks 1 hit, puddles, drops", 2.2)
                else:
                    self.dj_t = 15.0
                    self.say("SPRING SHOES! Double jump for 15 sec", 2.2)
        i = self.idc
        if i[2] and abs(i[0] + 12 - p.x - 13) < 26 and abs(i[1] + 12 - p.y - 23) < 36:
            i[2], self.has_id = False, True
            self.score += 100
            self.snd.play("id")
            self.say("Found your ID! Now go go go!", 2)
        if p.x + p.w > self.door + 10:                    # classroom door
            boss = any(e.alive and e.k == "principal" for e in self.en)
            if self.has_id and not boss:
                self.bonus = int(max(0, self.tl) * 10)
                self.score += self.bonus + 200
                self.data["unlocked"] = max(self.data.get("unlocked", 0), min(self.level + 1, len(LEVELS) - 1))
                self.write_data()
                self.state = "clear"
                self.snd.stop_ambient()
                self.snd.play("clear")
                return
            p.x = self.door - p.w - 6
            if self.nocd == 0:
                self.snd.play("nope")
                self.say("THE PRINCIPAL BLOCKS THE DOOR! Stomp him!" if self.has_id and boss
                         else "NO ID, NO ENTRY! Find your ID!", 2.2)
                self.nocd = 90
        self.bed()
        self.ambient()
        sec = math.ceil(self.tl)
        if sec != self.secs and 0 < sec <= 10:            # countdown ticks in the last 10 seconds
            self.snd.play("tick")
        self.secs = sec
        if self.tl <= 0:
            self.hurt("time", True)
        for f in self.fx:
            f[0] += f[2]; f[1] += f[3]; f[3] += 0.3; f[4] -= 1
        self.fx = [f for f in self.fx if f[4] > 0]
        self.cam = max(0, min(L["len"] - W, p.x - 300))

    # ---- drawing helpers
    def R(self, x, y, w, h, c, o=""):
        self.cv.create_rectangle(x, y, x + w, y + h, fill=c, outline=o)

    # ---- pixel-font lettering (cached images: one canvas item per string)
    ptx, ptx_old = {}, {}

    def pixel_text(self, t, size, col):
        key = (t, size, col)
        img = self.ptx.get(key)
        if img is None:
            img = self.ptx_old.get(key) or self.make_pixel_text(t, size, col)
            if len(self.ptx) > 500:                       # keep the cache small
                self.ptx_old, self.ptx = self.ptx, {}
            self.ptx[key] = img
        return img

    def make_pixel_text(self, t, size, col):
        s = max(2, round(size / 8))                       # block size in screen pixels
        cells, x0 = set(), 0
        for ch in t.upper():
            for r, bits in enumerate(PIX.get(ch, [])):
                for c, b in enumerate(bits):
                    if b == "1":
                        cells.add((x0 + c, r))
            x0 += 6
        dark = {(cx + dx, cy + dy) for cx, cy in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1, 2)} - cells
        hi, lo = mix(col, "#ffffff", .3), mix(col, "#000000", .38)
        bands = (hi, mix(hi, lo, .5), lo)                 # 3 gradient bands like the reference font
        img = tk.PhotoImage(width=(x0 + 2) * s, height=10 * s)
        for cx, cy in dark:
            img.put("#2a0f14", to=((cx + 1) * s, (cy + 1) * s, (cx + 2) * s, (cy + 2) * s))
        for cx, cy in cells:
            img.put(bands[0 if cy < 2 else 1 if cy < 5 else 2], to=((cx + 1) * s, (cy + 1) * s, (cx + 2) * s, (cy + 2) * s))
        return img

    def T(self, x, y, t, size=14, col="#fff", anchor="nw"):          # pixel-font lettering
        self.cv.create_image(x, y, image=self.pixel_text(str(t), size, col), anchor=anchor)

    def panel(self, lines, top=None):
        pad = 16
        h = pad * 2 + sum(size + 8 for _, size, _ in lines)
        text_w = max((len(text) * 6 * max(2, round(size / 8))
                      for text, size, _ in lines), default=0)
        w = min(W - 32, max(260, text_w + 36))
        x = (W - w) / 2
        y = (H - h) / 2 if top is None else top
        self.card(x, y, w, h)
        y += pad
        for t, size, col in lines:
            self.T(W / 2, y, t, size, col, "n")
            y += size + 8

    def store(self, hx):
        g = GY
        self.R(hx, g - 130, 205, 130, "#1b5f68")                       # teal ground floor
        self.R(hx + 25, g - 250, 130, 122, "#6b6320")                  # olive upper floor
        self.cv.create_polygon(hx + 10, g - 246, hx + 40, g - 282, hx + 178, g - 246, hx + 150, g - 232, fill="#3a3028")
        self.R(hx + 40, g - 222, 30, 38, "#2b1d10")                    # glowing window
        self.R(hx + 44, g - 218, 22, 30, "#f2b84b")
        self.R(hx + 54, g - 218, 2, 30, "#2b1d10")
        self.R(hx + 90, g - 190, 24, 40, "#3a2a1c")
        self.R(hx + 212, g - 232, 3, 105, "#222")                      # clothesline
        self.cv.create_line(hx + 150, g - 205, hx + 213, g - 230, fill="#222")
        for k, c in enumerate(("#d9733a", "#8d86b8", "#cc3a3a")):
            self.R(hx + 162 + k * 16, g - 212 - k * 3, 10, 16, c)
        self.R(hx + 8, g - 108, 124, 108, "#35bdb8")                   # lit shop front
        self.R(hx + 70, g - 88, 52, 38, "#e8c35a", "#2a2a2a")
        self.R(hx + 8, g - 40, 124, 7, "#c98a3b")
        self.cv.create_polygon(hx - 8, g - 92, hx + 135, g - 128, hx + 135, g - 112, hx - 8, g - 74, fill="#2d2d33")
        self.cv.create_line(hx - 8, g - 84, hx + 135, g - 120, fill="#4a4a52")
        self.R(hx + 160, g - 90, 30, 90, "#8fb3c0", "#2a3a44")         # door with cyan grid
        for r in range(3):
            for c in range(2):
                self.R(hx + 166 + c * 11, g - 80 + r * 10, 8, 6, "#4fe0ff")
        self.cv.create_oval(hx + 165, g - 118, hx + 177, g - 106, fill="#2a2a2a")
        self.cv.create_oval(hx + 180, g - 118, hx + 192, g - 106, fill="#2a2a2a")

    # ---- level 2: sunny campus
    def bg_campus(self, cam):
        self.cloud_layer(cam, .08, ((90, 40, 1.2), (470, 75, 1.4), (640, 20, 1.0), (260, 130, 1.1)), "#ffffff", "#dcecf8")
        o, top = cam * .4, GY - 190
        self.R(0, top, W, 190, "#e6c29a")                              # school wall
        self.R(0, top - 14, W, 14, "#a9715a")
        tile = self.tile("campus")                                      # windows + pillars, pre-rendered
        for px in range(int(o // 260) * 260 - 260, int(o) + W + 300, 260):
            self.cv.create_image(px - o, top, image=tile, anchor="nw")
        for ex in (300, 1500, 2700):                                # main entrance + sign
            sx = ex - o
            if -300 < sx < W:
                self.R(sx, top + 20, 230, 28, "#f0d5b0", "#8a5a3c")
                self.cv.create_text(sx + 115, top + 34, text="PYTHON HIGH SCHOOL", font=(FONT, 10, "bold"), fill="#4a3a2a")
                self.R(sx + 20, top + 60, 190, 130, "#8fb8d8", "#4d6c88")
                for k in range(1, 6):
                    self.R(sx + 20 + k * 32, top + 60, 2, 130, "#4d6c88")
                self.R(sx + 10, GY - 18, 210, 18, "#9a9aa0")
        for lx in (900, 2100):                                      # lockers
            sx = lx - o
            if -160 < sx < W:
                self.R(sx, GY - 110, 150, 110, "#6f8fc0", "#3a557f")
                for k in range(1, 6):
                    self.R(sx + k * 25, GY - 110, 2, 110, "#3a557f")
        for bx in range(0, 3600, 70):                               # bushes
            sx = bx - o
            if -80 < sx < W:
                self.cv.create_oval(sx, GY - 30, sx + 70, GY + 6, fill="#3aa04a", outline="")
        o2 = cam * .55
        for tx in range(0, 3400, 330):                              # trees (one pink!)
            sx = tx - o2
            if -120 < sx < W + 60:
                pink = (tx // 330) % 4 == 1
                self.R(sx + 22, GY - 95, 14, 95, "#7a4a24")
                self.cv.create_oval(sx - 10, GY - 190, sx + 70, GY - 70, fill="#e07fa8" if pink else "#2f8f3a", outline="")
                self.cv.create_oval(sx + 8, GY - 165, sx + 52, GY - 115, fill="#c0608a" if pink else "#1f6f2a", outline="")
        for lx in range(160, 3400, 660):                            # lamp posts
            sx = lx - o2
            if -30 < sx < W:
                self.R(sx, GY - 170, 6, 170, "#9a9aa0")
                self.R(sx - 8, GY - 182, 22, 12, "#d8c08a")

    # ---- level 3: open-air school corridor (louvered green windows, pillars, potted plants)
    def bg_hall(self, cam):
        self.R(0, 0, W, 38, "#f2ecd0")                                 # ceiling + lights
        self.R(0, 38, W, 6, "#d9cf9f")
        o = cam * .6
        for lx in range(int(o // 300) * 300 - 300, int(o) + W + 300, 300):
            self.R(lx - o + 60, 12, 120, 8, "#fff", "#bbb")
        self.R(0, GY - 34, W, 10, "#2a8a4f")                           # green stripe along the wall
        self.R(0, GY - 24, W, 24, "#e3cb78")
        tile = self.tile("hall")
        for wx in range(int(o // 220) * 220 - 220, int(o) + W + 220, 220):
            self.cv.create_image(wx - o + 24, 44, image=tile, anchor="nw")

    # ---- pre-rendered background tiles (one canvas item each instead of ~30)
    def tile(self, name):
        if name not in self.tiles:
            self.tiles[name] = self.build_sky(int(name[3:])) if name.startswith("sky") else getattr(self, "build_" + name)()
        return self.tiles[name]

    def build_hall(self):                                              # 176 x 356: window + pillar + plant
        r = Raster(176, GY - 44)
        sx, Y = 6, (lambda y: y - 44)
        r.box(sx, Y(GY - 215), 110, 150, "#6aa05a", "#3f6f3a")         # green frame
        r.rect(sx + 6, Y(GY - 209), 98, 138, "#4c6b55")                # dark mesh
        for k in range(0, 98, 14):
            r.line(sx + 6 + k, Y(GY - 209), sx + 6 + k + 14, Y(GY - 71), "#7fa586")
        for k in range(1, 5):
            r.rect(sx + 6, Y(GY - 209 + k * 27), 98, 5, "#9db8a2")     # louvers
        r.rect(sx - 6, Y(GY - 65), 122, 8, "#7a4a24")                  # wooden sill
        r.rect(sx + 140, 0, 30, GY - 78, "#dcc36c")                    # thick pillar
        r.rect(sx + 140, 0, 8, GY - 78, "#ecd98f")
        px = sx + 8                                                    # potted plant
        r.oval(px - 8, Y(GY - 50), px + 26, Y(GY - 16), "#3aa04a")
        r.oval(px + 4, Y(GY - 58), px + 30, Y(GY - 28), "#2f8f3a")
        r.box(px, Y(GY - 20), 18, 20, "#b0452d", "#6e2a1a")
        return r.img

    def build_campus(self):                                            # 260 x 190: five window columns + a pillar
        r = Raster(260, 190)
        for wx in range(0, 260, 52):
            for wy in (22, 110):
                r.box(wx, wy, 36, 40, "#8fb8d8", "#5b7c99")
                r.rect(wx + 17, wy, 2, 40, "#5b7c99")
        r.rect(37, 0, 14, 190, "#d1a77c")
        return r.img

    GROUND = [("#ecc98d", "#d9a86a", "#bf8a52", "#a2703f"),           # sandy street
              ("#78b955", "#5e9a42", "#a06b3a", "#7a4f28"),           # grass + soil
              ("#d9c59b", "#cbb487", "#c4ad7f", "#a89063")]           # corridor tiles

    def bg_street(self, cam):                                          # level 1: dawn street
        self.cloud_layer(cam, .1, ((60, 70, 1.3), (430, 40, 1.7), (720, 105, 1.1), (250, 120, 1.2)), "#fff0de", "#f2c3b2")
        self.ridge(cam, .16, 300, "#d29aa0", 11, 70)
        self.ridge(cam, .26, 345, "#b9808c", 23, 50)
        o = cam * .4
        for i in range(-1, 18):                                        # repeating houses
            sx, h = i * 185 - o, (105, 140, 120)[i % 3]
            if sx > W or sx < -190:
                continue
            self.R(sx, GY - h, 150, h, "#8d6070")
            self.cv.create_polygon(sx - 10, GY - h, sx + 75, GY - h - 30 - (i % 2) * 10, sx + 160, GY - h, fill="#5f3d50")
            if i % 2 == 0:
                self.R(sx + 28, GY - h + 28, 16, 20, "#f4c860")
            self.R(sx + 100, GY - h + 30, 16, 22, "#6a4558")
            self.R(sx + 60, GY - 36, 22, 36, "#3f2838")
        hx = 250 - cam * .5
        if -260 < hx < W:
            self.store(hx)

    def ground_art(self, cam):
        pal = self.GROUND[self.level]
        for x, y, w in self.ground:
            sx = x - cam
            if sx > W or sx + w < 0:
                continue
            a, b = max(sx, -30), min(sx + w, W + 30)
            self.R(sx, GY, w, H - GY, pal[2])
            self.R(sx, GY, w, 14, pal[1])
            self.R(sx, GY, w, 5, pal[0])
            first = int(a - sx) // 28 * 28
            if self.level < 2:
                for k in range(first, int(b - sx), 28):                # dirt dashes
                    qx, qy = sx + k + (k // 28 % 3) * 7, GY + 26 + (k // 28 % 4) * 14
                    self.cv.create_line(qx, qy, qx + 7, qy + 1, width=2, fill=pal[3], capstyle="round")
            else:
                for k in range(int(a - sx) // 70 * 70, int(b - sx), 70):
                    self.cv.create_line(sx + k, GY + 8, sx + k, H, width=2, fill=pal[3])
                self.cv.create_line(a, GY + 44, b, GY + 44, width=2, fill=pal[3])
            pts = []                                                   # inked, wobbly top edge (vertices pinned to the world)
            for k in range(int(a - sx) // 28, int((b - sx) / 28) + 2):
                dx, dy = self.wob(k + int(x), 1.3)
                pts += [sx + k * 28, GY + dy]
            self.cv.create_line(pts, width=5, fill=INK, smooth=True, capstyle="round")
            if self.level == 1:                                        # grass tufts
                for k in range(int(a - sx) // 42 * 42, int(b - sx), 42):
                    gx = sx + k + 9
                    self.cv.create_line(gx - 4, GY - 1, gx - 6, GY - 9, gx - 1, GY - 3, gx + 1, GY - 11, gx + 4, GY - 3, gx + 8,
                                        GY - 8, width=2, fill=INK, joinstyle="round", capstyle="round")
            for ex_ in (sx, sx + w):                                   # inked cliff edges of the pits
                if -10 < ex_ < W + 10 and (ex_ == sx and x > 0 or ex_ == sx + w and x + w < self.L["len"]):
                    self.cv.create_line(ex_, GY, ex_, H, width=5, fill=INK)
        col = ("#d49a5a", "#ecbd80") if self.level < 2 else ("#6d8fc4", "#93b2dc")
        for x, y, w in self.plats:                                     # benches / desks
            self.plat(x, y, w, col, cam)
        for m in self.dyn:                                             # moving (purple) and falling (red) platforms
            if m.st == "gone":
                continue
            jit = random.randint(-1, 1) if m.st == "shake" else 0
            self.plat(m.x + jit, m.y, m.w, ("#d0705f", "#f09a8a") if m.kind == "fall" else ("#8a5fd0", "#b48af0"), cam)

    def plat(self, wx, y, w, col, cam):
        sx = wx - cam
        if sx > W or sx + w < 0:
            return
        sd = int(wx) % 97
        self.hose([(sx + 11, y + 12), (sx + 11, y + 30)], "#6a4122", 4, sd)
        self.hose([(sx + w - 11, y + 12), (sx + w - 11, y + 30)], "#6a4122", 4, sd + 1)
        self.rectp(sx, y, w, 14, col[0], 3, sd + 2, .8)
        self.cv.create_line(sx + 5, y + 4.5, sx + w - 5, y + 4.5, width=2, fill=col[1], capstyle="round")

    def draw_enemy(self, e, ex, ey):
        d, sd, ph, k = (-1 if e.vx < 0 else 1), int(e.lo) % 97, e.x / 7, e.k
        student_top = ey
        if k == "dog":
            self.draw_dog(ex, ey, d, ph, sd)
        elif k == "student":
            look = (1 if sd % 2 else 0, 0)
            scale = .72
            student_top = ey + e.h - 48 * scale
            self.draw_student(ex + 17, student_top, scale, d, "run", ph, look)
        elif k == "pigeon":
            self.draw_bird(ex, ey, d, sd)
        elif k == "ball":
            self.draw_ball(ex, ey, sd)
        elif k == "plane":
            self.draw_plane(ex, ey, d, sd, e.pitch)
        elif k == "janitor":
            self.draw_janitor(ex, ey, d, ph, sd)
        else:
            self.draw_principal(ex, ey, d, ph, sd)
            for i in range(e.hp):
                self.draw_heart(ex + 20 + (i - (e.hp - 1) / 2) * 19, ey - 13, .75)
        if e.flash > 0 and k in ("student", "janitor"):
            cx = ex + e.w / 2
            cy = student_top - 7 if k == "student" else ey - 10
            for i in range(3):
                angle = self.tick / 8 + i * math.pi * 2 / 3
                sx, sy = cx + math.cos(angle) * 12, cy + math.sin(angle) * 7
                self.cv.create_oval(sx - 3, sy - 3, sx + 3, sy + 3,
                                    fill="#ffd23f", outline=INK, width=1)
            self.cv.create_line(cx - 9, cy + 6, cx - 3, cy + 11,
                                cx + 3, cy + 6, cx + 9, cy + 11,
                                width=2, fill="#7be06f", smooth=True)

    def draw_world(self):
        cam, p = self.cam, self.p
        self.sky(cam)
        self.ground_art(cam)
        if self.level == 2:
            for x, w in self.L.get("slip", []):
                sx = x + w / 2 - cam
                if -24 < sx < W + 24:
                    self.cv.create_line(sx, GY - 5, sx, GY - 13, fill="#70421f", width=3)
                    self.cv.create_polygon(sx - 14, GY - 12, sx, GY - 40, sx + 14, GY - 12,
                                           fill="#ffd23f", outline=INK, width=2)
                    self.cv.create_text(sx, GY - 23, text="!", font=(FONT, 12, "bold"), fill=INK)
                    self.cv.create_line(sx - 24, GY - 3, sx - 17, GY - 7, fill="#f3e5c4", width=2)
                    self.cv.create_line(sx + 17, GY - 7, sx + 24, GY - 3, fill="#f3e5c4", width=2)
        else:
            for x, w in self.L["pud"]:
                if -w < x - cam < W:
                    self.blob(x - cam + w / 2, GY - 2.5, w / 2, 4.6, "#6ab8f0", int(x) % 90, 2.5, 10, .6)
                    self.blob(x - cam + 14, GY - 3.6, 7, 1.3, "#d6efff", int(x) % 90 + 1, 0, 8, 0)
        d = self.door - cam                                            # Room 101 door
        if -90 < d < W:
            self.rectp(d, GY - 110, 70, 110, "#9a5a2e", 4, 81, .8)
            for q in (23, 47):
                self.cv.create_line(d + q, GY - 107, d + q, GY - 3, width=1.5, fill=INK)
            self.rectp(d + 14, GY - 95, 42, 36, "#cfeaf5", 3, 82, .5)
            self.cv.create_line(d + 35, GY - 93, d + 35, GY - 61, d + 35, GY - 77, d + 16, GY - 77, d + 54, GY - 77, width=1.5, fill=INK)
            self.blob(d + 58, GY - 47, 3.6, 3.6, "#ffd23f", 83, 2, 8, .2)
            self.rectp(d - 5, GY - 143, 80, 24, "#fbf3dc", 3, 84, .6)
            self.cv.create_text(d + 35, GY - 131, text="ROOM 101", font=(FONT, 10, "bold"), fill=INK)
        for x, y, on in self.coins:
            if on and -30 < x - cam < W:
                self.draw_coin(x - cam + 12, y + 12 + math.sin(self.tick / 10 + x) * 3, self.tick / 9 + x)
        for x, y, on in self.cups:
            if on and -30 < x - cam < W:
                self.draw_cup(x - cam, y + math.sin(self.tick / 10) * 3)
        for x, y, kind, on in self.pw:
            if on and -30 < x - cam < W:
                self.draw_power(x - cam, y + math.sin(self.tick / 9 + x) * 3, kind)
        if self.idc[2]:
            ix, iy = self.idc[0] - cam, self.idc[1] + math.sin(self.tick / 8) * 4
            self.draw_idcard(ix, iy)
            self.T(ix + 12, iy - 22, "ID!", 12, "#ffd23f", "n")
        for e in self.en:
            if not e.alive or not -60 < e.x - cam < W + 60:
                continue
            if e.flash > 0 and (self.tick // 3) % 2:                   # stunned boss blinks
                continue
            ex = e.x - cam
            if e.k == "plane":
                self.draw_plane_trail(ex, e.y, -1 if e.vx < 0 else 1, e.pitch)
            self.draw_enemy(e, ex, e.y)
        for dx, dy, vy, kind in self.drops:
            if -10 < dx - cam < W + 10:
                self.blob(dx - cam, dy, 4, 5.5, "#f4f4f4" if kind == "pigeon" else "#cdd8ea", int(dx) % 50, 2, 8, .3)
        if self.shield:                                                # umbrella held over the player's head
            self.draw_umbrella(p.x - cam + 13, p.y - 5, 17)
        if not (p.inv > 0 and (self.tick // 4) % 2):                   # player (blinks when hit)
            mode = "air" if not p.ground else "run" if p.vx else "idle"
            self.draw_student(p.x - cam + 13, p.y - 1, 1.0, p.face, mode, p.x / 11)
        for x, y, vx, vy, life, col in self.fx:
            r = 1.5 + life / 9
            self.cv.create_oval(x - cam - r, y - r, x - cam + r, y + r, fill=col, outline=INK, width=1)
        if self.shake > 0:                                             # screen shake when hurt (HUD stays still)
            k = self.shake / 14 * 5
            self.cv.move("all", random.uniform(-k, k), random.uniform(-k, k))
            self.shake -= 1
        self.hud()

    def draw_heartbeat_effect(self):
        phase = (self.tick % 72) / 72
        first = max(0, 1 - abs(phase - .08) / .08)
        second = .65 * max(0, 1 - abs(phase - .24) / .08)
        pulse = max(first, second)
        color = "#%02x%02x%02x" % (105 + int(120 * pulse), 18 + int(20 * pulse), 28 + int(24 * pulse))
        self.cv.create_rectangle(4, 4, W - 4, H - 4, fill="", outline=color, width=3 + int(4 * pulse))

    def hud(self):
        self.T(12, 5, "LIVES", 9, "#ffd23f")
        for i in range(max(0, self.lives)):
            self.draw_heart(27 + i * 25, 45, 1.0)
        self.draw_coin(20, 88, self.tick / 10, 7)
        self.T(38, 79, "COINS: %d" % self.ncoins, 9, "#ffd23f")
        self.T(38, 99, "NEXT LIFE: %d" % (25 - self.ncoins % 25), 9, "#ffd23f")
        y = 126
        if self.shield:
            self.T(12, y, "UMBRELLA READY", 10, "#ff8a94")
            y += 16
        if self.dj_t > 0:
            self.T(12, y, "SPRING SHOES %ds" % math.ceil(self.dj_t), 10, "#7be06f")
        self.T(W - 12, 5, "SCORE %06d" % self.score, 10, "#fff", "ne")
        left = max(0, math.ceil(self.tl))
        low = self.tl < 10 and (self.tick // 15) % 2
        self.T(W / 2, 5, "BELL %d:%02d" % (left // 60, left % 60), 18, "#ff5a5a" if low else "#ffd23f", "n")
        self.T(W / 2, 42, "LV%d %s [%s]" % (self.level + 1, self.L["name"], DIFFS[self.diff]["name"]), 9, "#f3e6c8", "n")
        self.draw_idcard(W - 172, 40, .75)
        self.T(W - 132, 51, "ID OK" if self.has_id else "NO ID", 9,
               "#7be06f" if self.has_id else "#ff5a5a", "w")
        if not self.snd.music_on or not self.snd.sfx_on:
            self.T(W - 12, 78, "MUSIC OFF" if not self.snd.music_on else "SFX OFF", 8, "#cfc4a8", "ne")
        self.T(W - 12, 99, "ESC MENU", 8, "#cfc4a8", "ne")
        if self.tt > 0:
            msg = self.toast
            w = len(msg) * 12 + 36
            self.rectp(W / 2 - w / 2, 80, w, 32, "#2b1a14", 3, 91, .8)
            self.T(W / 2, 86, msg, 12, "#fff6e0", "n")

    def draw_loading(self):
        self.R(0, 0, W, H, "#2b1a14")
        self.draw_student(W / 2, 96 + math.sin(self.tick / 12) * 4, 2.6, 1, "idle")
        self.T(W / 2, 262, "LOADING SOUNDS...", 18, "#ffd23f", "n")
        f = self.snd.done / max(1, self.snd.total)
        self.rectp(W / 2 - 150, 304, 300, 18, "#17110d", 3, 95, .5)
        self.R(W / 2 - 146, 308, 292 * f, 10, "#7be06f")
        self.T(W / 2, 336, "first launch only", 10, "#f3e6c8", "n")

    def draw_title(self, win=False):
        self.level = 0
        self.sky(self.tick * 0.5 % 600 if not win else 0)
        self.R(0, GY, W, H - GY, "#bf8a52")
        self.R(0, GY, W, 14, "#d9a86a")
        self.cv.create_line(0, GY, W, GY, width=5, fill=INK)
        self.draw_student(130, GY - 122 + math.sin(self.tick / 12) * 4, 2.6, 1, "idle")
        cx = W / 2 + 60
        self.T(cx, 14, "BEAT THE", 50, "#ffd23f", "n")
        self.T(cx, 74, "BELL!", 64, "#5aa9ff", "n")
        self.T(cx, 164, "DON'T BE LATE TO CLASS!", 14, "#fff", "n")
        if win:
            return
        top = min(self.data.get("unlocked", 0), len(LEVELS) - 1)
        self.T(W - 12, 8, "BEST %06d" % self.data.get("best", 0), 10, "#7be06f", "ne")
        if (self.tick // 25) % 2:                                    # 1) the main action
            self.T(cx, 206, "PRESS ENTER TO START", 22, "#7be06f", "n")
        self.card(cx - 200, 258, 400, 112)                           # 2) small options box
        self.T(cx, 272, "DIFFICULTY: %s  (D)" % DIFFS[self.diff]["name"], 12, "#ffd23f", "n")
        name = "LEVEL %d - %s" % (self.sel + 1, LEVELS[self.sel]["name"])
        self.T(cx, 302, ("< %s >" % name) if top else name, 12, "#ffd23f", "n")
        self.T(cx, 332, "OUTFIT: %s  (C)" % LOOK_BY[self.look]["short"], 12, "#ffd23f", "n")
        self.T(cx, 380, "H GUIDE   A/D MOVE   SPACE JUMP   P PAUSE   F11 FULL", 10, "#f3e6c8", "n")
        self.rectp(680, 420, 100, 40, "#2b1a14", 5, 71, 1.2)          # exit button (no inner lines)
        self.T(730, 440, "EXIT (Q)", 10, "#ff8a94", "center")


if __name__ == "__main__":
    import sprite_skin
    sprite_skin.install(Game)
    Game().root.mainloop()