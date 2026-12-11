import math, os, tkinter as tk
from functools import lru_cache

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sprites")
RES = 4                                      # PNG pixels per game pixel
FRAMES = dict(student_male=6, student_female=6, pe_male=6, pe_female=6, dog=4, pigeon=4,
              janitor=4, principal=4, dodgeball=4, coin=6)
# top-left of each PNG relative to the draw point
OFF = dict(dog=(-8.8, -6.6), pigeon=(-6.2, -4.8), janitor=(1.6, -.8), principal=(-8.6, -3.6),
           dodgeball=(-1.8, -1.8), coin=(-12.8, -12.9), coffee=(-.2, -15.6), id_card=(-3.9, -6.3),
           heart=(-10.8, -10.7), umbrella=(-15.1, -12.3), spring_shoes=(-2, -1.9))
sheets, cache = {}, {}


def sheet(name):
    if name not in sheets:
        path = os.path.join(DIR, name + ".png")
        sheets[name] = tk.PhotoImage(file=path) if os.path.exists(path) else None
    return sheets[name]


@lru_cache(maxsize=None)
def ratio(f):                                # closest whole-number zoom / subsample pair (memoised: called ~40x per frame)
    return min(((max(1, round(f * n)), n) for n in range(1, 13)), key=lambda p: abs(f - p[0] / p[1]))


def size(name):
    s = sheet(name)
    return s.width() / FRAMES.get(name, 1) / RES, s.height() / RES


seen_scale = None


def frame_image(cv, name, i, mult=1.0, flip=False):     # one zoomed (and maybe mirrored) animation frame, cached
    global seen_scale
    if seen_scale != (cv.scale_x, cv.scale_y):          # window size changed: the old zoom levels are dead weight
        cache.clear()
        seen_scale = (cv.scale_x, cv.scale_y)
    kx, nx = ratio(cv.scale_x * mult / RES)
    ky, ny = ratio(cv.scale_y * mult / RES)
    key = (name, i, kx, nx, ky, ny, flip)
    if key not in cache:
        s = sheet(name)
        w = s.width() // FRAMES.get(name, 1)
        frame = tk.PhotoImage(width=w, height=s.height())
        frame.tk.call(frame, "copy", s, "-from", i * w, 0, (i + 1) * w, s.height())
        img = frame.zoom(kx, ky).subsample(nx, ny)
        if flip:
            mirrored = tk.PhotoImage(width=img.width(), height=img.height())
            mirrored.tk.call(mirrored, "copy", img, "-subsample", -1, 1)
            img = mirrored
        cache[key] = img
    return cache[key]


def blit(cv, name, i, x, y, mult=1.0, flip=False):      # x, y = top-left in game coordinates
    tk.Canvas.create_image(cv, x * cv.scale_x + cv.view_x, y * cv.scale_y + cv.view_y,
                           image=frame_image(cv, name, i, mult, flip), anchor="nw")


def install(Game):
    def swap(method, name_of, draw):
        original = getattr(Game, method)

        def new(self, *a, **kw):
            if sheet(name_of(self, *a, **kw)):
                draw(self, *a, **kw)
            else:
                original(self, *a, **kw)
        setattr(Game, method, new)

    # ---- student
    def who(self, ox, top, k=1.0, face=1, mode="idle", phase=0.0, look=None):
        girl, pe = look or getattr(self, "look", (0, 0))
        return (("pe_female" if girl else "pe_male") if pe else
                ("student_female" if girl else "student_male"))

    def student(self, ox, top, k=1.0, face=1, mode="idle", phase=0.0, look=None):
        step = int(math.sin(phase) * 2)
        i = 5 if mode == "air" else 0 if mode != "run" else 2 if step > 0 else 4 if step < 0 else 1
        blit(self.cv, who(self, ox, top, look=look), i, ox - 16 * k, top, k, face < 0)
    swap("draw_student", who, student)

    # ---- enemies: ax = the point they mirror around
    def enemy(name, i, ex, ey, d, ax, cv):
        ox, oy = OFF[name]
        w = size(name)[0]
        x = ex + ax + (ox - ax) if d > 0 else ex + ax - (ox - ax) - w
        blit(cv, name, i, x, ey + oy, 1.0, d < 0)

    quarter = lambda a: int(a / (math.pi / 2) + .5) % 4
    swap("draw_dog", lambda *a: "dog",
         lambda self, ex, ey, d, ph, sd: enemy("dog", quarter(ph), ex, ey, d, 21, self.cv))
    swap("draw_bird", lambda *a: "pigeon",
         lambda self, ex, ey, d, sd: enemy("pigeon", quarter(self.tick * .5), ex, ey, d, 17, self.cv))
    swap("draw_janitor", lambda *a: "janitor",
         lambda self, ex, ey, d, ph, sd: enemy("janitor", quarter(ph), ex, ey, d, 17, self.cv))
    swap("draw_principal", lambda *a: "principal",
         lambda self, ex, ey, d, ph, sd: enemy("principal", quarter(ph), ex, ey, d, 20, self.cv))
    swap("draw_ball", lambda *a: "dodgeball",
         lambda self, ex, ey, sd: enemy("dodgeball", int(ex / 14 / (math.pi / 8)) % 4, ex, ey, 1, 15, self.cv))

    # ---- items: (x, y) = draw point, m = size multiplier
    def item(name, x, y, m=1.0, i=0):
        def run(cv):
            ox, oy = OFF[name]
            blit(cv, name, i, x + ox * m, y + oy * m, m)
        return run

    swap("draw_coin", lambda *a: "coin",
         lambda self, cx, cy, ph, r=11: item("coin", cx, cy, r / 11, int((ph % math.pi) / (math.pi / 6)) % 6)(self.cv))
    swap("draw_cup", lambda *a: "coffee", lambda self, x, y: item("coffee", x, y)(self.cv))
    swap("draw_idcard", lambda *a: "id_card",
         lambda self, x, y, k=1.0, tilt=-.15: item("id_card", x, y, k)(self.cv))
    swap("draw_heart", lambda *a: "heart", lambda self, cx, cy, k=1.0: item("heart", cx, cy, k)(self.cv))
    swap("draw_umbrella", lambda *a: "umbrella", lambda self, cx, cy, r: item("umbrella", cx, cy, r / 13)(self.cv))

    # ---- warm-up: the game calls these a few at a time (see Game.warm) so no frame has to build a sprite mid-level
    def skin_jobs(self):
        cv, lv = self.cv, self.level
        first = (("dog", "pigeon"), ("student_male", "student_female", "pigeon"), ("dodgeball", "janitor", "principal"))[lv]
        plan = [(who(self, 0, 0), 1.0, (False, True))]                           # the player, both directions
        plan += [(n, .72 if n.startswith("student") else 1.0, (False, True)) for n in first]
        plan += [(n, 1.0, (False, True)) for n in ("dog", "pigeon", "janitor", "principal")]
        plan += [("student_male", .72, (False, True)), ("student_female", .72, (False, True)),
                 ("dodgeball", 1.0, (False,)), ("coin", 1.0, (False,)), ("coin", 7 / 11, (False,)),
                 ("coffee", 1.0, (False,)), ("id_card", 1.0, (False,)), ("id_card", .75, (False,)),
                 ("heart", 1.0, (False,)), ("heart", .75, (False,)), ("umbrella", 17 / 13, (False,)),
                 ("umbrella", 1.0, (False,)), ("spring_shoes", 1.0, (False,))]
        return [lambda n=n, i=i, m=m, f=f: frame_image(cv, n, i, m, f)
                for n, m, flips in plan if sheet(n)
                for i in range(FRAMES.get(n, 1)) for f in flips]
    Game.skin_jobs = skin_jobs

    power = Game.draw_power

    def draw_power(self, ex, ey, kind):
        if kind != "umb" and sheet("spring_shoes"):
            item("spring_shoes", ex, ey)(self.cv)
        else:
            power(self, ex, ey, kind)
    Game.draw_power = draw_power