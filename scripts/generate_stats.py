"""Profil README için istatistik kartı, günlük grafik ve proje kartlarını üretir.

İstatistik kartı ve grafik yalnızca USER'ın commit'lerini sayar; proje kartları
ekipteki herkesin commit'lerini sayar. Depo listesi koda yazılmaz (gizli depo adları herkese açık
depoya gitmesin diye):
  - GitHub Actions'ta: STATS_CONFIG gizli ayarından (secret) okunur.
  - Yerelde: ev klasöründeki ~/.profile-stats.json dosyasından (depo klasörünün DIŞINDA,
    yani yanlışlıkla bile depoya eklenemez).
Biçim: {"user": "kullanici", "repos": {"sahip/depo": "Web", ...}}
Kategoriler: Web, Backend, Frontend, Otomasyon, Oyun, Uygulama.
Kullanım:  python scripts/generate_stats.py
"""
import os
import sys
import re
import base64
import urllib.request
import json
import subprocess
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TZ = timezone(timedelta(hours=3))  # Türkiye
OUT = ROOT / "assets"


def load_config():
    if (ROOT / "stats.config.json").exists():
        sys.exit("stats.config.json depo klasöründe olmamalı; ~/.profile-stats.json konumuna taşı.")
    raw = os.environ.get("STATS_CONFIG") or (Path.home() / ".profile-stats.json").read_text(encoding="utf-8")
    cfg = json.loads(raw)
    return cfg["user"], cfg["repos"], {e.lower() for e in cfg.get("emails", [])}


USER, REPOS, EMAILS = load_config()  # e-postalar: ad değişince eski commit'ler de sayılsın

BG, BORDER, TEXT, MUTED = "#0D1117", "#30363D", "#C9D1D9", "#8B949E"
PURPLE, PINK, BLUE = "#7B5CFA", "#EB459E", "#0EA5E9"
LEVELS = ["#161B22", "#3B2A7A", "#5A3FC0", "#7B5CFA", "#B9A6FF"]
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif"
AYLAR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def fetch():
    """İstatistik kartı ve grafik: yalnızca USER'ın commit'leri.
    Proje kartları (per_cat): ekipteki herkesin commit'leri.
    Kullanıcı commit'leri GitHub'daki gibi depo başına sayılır; ekip sayısında kopyalar bir kez sayılır."""
    seen, team_seen, days, repos, times = set(), set(), Counter(), set(), []
    per_cat = {}  # kategori -> [proje sayısı, ekibin commit sayısı]
    for n, (repo, cat) in enumerate(REPOS.items(), 1):
        res = subprocess.run(
            ["gh", "api", "--paginate", f"repos/{repo}/commits?per_page=100",
             "--jq", '.[] | [.sha, (.author.login // ""), .commit.author.date, (.commit.author.email // "")] | @json'],
            capture_output=True, text=True, encoding="utf-8",
        )
        if res.returncode != 0:
            # Action kayıtları herkese açık: depo adını ya da hata metnini yazdırma.
            sys.exit(f"{n}. depo okunamadı (token yetkisini kontrol et).")
        out = res.stdout
        team = 0
        for line in out.splitlines():
            sha, login, when, email = json.loads(line)
            if sha not in team_seen:
                team_seen.add(sha)
                team += 1
            if login != USER and email.lower() not in EMAILS:
                continue
            repos.add(repo)  # GitHub gibi: her depodaki commit ayrı sayılır
            t = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(TZ)
            times.append(t)
            days[t.date()] += 1
        c = per_cat.setdefault(cat, [0, 0])
        c[0] += 1
        c[1] += team
    return days, len(repos), sorted(times), per_cat


def coding_hours(times, max_gap=timedelta(hours=2), first=timedelta(minutes=30)):
    """git-hours yöntemi: 2 saatten kısa aralıklar çalışma sayılır, her oturuma +30 dk."""
    total = timedelta()
    for prev, cur in zip([None] + times[:-1], times):
        gap = cur - prev if prev else None
        total += gap if gap is not None and gap < max_gap else first
    return round(total.total_seconds() / 3600)


def peak_hour(times, hours=range(24)):
    c = Counter(t.hour for t in times if t.hour in hours)
    return c.most_common(1)[0][0] if c else 0


NIGHT = range(0, 6)  # 00:00-05:59


def streaks(days, today):
    active = sorted(days)
    longest = run = 0
    prev = None
    for d in active:
        run = run + 1 if prev and (d - prev).days == 1 else 1
        longest = max(longest, run)
        prev = d
    current, d = 0, today
    if d not in days:
        d -= timedelta(days=1)
    while d in days:
        current += 1
        d -= timedelta(days=1)
    return current, longest


def fmt(n):
    return f"{n:,}".replace(",", ".")


def frame(W, H):
    """İnce, kibar çerçeve: yuvarlak köşe, soluk mor-pembe kenar, hafif zemin geçişi."""
    return ('<defs>'
            '<linearGradient id="fbg" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="#131826"/><stop offset="1" stop-color="{BG}"/></linearGradient>'
            '<linearGradient id="fedge" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{PURPLE}" stop-opacity="0.55"/>'
            f'<stop offset="0.5" stop-color="{BORDER}" stop-opacity="0.9"/>'
            f'<stop offset="1" stop-color="{PINK}" stop-opacity="0.45"/></linearGradient>'
            '</defs>'
            f'<rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="14" fill="url(#fbg)" stroke="url(#fedge)" stroke-width="1.5"/>')


def stats_svg(days, project_count, today, times):
    total = sum(days.values())
    current, longest = streaks(days, today)
    best_day, best = max(days.items(), key=lambda kv: kv[1]) if days else (today, 0)
    W, H = 840, 200
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
         frame(W, H),
         f'<text x="28" y="40" font-family="{FONT}" font-size="18" font-weight="600" fill="{PURPLE}">tunahanlab · GitHub İstatistikleri</text>']
    # Sol panel: 2x2 metrik kutucukları
    def glyph(kind, cx, cy, col):
        if kind == "commit":
            return (f'<line x1="{cx-8}" y1="{cy}" x2="{cx+8}" y2="{cy}" stroke="{col}" stroke-width="2" stroke-linecap="round"/>'
                    f'<circle cx="{cx}" cy="{cy}" r="4" fill="{BG}" stroke="{col}" stroke-width="2"/>')
        if kind == "folder":
            return (f'<path d="M{cx-8} {cy-5} h5 l2 2 h9 v9 h-16 z" fill="none" stroke="{col}" stroke-width="2" stroke-linejoin="round"/>')
        if kind == "calendar":
            return (f'<rect x="{cx-7}" y="{cy-6}" width="14" height="13" rx="2" fill="none" stroke="{col}" stroke-width="2"/>'
                    f'<line x1="{cx-7}" y1="{cy-2}" x2="{cx+7}" y2="{cy-2}" stroke="{col}" stroke-width="2"/>')
        return f'<path d="M{cx+1} {cy-8} L{cx-5} {cy+1} H{cx} L{cx-1} {cy+8} L{cx+5} {cy-1} H{cx} Z" fill="{col}"/>'
    tiles = [
        ("commit", fmt(total), "Toplam commit", PURPLE),
        ("folder", str(project_count), "Katkı verilen proje", BLUE),
        ("calendar", str(len(days)), "Aktif gün", PINK),
        ("bolt", str(best), f"En yoğun gün · {best_day.day} {AYLAR[best_day.month - 1]}", "#F59E0B"),
    ]
    tw, th, tg = 190, 56, 12
    for i, (kind, val, label, col) in enumerate(tiles):
        tx = 28 + (i % 2) * (tw + tg)
        ty = 58 + (i // 2) * (th + tg)
        p.append(f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="8" fill="#161B22" stroke="{BORDER}"/>')
        p.append(f'<rect x="{tx+12}" y="{ty+12}" width="32" height="32" rx="8" fill="{col}" fill-opacity="0.15"/>')
        p.append(glyph(kind, tx + 28, ty + 28, col))
        p.append(f'<text x="{tx+56}" y="{ty+27}" font-family="{FONT}" font-size="18" font-weight="700" fill="{TEXT}">{val}</text>')
        p.append(f'<text x="{tx+56}" y="{ty+44}" font-family="{FONT}" font-size="11" fill="{MUTED}">{label}</text>')
    p.append(f'<line x1="440" y1="30" x2="440" y2="{H-30}" stroke="{BORDER}"/>')
    # Sağ panel: son 14 günün commit grafiği + seri metrikleri
    p.append('<defs><linearGradient id="bar" x1="0" y1="1" x2="0" y2="0">'
             f'<stop offset="0" stop-color="{PURPLE}"/><stop offset="1" stop-color="{PINK}"/></linearGradient></defs>')
    x0, x1, top, base = 470, 812, 52, 112
    p.append(f'<text x="{x0}" y="40" font-family="{FONT}" font-size="12" font-weight="600" fill="{MUTED}">SON 14 GÜN</text>')
    last = [today - timedelta(days=13 - i) for i in range(14)]
    vals = [days.get(d, 0) for d in last]
    peak = max(vals) or 1
    gap = 6
    bw = (x1 - x0 - gap * 13) / 14
    for i, (d, v) in enumerate(zip(last, vals)):
        bx = x0 + i * (bw + gap)
        if v:
            h = max(4, (base - top) * v / peak)
            p.append(f'<rect x="{bx:.1f}" y="{base - h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="3" fill="url(#bar)">'
                     f'<title>{d.day} {AYLAR[d.month-1]}: {v} commit</title></rect>')
        else:
            p.append(f'<rect x="{bx:.1f}" y="{base - 3}" width="{bw:.1f}" height="3" rx="1.5" fill="{BORDER}"/>')
    p.append(f'<text x="{x0}" y="{base + 16}" font-family="{FONT}" font-size="10" fill="{MUTED}">{last[0].day} {AYLAR[last[0].month-1]}</text>')
    p.append(f'<text x="{x1}" y="{base + 16}" text-anchor="end" font-family="{FONT}" font-size="10" fill="{MUTED}">Bugün</text>')
    ph = peak_hour(times, NIGHT)
    metrics = [(x0, "~" + fmt(coding_hours(times)), "saat", "Kodlama süresi", PINK),
               (x0 + 120, f"{ph:02d}:00", "", "En aktif gece saati", PURPLE),
               (x0 + 240, str(longest), "gün", "En uzun seri", BLUE)]
    for mx, val, unit, label, col in metrics:
        p.append(f'<text x="{mx}" y="160" font-family="{FONT}" font-size="22" font-weight="700" fill="{col}">{val}'
                 f'<tspan font-size="12" font-weight="600" fill="{MUTED}">{" " + unit if unit else ""}</tspan></text>')
        p.append(f'<text x="{mx}" y="177" font-family="{FONT}" font-size="11" fill="{MUTED}">{label}</text>')
    p.append("</svg>")
    return "\n".join(p)


def heatmap_svg(days, today):
    start = today - timedelta(weeks=52)
    start -= timedelta(days=start.weekday())  # Pazartesi
    peak = max(days.values()) if days else 1
    cell, gap, left, top = 13, 3, 40, 34
    weeks = (today - start).days // 7 + 1
    W = left + weeks * (cell + gap) + 20
    H = top + 7 * (cell + gap) + 40
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
         frame(W, H)]
    for i, name in ((0, "Pzt"), (2, "Çar"), (4, "Cum")):
        p.append(f'<text x="8" y="{top + i*(cell+gap) + 10}" font-family="{FONT}" font-size="10" fill="{MUTED}">{name}</text>')
    last_month = None
    for w in range(weeks):
        x = left + w * (cell + gap)
        first = start + timedelta(weeks=w)
        if first.month != last_month:
            p.append(f'<text x="{x}" y="{top-10}" font-family="{FONT}" font-size="10" fill="{MUTED}">{AYLAR[first.month-1]}</text>')
            last_month = first.month
        for dow in range(7):
            d = first + timedelta(days=dow)
            if d > today:
                continue
            n = days.get(d, 0)
            lvl = 0 if n == 0 else min(4, 1 + int(3 * n / peak))
            p.append(f'<rect x="{x}" y="{top + dow*(cell+gap)}" width="{cell}" height="{cell}" rx="3" fill="{LEVELS[lvl]}"><title>{d.isoformat()}: {n} commit</title></rect>')
    ly = H - 18
    p.append(f'<text x="{W-170}" y="{ly+10}" font-family="{FONT}" font-size="10" fill="{MUTED}">Az</text>')
    for i, c in enumerate(LEVELS):
        p.append(f'<rect x="{W-150 + i*16}" y="{ly}" width="12" height="12" rx="3" fill="{c}"/>')
    p.append(f'<text x="{W-66}" y="{ly+10}" font-family="{FONT}" font-size="10" fill="{MUTED}">Çok</text>')
    p.append("</svg>")
    return "\n".join(p)


SI = "https://cdn.simpleicons.org/"
IC = "https://api.iconify.design/"
_icon_cache = {}


def icon(url, x, y, size):
    """Logoyu indirip SVG'nin içine gömer (GitHub, görselin dışarıdan bir şey yüklemesine izin vermez)."""
    if url not in _icon_cache:
        req = urllib.request.Request(url, headers={"User-Agent": "profile-stats"})
        _icon_cache[url] = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
    m = re.search(r"<svg([^>]*)>(.*)</svg>", _icon_cache[url], re.S)
    attrs, inner = m.groups()
    vb = re.search(r'viewBox="([^"]+)"', attrs).group(1)
    fill = re.search(r'\sfill="([^"]+)"', attrs)
    f = f' fill="{fill.group(1)}"' if fill else ""
    inner = re.sub(r"<title>.*?</title>", "", inner)
    return f'<svg x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" viewBox="{vb}"{f}>{inner}</svg>'


def mdi(name, color):
    return f"{IC}mdi/{name}.svg?color=%23{color.lstrip('#')}"


L = "C9D1D9"
ICONS = {
    "ts": SI + "typescript", "js": SI + "javascript", "html": SI + "html5", "css": SI + "css",
    "java": SI + "openjdk/" + L, "py": SI + "python", "cpp": SI + "cplusplus", "node": SI + "nodedotjs",
    "next": SI + "nextdotjs/" + L, "react": SI + "react", "prisma": SI + "prisma/" + L, "mongoose": SI + "mongoose",
    "zod": SI + "zod", "mongo": SI + "mongodb", "docker": SI + "docker", "git": SI + "git", "eslint": SI + "eslint",
    "siemens": SI + "siemens", "hmi": mdi("monitor-dashboard", "009999"),
    "knobs": IC + "fluent-emoji-flat/control-knobs.svg", "arm": IC + "fluent-emoji-flat/mechanical-arm.svg",
    "solidworks": SI + "dassaultsystemes", "autocad": SI + "autocad",
    "android": mdi("android", "3DDC84"), "apple": mdi("apple", L), "windows": mdi("microsoft-windows", "0EA5E9"),
    "cs": mdi("language-csharp", "A179DC"), "dotnet": SI + "dotnet/A78BFA", "electron": SI + "electron/9FEAF9",
    "discord": SI + "discord/5865F2", "site": mdi("web", "00D1D1"),
    "webgl": SI + "webgl/E5484D", "onnx": SI + "onnx/" + L,
}
CATS = [  # ad, mdi simgesi, renk, logolar (ekip projelerindeki teknolojiler ve platformlar)
    ("Web", "web", "#0EA5E9", ["ts", "next", "react", "prisma", "html"]),
    ("Backend", "database", "#7B5CFA", ["node", "mongo", "docker"]),
    ("Frontend", "palette", "#22C55E", ["html", "css", "js"]),
    ("Otomasyon", "cog", "#F59E0B", ["node", "mongo", "docker"]),
    ("Oyun", "gamepad-variant", "#EB459E", ["java", "py", "js"]),
    ("Uygulama", "cellphone-link", "#14B8A6", ["android", "apple", "windows"]),
]
SOON = []  # yakında kartları: (ad, mdi simgesi, logolar)
SKILLS = [  # başlık, mdi simgesi, maddeler (logo, ad, seviye 0-5 ya da None)
    ("Diller", "code-tags", [("js", "JavaScript", 5), ("ts", "TypeScript", 4), ("html", "HTML / CSS", 4),
                             ("java", "Java", 3), ("py", "Python", 3), ("cpp", "C++", 3), ("cs", "C#", 3)]),
    ("Framework'ler", "puzzle", [("react", "React", None), ("next", "Next.js", None), ("prisma", "Prisma", None),
                                 ("mongoose", "Mongoose", None), ("zod", "Zod", None),
                                 ("electron", "Electron", None), ("dotnet", ".NET / WPF", None)]),
    ("Araçlar", "tools", [("node", "Node.js", None), ("docker", "Docker", None), ("mongo", "MongoDB", None),
                          ("git", "Git", None), ("eslint", "ESLint", None),
                          ("webgl", "WebGL", None), ("onnx", "ONNX Runtime", None)]),
    ("Mekatronik", "cog", [("siemens", "Siemens TIA Portal (PLC)", None), ("hmi", "Siemens HMI", None),
                           ("knobs", "Kontrol Sistemleri", None), ("arm", "Robotik", None),
                           ("solidworks", "SolidWorks", None), ("autocad", "AutoCAD", None)]),
]
APPS = [  # herkese açık uygulamalar: dosya, ad, mdi simgesi, renk, açıklama satırları, logolar
    ("app-baglanti-paneli", "Bağlantı Paneli", "speedometer", BLUE,
     ["Discord, Roblox ve oyunlar için ping, WARP,", "ses ve yayın ayarları tek panelde."],
     ["cs", "dotnet", "windows"]),
    ("app-tasarim-panelim", "Tasarım Panelim", "palette", PINK,
     ["Türkçe tasarım programı: hazır şablonlar,", "411 efekt, yazı stilleri ve animasyon."],
     ["js", "electron", "webgl", "onnx", "windows"]),
]
AEROKAI_COLOR = "#00D1D1"
LOBITO_COLOR = "#FF2DAA"
PUBLIC_NAMES = {"lobito"}  # gizli kod deposuyla aynı adı taşıyan, herkese açık tanıtımı olan projeler
HEAD_COLORS = [PURPLE, "#22C55E", BLUE, PINK]


def text(x, y, s, size=13, weight=400, fill=TEXT, anchor="start"):
    s = s.replace("&", "&amp;").replace("<", "&lt;")
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}">{s}</text>')


def skills_svg():
    W = 840
    rows = max(len(items) for _, _, items in SKILLS)
    head_h, row_h, pad = 56, 30, 20
    H = head_h + rows * row_h + pad + 8
    colw = (W - 2 * pad) / len(SKILLS)
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', frame(W, H)]
    for ci, (title, ic, items) in enumerate(SKILLS):
        x0 = pad + ci * colw
        if ci:
            p.append(f'<line x1="{x0:.1f}" y1="18" x2="{x0:.1f}" y2="{H-18}" stroke="{BORDER}" stroke-opacity="0.7"/>')
        cx = x0 + colw / 2
        tw = len(title) * 7.6
        p.append(icon(mdi(ic, HEAD_COLORS[ci]), cx - tw / 2 - 12, 20, 18))
        p.append(text(cx + 12, 34, title, 14, 700, TEXT, "middle"))
        for ri, (key, name, lvl) in enumerate(items):
            y = head_h + ri * row_h + 6
            x = x0 + 16
            if lvl is not None:
                for k in range(5):
                    p.append(f'<rect x="{x + k*9:.1f}" y="{y+5}" width="7" height="8" rx="2" '
                             f'fill="{PURPLE if k < lvl else BORDER}"/>')
                x += 54
            p.append(icon(ICONS[key], x, y + 1, 16))
            p.append(text(x + 24, y + 14, name, 13))
    p.append("</svg>")
    return "\n".join(p)


def projects_svg(per_cat):
    W, pad, gap = 840, 20, 12
    cards = [(n, ic, c, lg, per_cat.get(n, [0, 0])) for n, ic, c, lg in CATS if per_cat.get(n, [0, 0])[0]]
    cards += [(n, ic, None, lg, None) for n, ic, lg in SOON]
    cw = (W - 2 * pad - gap * (len(cards) - 1)) / len(cards)
    top, ch = 46, 176
    H = top + ch + pad
    total_p = sum(v[0] for v in per_cat.values())
    total_c = sum(v[1] for v in per_cat.values())
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', frame(W, H),
         text(W / 2, 30, f"{total_p} proje  •  {fmt(total_c)} güncelleme", 12, 600, MUTED, "middle")]
    for i, (name, ic, color, logos, counts) in enumerate(cards):
        x = pad + i * (cw + gap)
        cx = x + cw / 2
        soon = counts is None
        col = color or MUTED
        p.append(f'<rect x="{x:.1f}" y="{top}" width="{cw:.1f}" height="{ch}" rx="10" fill="#161B22" '
                 f'stroke="{col}" stroke-opacity="{0.25 if soon else 0.45}"/>')
        p.append(f'<rect x="{cx-18:.1f}" y="{top+16}" width="36" height="36" rx="10" fill="{col}" fill-opacity="0.15"/>')
        p.append(icon(mdi(ic, col), cx - 11, top + 23, 22))
        p.append(text(cx, top + 78, name, 15, 700, TEXT, "middle"))
        label = "YAKINDA" if soon else f"{counts[0]} PROJE"
        bw = len(label) * 7 + 18
        p.append(f'<rect x="{cx-bw/2:.1f}" y="{top+90}" width="{bw:.1f}" height="20" rx="10" '
                 f'fill="{col}" fill-opacity="{0.15 if soon else 0.2}" stroke="{col}" stroke-opacity="0.6"/>')
        p.append(text(cx, top + 104, label, 10, 700, col, "middle"))
        sub = "planlanıyor" if soon else f"{fmt(counts[1])} güncelleme"
        p.append(text(cx, top + 132, sub, 11, 400, MUTED, "middle"))
        lw = len(logos) * 16 + (len(logos) - 1) * 6
        for k, key in enumerate(logos):
            p.append(icon(ICONS[key], cx - lw / 2 + k * 22, top + 146, 16))
    p.append("</svg>")
    return "\n".join(p)


def app_svg(name, ic, color, lines, logos):
    """Herkese açık bir uygulamanın tanıtım kartı; README'de iki kart yan yana durur."""
    W, H = 412, 150
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', frame(W, H),
         f'<rect x="20" y="20" width="44" height="44" rx="12" fill="{color}" fill-opacity="0.15"/>',
         icon(mdi(ic, color), 29, 29, 26),
         text(78, 39, name, 16, 700),
         text(78, 58, "Ücretsiz Windows uygulaması", 11, 600, color)]
    for i, line in enumerate(lines):
        p.append(text(20, 87 + i * 18, line, 12.5, 400, MUTED))
    for k, key in enumerate(logos):
        p.append(icon(ICONS[key], 20 + k * 24, 118, 16))
    p.append(text(W - 20, 131, "İncele ve indir →", 12, 600, color, "end"))
    p.append("</svg>")
    return "\n".join(p)


def aerokai_svg():
    """Aerokai tanıtım kartı: tam genişlik, sağda markanın renklerinde ses çubukları."""
    W, H, c = 840, 150, AEROKAI_COLOR
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', frame(W, H),
         f'<rect x="20" y="20" width="44" height="44" rx="12" fill="{c}" fill-opacity="0.15"/>',
         icon(IC + "fluent-emoji-flat/peacock.svg", 28, 28, 28),
         text(78, 39, "Aerokai", 16, 700),
         text(78, 58, "Ücretsiz web sitesi ve Discord botu", 11, 600, c),
         text(20, 87, "Sesli sohbet edecek arkadaşları ve toplulukları bul: canlı ses sıralaması,", 12.5, 400, MUTED),
         text(20, 105, "sunucu listesi, etkinlik takvimi ve sunucu sahipleri için yönetim paneli.", 12.5, 400, MUTED),
         icon(ICONS["discord"], 20, 118, 16), icon(ICONS["site"], 44, 118, 16),
         text(70, 131, "Türkçe  ·  English  ·  Deutsch", 11, 400, MUTED),
         '<defs><linearGradient id="ses" gradientUnits="userSpaceOnUse" x1="580" y1="0" x2="820" y2="0">'
         '<stop offset="0" stop-color="#00E075"/><stop offset="0.35" stop-color="#00CCF2"/>'
         '<stop offset="0.7" stop-color="#5740FF"/><stop offset="1" stop-color="#FA1A8F"/></linearGradient></defs>']
    bars = [14, 26, 40, 24, 52, 68, 44, 30, 58, 74, 50, 34, 62, 46, 28, 54, 38, 20, 32, 16]
    for i, h in enumerate(bars):
        p.append(f'<rect x="{582 + i * 12.2:.1f}" y="{60 - h / 2:.1f}" width="6" height="{h}" rx="3" fill="url(#ses)" '
                 'fill-opacity="0.85"/>')
    p.append(text(W - 20, 131, "İncele →", 12, 600, c, "end"))
    p.append("</svg>")
    return "\n".join(p)


def photo(name):
    """assets/lobito içindeki küçük görseli SVG'ye gömülecek biçime çevirir."""
    return "data:image/jpeg;base64," + base64.b64encode((OUT / "lobito" / f"{name}.jpg").read_bytes()).decode()


def lobito_svg():
    """LOBİTO tanıtım kartı: tam genişlik, sağda sitedeki üç oyunun kareleri."""
    W, H, c = 840, 150, LOBITO_COLOR
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', frame(W, H),
         '<defs><linearGradient id="golge" x1="0" y1="0" x2="0" y2="1"><stop offset="0.5" stop-color="#0D1117" stop-opacity="0"/>'
         '<stop offset="1" stop-color="#0D1117" stop-opacity="0.92"/></linearGradient>'
         '<clipPath id="lg"><rect x="20" y="20" width="44" height="44" rx="12"/></clipPath></defs>',
         f'<image x="20" y="20" width="44" height="44" clip-path="url(#lg)" href="{photo("logo")}"/>',
         text(78, 39, "LOBİTO", 16, 700),
         text(78, 58, "Ücretsiz web sitesi", 11, 600, c),
         text(20, 87, "League of Legends ve Valorant'ta takım arkadaşı bul, turnuvaları takip et,", 12.5, 400, MUTED),
         text(20, 105, "Minecraft sunucusunda arkadaşlarınla aynı dünyada buluş.", 12.5, 400, MUTED),
         icon(mdi("web", c), 20, 118, 16),
         text(46, 131, "lobito.com.tr", 11, 400, MUTED)]
    for i, (name, label) in enumerate([("lol", "LoL"), ("valorant", "Valorant"), ("minecraft", "Minecraft")]):
        x = 572 + i * 86
        p.append(f'<clipPath id="k{i}"><rect x="{x}" y="16" width="76" height="95" rx="10"/></clipPath>'
                 f'<g clip-path="url(#k{i})"><image x="{x}" y="16" width="76" height="95" href="{photo(name)}"/>'
                 f'<rect x="{x}" y="16" width="76" height="95" fill="url(#golge)"/></g>'
                 f'<rect x="{x + 0.5}" y="16.5" width="75" height="94" rx="9.5" fill="none" stroke="{BORDER}"/>')
        p.append(text(x + 38, 103, label, 10.5, 700, TEXT, "middle"))
    p.append(text(W - 20, 131, "İncele →", 12, 600, c, "end"))
    p.append("</svg>")
    return "\n".join(p)


MONO = "'JetBrains Mono', 'Fira Code', Consolas, 'Courier New', monospace"
CHIPS = [  # simge, üst etiket, yazı, vurgu rengi
    (IC + "fluent-emoji-flat/graduation-cap.svg", "ALAN", "Mekatronik", "#A78BFA"),
    (IC + "fluent-emoji-flat/2nd-place-medal.svg", "BÖLÜM", "İkincisi", "#CBD5E1"),
    (IC + "fluent-emoji-flat/3rd-place-medal.svg", "OKUL", "Üçüncüsü", "#E0915A"),
]


def intro_svg(total, hours):
    """Neofetch tarzı tanıtım kartı."""
    W, H = 840, 236
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', frame(W, H),
         '<defs><linearGradient id="mono" x1="0" y1="0" x2="1" y2="1">'
         f'<stop offset="0" stop-color="{PURPLE}"/><stop offset="1" stop-color="{PINK}"/></linearGradient></defs>']
    # pencere çubuğu
    for i, c in enumerate(["#FF5F57", "#FEBC2E", "#28C840"]):
        p.append(f'<circle cx="{26 + i*18}" cy="22" r="5.5" fill="{c}"/>')
    p.append(text(W / 2, 26, "tunahan@lab: ~", 11, 600, MUTED, "middle").replace(FONT, MONO))
    p.append(f'<line x1="14" y1="38" x2="{W-14}" y2="38" stroke="{BORDER}" stroke-opacity="0.7"/>')
    # sol: monogram
    mx, my, ms = 40, 58, 124
    av = (OUT / "avatar.svg").read_text(encoding="utf-8")
    av = re.sub(r"<svg[^>]*>", f'<svg x="{mx}" y="{my}" width="{ms}" height="{ms}" viewBox="0 0 512 512">', av, count=1)
    p.append(av)
    # sağ: bilgi satırları
    x = 196
    p.append(f'<text x="{x}" y="70" font-family="{MONO}" font-size="17" font-weight="700">'
             f'<tspan fill="#22C55E">tunahan</tspan><tspan fill="{MUTED}">@</tspan><tspan fill="{BLUE}">lab</tspan></text>')
    p.append(f'<line x1="{x}" y1="80" x2="{x+148}" y2="80" stroke="{BORDER}" stroke-width="2"/>')
    rows = [("Rol", "Yazılım · Oyun Geliştirme · Mekatronik", TEXT),
            ("Odak", "Web · Backend · Otomasyon · PLC", TEXT),
            ("Uptime", f"{fmt(total)} commit · ~{fmt(hours)} saat kod", TEXT)]
    keycols = [PURPLE, PINK, BLUE, "#F59E0B"]
    for i, ((k, v, col), kc) in enumerate(zip(rows, keycols)):
        y = 104 + i * 22
        p.append(f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="13.5">'
                 f'<tspan fill="{kc}" font-weight="700">{k}</tspan>'
                 f'<tspan x="{x+76}" fill="{col}"{" font-style=\"italic\"" if k == "Motto" else ""}>{v}</tspan></text>')
    # renk paleti blokları
    for i, c in enumerate([PURPLE, PINK, BLUE, "#22C55E", "#F59E0B", "#FF5F57"]):
        p.append(f'<rect x="{mx + 2 + i*20.5:.1f}" y="194" width="16" height="10" rx="3" fill="{c}"/>')
    # alt: eğitim rozetleri — sırayla süzülerek belirir, kenarında dönen ışıltı
    p.append('<defs><linearGradient id="shine" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="240" y2="0">'
             f'<stop offset="0" stop-color="{BORDER}"/><stop offset="0.45" stop-color="{PURPLE}"/>'
             f'<stop offset="0.55" stop-color="{PINK}"/><stop offset="1" stop-color="{BORDER}"/>'
             f'<animateTransform attributeName="gradientTransform" type="translate" from="-240 0" to="{W} 0" '
             'dur="3.2s" repeatCount="indefinite"/></linearGradient></defs>')
    widths = [max(len(lb) * 6.6, len(t) * 7.9) + 52 for _, lb, t, _ in CHIPS]
    cx, cy = x, 190
    for i, ((ic, lb, t, ac), w) in enumerate(zip(CHIPS, widths)):
        d = 0.3 + i * 0.22
        p.append(f'<g opacity="0"><animate attributeName="opacity" from="0" to="1" begin="{d:.2f}s" dur="0.5s" fill="freeze"/>'
                 f'<animateTransform attributeName="transform" type="translate" from="0 10" to="0 0" begin="{d:.2f}s" '
                 'dur="0.5s" fill="freeze" calcMode="spline" keySplines="0.2 0.8 0.2 1" keyTimes="0;1"/>')
        p.append(f'<rect x="{cx:.1f}" y="{cy-19}" width="{w:.1f}" height="38" rx="12" fill="#161B22" '
                 'stroke="url(#shine)" stroke-width="1.3"/>')
        p.append(f'<rect x="{cx+7:.1f}" y="{cy-12}" width="24" height="24" rx="7" fill="{ac}" fill-opacity="0.14"/>')
        p.append(icon(ic, cx + 11, cy - 8, 16))
        p.append(text(cx + 40, cy - 3, lb, 8.5, 700, ac).replace('<text ', '<text letter-spacing="1.2" '))
        p.append(text(cx + 40, cy + 11, t, 13, 700, TEXT))
        p.append("</g>")
        cx += w + 8
    p.append("</svg>")
    return "\n".join(p)


def leak_check():
    """Üretilen herkese açık dosyalarda başka projelerin adı geçiyorsa hiçbir şeyi kaydetmeden dur."""
    names = set()
    for full in REPOS:
        owner, name = full.split("/")
        names.add(full.lower()); names.add(name.lower())
        if owner.lower() != USER.lower():
            names.add(owner.lower())
    names -= PUBLIC_NAMES
    files = [ROOT / "README.md", *OUT.glob("*.svg")]
    for f in files:
        txt = f.read_text(encoding="utf-8").lower()
        for n in names:
            if re.search(r"(?<![a-z0-9_-])" + re.escape(n) + r"(?![a-z0-9_-])", txt):
                sys.exit(f"Güvenlik: {f.name} içinde gizli bir proje adı bulundu, yayınlama durduruldu.")


def main():
    today = datetime.now(TZ).date()
    days, project_count, times, per_cat = fetch()
    OUT.mkdir(exist_ok=True)
    (OUT / "stats.svg").write_text(stats_svg(days, project_count, today, times), encoding="utf-8")
    (OUT / "heatmap.svg").write_text(heatmap_svg(days, today), encoding="utf-8")
    (OUT / "skills.svg").write_text(skills_svg(), encoding="utf-8")
    (OUT / "projects.svg").write_text(projects_svg(per_cat), encoding="utf-8")
    for file, *card in APPS:
        (OUT / f"{file}.svg").write_text(app_svg(*card), encoding="utf-8")
    (OUT / "app-aerokai.svg").write_text(aerokai_svg(), encoding="utf-8")
    (OUT / "app-lobito.svg").write_text(lobito_svg(), encoding="utf-8")
    leak_check()
    print(f"{sum(days.values())} commit, {len(days)} aktif gün, {project_count} proje, "
          f"~{coding_hours(times)} saat, en aktif gece saati {peak_hour(times, NIGHT):02d}:00")


if __name__ == "__main__":
    main()
