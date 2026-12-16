"""Share cards for the passing section (1200x630 JPEG, docs/passing/og/).

The Trade Card look: dark indigo, purple-to-pink gradient, rounded panels,
Poppins (build/fonts, SIL Open Font License; used only here, at build time,
never served). Headshots sit on a light grey circle. Every card shows
"hoopsmatic.com/lineups/passing" underneath.

A card is drawn again only when what it shows changes (its version is a hash
of its contents), so git does not churn on unchanged pictures.
"""
import hashlib
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FACES = os.path.join(ROOT, 'docs', 'faces')
RENDER_V = '3'  # bump when the drawing code changes
W, H = 1200, 630
BG = (13, 10, 34)
BRAND_A = (139, 124, 255)
BRAND_B = (255, 92, 168)
TEAM_COLORS = {'ATL': '#C8102E', 'BOS': '#007A33', 'BKN': '#555555', 'CHA': '#00788C', 'CHI': '#CE1141',
               'CLE': '#860038', 'DAL': '#00538C', 'DEN': '#FEC524', 'DET': '#C8102E', 'GSW': '#FFC72C',
               'HOU': '#CE1141', 'IND': '#FDBB30', 'LAC': '#C8102E', 'LAL': '#FDB927', 'MEM': '#5D76A9',
               'MIA': '#98002E', 'MIL': '#00471B', 'MIN': '#78BE20', 'NOP': '#C8102E', 'NYK': '#F58426',
               'OKC': '#007AC1', 'ORL': '#0077C0', 'PHI': '#006BB6', 'PHX': '#E56020', 'POR': '#E03A3E',
               'SAC': '#5A2D81', 'SAS': '#C4CED4', 'TOR': '#CE1141', 'UTA': '#F9A01B', 'WAS': '#E31837'}


def _face_sig(pid):
    p = os.path.join(FACES, f'{pid}.webp')
    return os.path.getsize(p) if os.path.exists(p) else 0


def version(spec):
    s = dict(spec)
    for k in ('a', 'b'):
        if k in s:
            s['face_' + k] = _face_sig(s[k])
    raw = json.dumps(s, sort_keys=True) + RENDER_V
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()[:10]


def _font(weight, size):
    from PIL import ImageFont
    return ImageFont.truetype(os.path.join(HERE, 'fonts', f'Poppins-{weight}.ttf'), size)


def _gradient(w, h):
    from PIL import Image
    g = Image.new('RGB', (w, h))
    px = g.load()
    for x in range(w):
        t = x / max(w - 1, 1)
        c = tuple(int(BRAND_A[i] + (BRAND_B[i] - BRAND_A[i]) * t) for i in range(3))
        for y in range(h):
            px[x, y] = c
    return g


def _hex(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _base():
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new('RGB', (W, H), BG)
    glow = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(glow)
    d.ellipse((-200, -260, 560, 420), fill=(52, 38, 120))
    d.ellipse((760, 300, 1480, 900), fill=(96, 28, 82))
    glow = glow.filter(ImageFilter.GaussianBlur(140))
    im = Image.blend(im, glow, .85)
    return im


def _panel(im, box, r=28):
    from PIL import Image, ImageDraw
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rounded_rectangle(box, r, fill=(255, 255, 255, 14), outline=(255, 255, 255, 30), width=2)
    im.paste(ov, (0, 0), ov)


def _grad_text(im, xy, text, font):
    from PIL import Image, ImageDraw
    l, t, r, b = font.getbbox(text)
    w, h = r - l + 4, b - t + 4
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).text((-l + 2, -t + 2), text, font=font, fill=255)
    im.paste(_gradient(w, h), (xy[0] + l - 2, xy[1] + t - 2), mask)


def _fit(text, weight, size, maxw):
    f = _font(weight, size)
    while f.getlength(text) > maxw and size > 20:
        size -= 2
        f = _font(weight, size)
    return f


def _footer(im):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    f = _font('SemiBold', 30)
    txt = 'hoopsmatic.com/lineups/passing'
    w = f.getlength(txt)
    x = (W - w) / 2
    d.text((x, 556), txt, font=f, fill=(255, 255, 255))
    g = _gradient(int(w), 5)
    im.paste(g, (int(x), 600))


def _face(im, pid, cx, cy, r):
    """A headshot on a light grey circle; nothing drawn when there is no photo."""
    from PIL import Image, ImageDraw
    p = os.path.join(FACES, f'{pid}.webp')
    ring = Image.new('L', (2 * r + 16, 2 * r + 16), 0)
    ImageDraw.Draw(ring).ellipse((0, 0, 2 * r + 15, 2 * r + 15), fill=255)
    im.paste(_gradient(2 * r + 16, 2 * r + 16), (cx - r - 8, cy - r - 8), ring)
    disc = Image.new('RGB', (2 * r, 2 * r), (232, 232, 237))
    mask = Image.new('L', (2 * r, 2 * r), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 2 * r - 1, 2 * r - 1), fill=255)
    if os.path.exists(p):
        f = Image.open(p).convert('RGBA').resize((2 * r, 2 * r), Image.LANCZOS)
        disc.paste(f, (0, 0), f)
    im.paste(disc, (cx - r, cy - r), mask)


def _deco_net(im, box, color, n=9, seed=7):
    """A small decorative passing network (circles and lines), the same on
    every build."""
    from PIL import Image, ImageDraw
    import random
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    R = min(x1 - x0, y1 - y0) / 2 - 30
    pts = [(cx + R * math.cos(-math.pi / 2 + 2 * math.pi * i / n), cy + R * math.sin(-math.pi / 2 + 2 * math.pi * i / n)) for i in range(n)]
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for i in range(n):
        for j in range(i + 1, n):
            if rnd.random() < .45:
                w = rnd.choice([2, 3, 5, 8, 12])
                d.line([pts[i], pts[j]], fill=color + (int(60 + 12 * w),), width=w)
    for i, (x, y) in enumerate(pts):
        r = rnd.choice([12, 16, 20, 26])
        d.ellipse((x - r, y - r, x + r, y + r), fill=color + (255,), outline=(255, 255, 255, 255), width=3)
    im.paste(ov, (0, 0), ov)


def draw(spec):
    from PIL import ImageDraw
    im = _base()
    d = ImageDraw.Draw(im)
    k = spec['kind']
    if k == 'duo':
        _panel(im, (50, 44, 1150, 530))
        _face(im, spec['a'], 250, 210, 120)
        _face(im, spec['b'], 950, 210, 120)
        # arrow from passer to scorer
        g = _gradient(380, 14)
        im.paste(g, (410, 204))
        d.polygon([(800, 190), (836, 211), (800, 232)], fill=BRAND_B)
        title = f"{spec['na']} to {spec['nb']}"
        f = _fit(title, 'Bold', 54, 1040)
        d.text(((W - f.getlength(title)) / 2, 360), title, font=f, fill=(255, 255, 255))
        sub = f"Assists both ways, {spec['span']}"
        f2 = _font('Medium', 32)
        d.text(((W - f2.getlength(sub)) / 2, 440), sub, font=f2, fill=(255, 255, 255, 190))
    elif k == 'team':
        _panel(im, (50, 44, 1150, 530))
        col = _hex(TEAM_COLORS.get(spec['code'], '#8B7CFF'))
        _deco_net(im, (720, 60, 1130, 520), col)
        f = _fit(spec['name'], 'Bold', 64, 620)
        d.text((100, 170), spec['name'], font=f, fill=(255, 255, 255))
        _grad_text(im, (100, 270), 'Passing network', _font('Bold', 58))
        d.text((100, 370), 'Who passes to whom, this season', font=_font('Medium', 30), fill=(205, 205, 230))
    else:
        _panel(im, (50, 44, 1150, 530))
        _deco_net(im, (740, 60, 1130, 520), BRAND_A, n=10, seed=3)
        if k == 'alltime':
            d.text((100, 150), 'Best passing duos', font=_font('Bold', 66), fill=(255, 255, 255))
            _grad_text(im, (100, 250), 'since 1996-97', _font('Bold', 66))
            d.text((100, 370), 'Most assists between two teammates', font=_font('Medium', 30), fill=(205, 205, 230))
        else:
            d.text((100, 150), 'NBA passing', font=_font('Bold', 72), fill=(255, 255, 255))
            _grad_text(im, (100, 250), 'Who assists whom', _font('Bold', 62))
            d.text((100, 370), 'Updated after every game night', font=_font('Medium', 30), fill=(205, 205, 230))
    _footer(im)
    return im


def render(cards, out, state_dir):
    """Write every card whose version changed; remove cards no page uses."""
    od = os.path.join(out, 'og')
    os.makedirs(od, exist_ok=True)
    state_p = os.path.join(state_dir, 'cards.json')
    state = {}
    if os.path.exists(state_p):
        with open(state_p) as f:
            state = json.load(f)
    new = {}
    drawn = 0
    for name_, spec in sorted(cards.items()):
        v = version(spec)
        new[name_] = v
        p = os.path.join(od, f'{name_}.jpg')
        if state.get(name_) == v and os.path.exists(p):
            continue
        draw(spec).save(p, 'JPEG', quality=86, optimize=True, progressive=True)
        drawn += 1
    for fn in os.listdir(od):
        if fn.endswith('.jpg') and fn[:-4] not in new:
            os.remove(os.path.join(od, fn))
    with open(state_p, 'w') as f:
        json.dump(new, f, indent=0, sort_keys=True)
        f.write('\n')
    print(f'passing cards: {drawn} drawn, {len(new)} in all')
