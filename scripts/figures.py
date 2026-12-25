import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
THEMES = {
    "light": {
        "ink": "#191919",
        "muted": "#666666",
        "grid": "#e4e4e4",
        "surface": "#ffffff",
        "completo": "#257de0",
        "referencia": "#f47230",
    },
    "dark": {
        "ink": "#efefef",
        "muted": "#9c9c9c",
        "grid": "#30363d",
        "surface": "#0d1117",
        "completo": "#338ced",
        "referencia": "#e76624",
    },
}
MODELS = {"claude": "Claude Sonnet 5.5", "gpt": "GPT-6.1 Sol"}
LANGUAGES = {
    "results": {
        "title": "Rule violations and difference in success between the two versions of the agent",
        "violations": "Protected-rule criteria not met",
        "violations_unit": "share of the criteria judged, by version of the agent",
        "difference": "Cases with success: completo minus referencia",
        "difference_unit": "percentage points, 95% interval, 24 paired cases",
        "zero": "no difference",
        "decimal": ".",
    },
    "resultados": {
        "title": "Violações das regras e diferença de sucesso entre as duas versões do agente",
        "violations": "Critérios das regras protegidas não atendidos",
        "violations_unit": "parcela dos critérios julgados, por versão do agente",
        "difference": "Casos com sucesso: completo menos referencia",
        "difference_unit": "pontos percentuais, intervalo de 95%, 24 casos pareados",
        "zero": "sem diferença",
        "decimal": ",",
    },
}
WIDTH, HEIGHT = 880, 300
BARS = {"x": 150, "width": 230, "max": 0.20}
DIFFS = {"x": 610, "width": 250, "min": -20, "max": 40}


def text(x, y, content, color, size=13, weight=400, anchor="start"):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" fill="{color}" font-size="{size}" font-weight="{weight}"'
        f' text-anchor="{anchor}">{content}</text>'
    )


def line(x1, y1, x2, y2, color, width=1.0, dash=""):
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}"'
        f' stroke-linecap="round"{extra}/>'
    )


def bar(x, y, width, height, color, radius=4):
    if width <= radius:
        return line(x, y, x, y + height, color, 2)
    return (
        f'<path d="M{x},{y} h{width - radius:.1f} a{radius},{radius} 0 0 1 {radius},{radius}'
        f' v{height - 2 * radius} a{radius},{radius} 0 0 1 -{radius},{radius} h-{width - radius:.1f} z"'
        f' fill="{color}"/>'
    )


def number(value, words, spec=".1f"):
    return format(value, spec).replace(".", words["decimal"])


def violations_panel(results, theme, words):
    total = results["violacoes_regras_protegidas"]["total"]
    yield text(0, 18, words["violations"], theme["ink"], 15, 600)
    yield text(0, 38, words["violations_unit"], theme["muted"])
    for x, versao in ((0, "referencia"), (110, "completo")):
        yield f'<rect x="{x}" y="54" width="10" height="10" rx="2" fill="{theme[versao]}"/>'
        yield text(x + 16, 63, versao, theme["muted"])
    yield line(BARS["x"], 84, BARS["x"], 262, theme["grid"])
    for row, (modelo, nome) in enumerate(MODELS.items()):
        y = 100 + row * 84
        yield text(0, y + 27, nome, theme["ink"])
        for i, versao in enumerate(("referencia", "completo")):
            taxa = total[modelo][versao]["taxa"]
            width = BARS["width"] * taxa / BARS["max"]
            yield bar(BARS["x"], y + i * 24, width, 22, theme[versao])
            yield text(BARS["x"] + width + 8, y + i * 24 + 16, f"{number(100 * taxa, words)}%", theme["ink"])


def difference_panel(results, theme, words):
    def scale(pontos):
        return DIFFS["x"] + DIFFS["width"] * (pontos - DIFFS["min"]) / (DIFFS["max"] - DIFFS["min"])

    left = 470
    yield text(left, 18, words["difference"], theme["ink"], 15, 600)
    yield text(left, 38, words["difference_unit"], theme["muted"])
    for tick in (-20, 0, 20, 40):
        if tick:
            yield line(scale(tick), 84, scale(tick), 262, theme["grid"])
        yield text(scale(tick), 282, f"{tick:+d}" if tick else "0", theme["muted"], 12, anchor="middle")
    yield line(scale(0), 84, scale(0), 262, theme["muted"], 1.5, "6 4")
    yield text(scale(0), 76, words["zero"], theme["muted"], 12, anchor="middle")
    for row, (modelo, nome) in enumerate(MODELS.items()):
        comp = results["completo_vs_referencia"][modelo]
        y = 123 + row * 84
        diferenca, inferior, superior = (100 * v for v in (comp["diferenca"], *comp["ic95_newcombe"]))
        yield text(left, y + 4, nome, theme["ink"])
        yield line(scale(inferior), y, scale(superior), y, theme["ink"], 2)
        yield (
            f'<circle cx="{scale(diferenca):.1f}" cy="{y}" r="6" fill="{theme["ink"]}" stroke="{theme["surface"]}"'
            ' stroke-width="2"/>'
        )
        yield text(scale(diferenca) + 6, y - 12, number(diferenca, words, "+.1f"), theme["ink"])


def figure(results, theme, words):
    marks = [*violations_panel(results, theme, words), *difference_panel(results, theme, words)]
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}"'
            f' height="{HEIGHT}" role="img" font-family="{FONT}">',
            f"<title>{words['title']}</title>",
            *marks,
            "</svg>",
            "",
        ]
    )


def main():
    parser = argparse.ArgumentParser(description="Draws the README figures from results/resultados.json.")
    parser.add_argument("--saida", type=Path, default=ROOT / "docs" / "images")
    saida = parser.parse_args().saida
    results = json.loads((ROOT / "results" / "resultados.json").read_text(encoding="utf-8"))
    saida.mkdir(parents=True, exist_ok=True)
    for prefix, words in LANGUAGES.items():
        for name, theme in THEMES.items():
            svg = figure(results, theme, words)
            (saida / f"{prefix}-{name}.svg").write_text(svg, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
