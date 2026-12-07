"""Рисует SVG-карточки для профильного README без внешних сервисов.

Публичный github-readme-stats.vercel.app часто отвечает 503, поэтому карточки
генерируются здесь: GitHub Action раз в сутки запускает скрипт, берёт данные
через GraphQL API (токен GITHUB_TOKEN) и кладёт SVG в ветку output.

Ещё скачивает копии статичных картинок из mirror.json (см. mirror()).

Запуск локально:  GITHUB_TOKEN=$(gh auth token) python scripts/cards.py out/cards
Только стандартная библиотека — на раннере ничего ставить не нужно.
"""

import json
import os
import sys
import urllib.request
from html import escape
from pathlib import Path

USER = "yndarra"

# Репозитории для блока Featured projects (порядок = порядок в README)
PINNED = [
    "claude-shell",
    "media-study",
    "anime-sort",
    "vpn-taskbar",
    "obsidian-rainbow-brackets",
    "anki-duplicate-by-position",
]

# Репо, которые не учитываются в языках (профильный README, форки)
SKIP_LANGS = {USER}

# Цвета темы tokyonight — как были у github-readme-stats
BG = "#1a1b27"
TITLE = "#70a5fd"
TEXT = "#38bdae"
ICON = "#bf91f3"
FONT = "'Segoe UI', Ubuntu, Sans-Serif"

# Иконки Octicons (16x16): книга-репо, звезда, форк, коммит, PR, issue, вклад
OCT = {
    "repo": "M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8zM5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z",
    "star": "M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-.79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 018 .25z",
    "fork": "M5 3.25a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm0 2.122a2.25 2.25 0 10-1.5 0v.878A2.25 2.25 0 005.75 8.5h1.5v2.128a2.251 2.251 0 101.5 0V8.5h1.5a2.25 2.25 0 002.25-2.25v-.878a2.25 2.25 0 10-1.5 0v.878a.75.75 0 01-.75.75h-4.5A.75.75 0 015 6.25v-.878zm3.75 7.378a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm3-8.75a.75.75 0 100-1.5.75.75 0 000 1.5z",
    "commit": "M10.5 7.75a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zm1.43.75a4.002 4.002 0 01-7.86 0H.75a.75.75 0 110-1.5h3.32a4.001 4.001 0 017.86 0h3.32a.75.75 0 110 1.5h-3.32z",
    "pr": "M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z",
    "pulse": "M6 2c.306 0 .582.187.696.471L10 10.731l1.304-3.26A.751.751 0 0112 7h3.25a.75.75 0 010 1.5h-2.742l-1.812 4.528a.751.751 0 01-1.392 0L6 4.77 4.696 8.03A.75.75 0 014 8.5H.75a.75.75 0 010-1.5h2.742l1.812-4.529A.751.751 0 016 2z",
}

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      contributionCalendar { totalContributions }
    }
    pullRequests { totalCount }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC) {
      totalCount
      nodes {
        name
        description
        isFork
        stargazerCount
        forkCount
        primaryLanguage { name color }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""


def graphql(token):
    """Один запрос к GraphQL API — все данные для всех карточек."""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USER}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": USER},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if "errors" in data:
        raise SystemExit(f"GraphQL error: {data['errors']}")
    return data["data"]["user"]


def icon(name, x, y, color=ICON):
    """Иконка Octicons 16x16 в точке (x, y) — y это верх иконки."""
    return (f'<svg x="{x}" y="{y}" viewBox="0 0 16 16" width="16" height="16">'
            f'<path fill="{color}" fill-rule="evenodd" d="{OCT[name]}"/></svg>')


def wrap(text, width=52, lines=3):
    """Перенос описания по словам; лишнее обрезается многоточием."""
    out, cur = [], ""
    for word in (text or "").split():
        if cur and len(cur) + 1 + len(word) > width:
            out.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][: width - 1].rstrip(" ,.:;") + "…"
    return out


def frame(w, h, body):
    """Общая обёртка карточки: фон и стили."""
    return f"""<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">
<style>
  .header {{ font: 600 18px {FONT}; fill: {TITLE}; }}
  .desc {{ font: 400 13px {FONT}; fill: {TEXT}; }}
  .stat {{ font: 600 14px {FONT}; fill: {TEXT}; }}
  .lang {{ font: 400 12px {FONT}; fill: {TEXT}; }}
</style>
<rect x="0.5" y="0.5" rx="4.5" width="{w - 1}" height="{h - 1}" fill="{BG}"/>
{body}
</svg>
"""


def pin_card(repo):
    """Карточка репозитория 400x150 — у всех одинаковая высота (3 строки описания)."""
    parts = [icon("repo", 25, 22), f'<text x="50" y="35" class="header">{escape(repo["name"])}</text>']
    for i, line in enumerate(wrap(repo["description"])):
        parts.append(f'<text x="25" y="{65 + i * 16}" class="desc">{escape(line)}</text>')
    # Нижняя строка: язык, звёзды, форки (нули не показываем)
    x = 25
    lang = repo["primaryLanguage"]
    if lang:
        parts.append(f'<circle cx="{x + 6}" cy="124" r="6" fill="{lang["color"] or "#888"}"/>')
        parts.append(f'<text x="{x + 18}" y="128" class="lang">{escape(lang["name"])}</text>')
        x += 30 + len(lang["name"]) * 7
    for key, ico in (("stargazerCount", "star"), ("forkCount", "fork")):
        if repo[key]:
            parts.append(icon(ico, x, 116, TEXT))
            parts.append(f'<text x="{x + 21}" y="128" class="lang">{repo[key]}</text>')
            x += 50
    return frame(400, 150, "\n".join(parts))


def stats_card(user, repos):
    """Сводка: вклад за год, коммиты, PR, звёзды, публичные репо."""
    cc = user["contributionsCollection"]
    rows = [
        ("pulse", "Contributions (last year)", cc["contributionCalendar"]["totalContributions"]),
        ("commit", "Commits (last year)", cc["totalCommitContributions"] + cc["restrictedContributionsCount"]),
        ("pr", "Pull requests", user["pullRequests"]["totalCount"]),
        ("star", "Stars earned", sum(r["stargazerCount"] for r in repos)),
        ("repo", "Public repos", user["repositories"]["totalCount"]),
    ]
    parts = [f'<text x="25" y="35" class="header">{USER}\'s GitHub stats</text>']
    for i, (ico, label, value) in enumerate(rows):
        y = 70 + i * 25
        parts.append(icon(ico, 25, y - 13))
        parts.append(f'<text x="50" y="{y}" class="stat">{label}:</text>')
        parts.append(f'<text x="300" y="{y}" class="stat" text-anchor="end">{value}</text>')
    return frame(330, 195, "\n".join(parts))


def langs_card(repos, top=8):
    """Топ языков по объёму кода во всех своих публичных репо (без форков)."""
    sizes, colors = {}, {}
    for r in repos:
        if r["isFork"] or r["name"] in SKIP_LANGS:
            continue
        for e in r["languages"]["edges"]:
            n = e["node"]["name"]
            sizes[n] = sizes.get(n, 0) + e["size"]
            colors[n] = e["node"]["color"] or "#888"
    total = sum(sizes.values()) or 1
    langs = sorted(sizes.items(), key=lambda kv: -kv[1])[:top]

    w = 300
    parts = ['<text x="25" y="35" class="header">Most used languages</text>',
             '<mask id="bar"><rect x="25" y="55" width="250" height="8" rx="4" fill="#fff"/></mask>']
    # Полоса долей
    x = 25.0
    bar = []
    for name, size in langs:
        part = 250 * size / total
        bar.append(f'<rect x="{x:.2f}" y="55" width="{part:.2f}" height="8" fill="{colors[name]}"/>')
        x += part
    parts.append(f'<g mask="url(#bar)">{"".join(bar)}</g>')
    # Подписи в две колонки
    for i, (name, size) in enumerate(langs):
        cx, cy = 25 + (i % 2) * 135, 88 + (i // 2) * 24
        parts.append(f'<circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{colors[name]}"/>')
        parts.append(f'<text x="{cx + 16}" y="{cy}" class="lang">{escape(name)} {100 * size / total:.1f}%</text>')
    h = 88 + ((len(langs) + 1) // 2) * 24 - 6
    return frame(w, max(h, 195), "\n".join(parts))


def mirror(out, public_repos):
    """Скачивает статичные картинки README (бейджи, шапка, иконки) из mirror.json.

    Прокси GitHub (camo) часто не дожидается shields.io/vercel и отдаёт 504,
    поэтому README берёт копии из ветки output. Если хоть одна не скачалась —
    падаем: тогда шаг публикации не выполнится и в output останутся вчерашние.
    """
    urls = json.loads((Path(__file__).parent / "mirror.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    for name, url in urls.items():
        url = url.replace("{public_repos}", str(public_repos))
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER})
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = r.read()
                if b"<svg" not in data[:2000]:
                    raise ValueError("not an SVG")
                (out / f"{name}.svg").write_bytes(data)
                break
            except Exception as e:
                print(f"{name}: attempt {attempt + 1} failed: {e}")
        else:
            raise SystemExit(f"could not mirror {name}")


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "cards")
    out.mkdir(parents=True, exist_ok=True)
    user = graphql(os.environ["GITHUB_TOKEN"])
    # Копии картинок кладём рядом: dist/cards → dist/mirror
    mirror(out.parent / "mirror", user["repositories"]["totalCount"])
    repos = user["repositories"]["nodes"]
    by_name = {r["name"]: r for r in repos}

    for name in PINNED:
        if name in by_name:
            (out / f"pin-{name}.svg").write_text(pin_card(by_name[name]), encoding="utf-8")
        else:
            print(f"warning: repo {name} not found or not public")
    (out / "stats.svg").write_text(stats_card(user, repos), encoding="utf-8")
    (out / "langs.svg").write_text(langs_card(repos), encoding="utf-8")
    print(f"cards written to {out}")


if __name__ == "__main__":
    main()
