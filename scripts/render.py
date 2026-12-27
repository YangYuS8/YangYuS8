"""Render static artwork for GitHub Markdown, including a narrow layout."""
from datetime import timedelta
from html import escape
from math import ceil

STARS = "https://github.com/YangYuS8?tab=repositories&type=source&sort=stargazers"


def chart(data, start, stop, en, mobile, dark):
    def tr(zh, eng):
        return eng if en else zh

    if dark:
        ink, label, dim, line, silver, ice = (
            "#edf4ff", "#e0e5ed", "#a0aebe", "#303842", "#c5ceda", "#4baaff")
    else:
        ink, label, dim, line, silver, ice = (
            "#0b1527", "#1a2737", "#52647a", "#d5dee9", "#606b7a", "#187aec")
    w = 336 if mobile else 720
    body = []
    alt = []

    def text(x, y, value, size=13, color=label, anchor="start", bold=False, mono=False):
        font = "Consolas,monospace" if mono else "inherit"
        body.append(f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" '
                    f'fill="{color}" text-anchor="{anchor}" font-weight="{600 if bold else 400}">'
                    f'{escape(str(value))}</text>')

    def rule(y):
        body.append(f'<path d="M0 {y}H{w}" stroke="{line}"/>')

    skills = [(tr("桌面", "Desktop"), "Rust · C#"), (tr("交互", "Web"), "TypeScript · WebGL"),
              (tr("后端", "Backend"), "Go · Python"), (tr("运维", "Ops"), "Linux · Docker")]
    for idx, (title, stack) in enumerate(skills):
        x = [0, 155][idx % 2] if mobile else [0, 161, 390, 566][idx]
        y = 14 + (idx // 2) * 21 if mobile else 16
        size = 12 if mobile else 14
        gap = ([53, 32, 53, 32] if mobile else [61, 38, 61, 35])[idx] if en else 2 * size + 7
        text(x, y, title, size, dim)
        text(x + gap, y, stack, size)
        alt.append(f"{title} {stack}")
    rule(51 if mobile else 36)

    metrics = [(data["pulls"], tr("已合并 PR", "PRs merged")),
               (data["repositories"], tr("涉及仓库", "Repositories")),
               (data["stars"], tr("累计获星", "Stars received"))]
    for idx, (n, title) in enumerate(metrics):
        x = w * idx // 2
        anchor = ["start", "middle", "end"][idx]
        if mobile:
            text(x, 86, n, 25 if n < 100000 else 19, ink, anchor, True)
            text(x, 105, title, 12, dim, anchor)
        else:
            body.append(f'<text x="{x}" y="85" text-anchor="{anchor}" fill="{ink}" '
                        f'font-size="34" font-weight="600">{n}'
                        f'<tspan dx="9" font-size="14" font-weight="400" fill="{dim}">'
                        f'{title}</tspan></text>')
        alt.append(f"{title} {n}")
    alt.append(tr(f"含归档的 {data['sources']} 个自有公开非 Fork 仓库累计获星",
                  f"Lifetime stars across {data['sources']} owned public non-forks including archives"))

    rows = [(name or tr("其他", "Other"), marks) for name, marks in data["rows"]]
    own = sum(marks.count("o") for _, marks in rows)
    other = data["pulls"] - own
    key = tr("按仓库主语言", "By repository language")
    y = 134 if mobile else 121
    text(0, y, key, 12 if mobile else 13, bold=True)
    alt.append(key)
    for x, color, legend in [(w - 149, silver, tr(f"名下 {own}", f"Own {own}")),
                             (w - 70, ice, tr(f"其他 {other}", f"Other {other}"))]:
        body.append(f'<path d="M{x} {y-9}h9l-2 9h-9z" fill="{color}"/>')
        text(x + 13, y, legend, 11.5 if mobile else 12.5, dim)
        alt.append(legend)

    longest = max((len(marks) for _, marks in rows), default=1)
    limit = 65 if mobile else 115
    columns = ceil(longest / ceil(longest / limit))
    h, pitch = (11, 18) if mobile else (13, 23)
    names = max((len(lang) for lang, _ in rows), default=0)
    left = max(79, min(names, 14) * 7 + 9) if mobile else max(92, min(names, 22) * 8 + 10)
    step = (w - left - (35 if mobile else 43)) / columns
    y += 9 if mobile else 15
    for lang, marks in rows:
        cap = 14 if mobile else 22
        name = lang if len(lang) <= cap else lang[:cap-1] + "…"
        text(0, y+h-1, name, 11.4 if mobile else 13, mono=True)
        text(w, y+h-1, len(marks), 11.4 if mobile else 13, anchor="end", bold=True, mono=True)
        alt.append(f"{lang} {len(marks)}")
        for k, mark in enumerate(marks):
            if k and k % columns == 0:
                y += pitch
            x = left + (k % columns) * step + 2
            width = min(step * .63, 5 if mobile else 9)
            body.append(f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="{h}" '
                        f'rx=".35" transform="translate({y*.23:.2f}) skewX(-12.95)" '
                        f'fill="{silver if mark == "o" else ice}"/>')
        y += pitch

    dates = f"{start:%Y.%m.%d} – {stop - timedelta(days=1):%m.%d}  UTC+8"
    caption = tr("每一笔对应一条我发起并已合并的公开 PR。", "One mark per merged public PR I opened.")
    if stop == start:
        dates = f"{start:%Y.%m.%d}  UTC+8"
        caption = tr("今年尚无完整统计日。", "No complete day yet this year.")
    elif not rows:
        caption = tr("这段时间暂无我发起并已合并的公开 PR。", "No merged public PRs I opened in this period.")
    alt += [dates, caption]
    y += 16
    text(0, y, dates, 11.5 if mobile else 12.5, dim)
    if mobile:
        y += 18
    text(0 if mobile else 195, y, caption, 11.5 if mobile else 12.5, dim)
    rule(y+19)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {y+20}" '
           'font-family="Segoe UI, Arial, Microsoft YaHei, sans-serif">', *body, "</svg>"]
    return "\n".join(svg) + "\n", escape(" · ".join(alt))


def render(data, start, stop, url):
    out = {}
    for lang in ("en", "zh"):
        en = lang == "en"
        for mobile in (False, True):
            for dark in (False, True):
                variant = ("-small" if mobile else "") + ("-dark" if dark else "")
                svg, alt = chart(data, start, stop, en, mobile, dark)
                out[f"assets/{lang}{variant}.svg"] = svg
        site, blog, mail, pulls, stars, other = (
            ("Website", "Blog", "Email", "GitHub PRs", "Stars", "[中文](README.zh-CN.md)") if en else
            ("个人站", "技术博客", "邮箱", "GitHub PR", "获星", "[English](README.md)"))
        scope = ("All owned public non-forks including archived repositories" if en
                 else "名下全部公开非 Fork 仓库，含归档")
        out["README.md" if en else "README.zh-CN.md"] = f"""<p><picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/profile-32db-dark.webp">
  <img width="100%" alt="YangYuS8" src="assets/profile-32db-light.webp">
</picture></p>

<p><picture>
  <source media="(max-width: 650px) and (prefers-color-scheme: dark)" srcset="assets/{lang}-small-dark.svg">
  <source media="(max-width: 650px)" srcset="assets/{lang}-small.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/{lang}-dark.svg">
  <img width="100%" alt="{alt}" src="assets/{lang}.svg">
</picture></p>

<sub>[{site}](https://yangyus8.top/) · [{blog}](https://blog.yangyus8.top/) · [{mail}](mailto:YangYuS8@163.com) · [{pulls}]({url}) · [{stars}]({STARS} "{scope}") · {other}</sub>
"""
    # Preserve existing links to the English edition without a second template.
    out["README.en.md"] = out["README.md"]
    return out
