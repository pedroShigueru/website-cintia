"""Gera assets/mapa.svg: mapa da regiao da clinica nas cores do site.

Os dados vem do OpenStreetMap (licenca ODbL): ruas, parques, o tracado do
metro e as estacoes, buscados na Overpass API e desenhados em SVG. O credito
"© colaboradores do OpenStreetMap" e obrigatorio e vai no proprio SVG e na
legenda da pagina de contato.

Uso:
    py tools/make_mapa.py                      # busca na Overpass e grava o SVG
    py tools/make_mapa.py --salvar-osm dados.json  # idem, e guarda os dados
    py tools/make_mapa.py --osm-json dados.json    # redesenha sem consultar de novo
"""
from __future__ import annotations

import argparse
import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "assets" / "mapa.svg"
# Servidores publicos da Overpass API, tentados em ordem: o principal as
# vezes devolve 504 em horario de pico.
OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Praca Oswaldo Cruz, 47 — as mesmas coordenadas de src/data/site.json.
CLINICA = (-23.571948, -46.644056)

# Quadro 16:7, o formato em que a pagina exibe o mapa.
LARGURA, ALTURA = 1600, 700
LARGURA_M = 2200                      # metros cobertos na horizontal
CENTRO = (-23.5720, -46.6444)         # enquadra Brigadeiro, Vergueiro e Paraiso

CORES = {
    "terreno": "#F1EFE9",
    "parque": "#E2E6D8",
    "contorno": "#D6D1C5",
    "rua": "#FFFFFF",
    "metro": "#0F2D52",
    "texto": "#4A5568",
    "navy": "#0F2D52",
    "dourado": "#B08D57",
    "halo": "#F1EFE9",
}

# Tamanhos em unidades do SVG. A pagina exibe o mapa com ~1000px de largura
# (64% do original): um rotulo de 20 unidades aparece com ~13px.

# Largura do traco em pixels do SVG, por tipo de via.
VIAS = {
    "trunk": 16, "primary": 14, "secondary": 11, "tertiary": 8,
    "residential": 5, "unclassified": 5, "living_street": 4, "pedestrian": 4,
}

# Rotulo -> (nome da via no OpenStreetMap, posicao desejada ao longo dela,
# de 0 a 1). A Bernardino de Campos nasce na praca da clinica: no meio, o
# rotulo ficaria debaixo do marcador. A posicao e ajustada para o texto
# caber inteiro no trecho visivel.
ROTULOS_VIAS = {
    "AV. PAULISTA": ("Avenida Paulista", 0.5),
    "R. VERGUEIRO": ("Rua Vergueiro", 0.62),
    "BERNARDINO DE CAMPOS": ("Avenida Bernardino de Campos", 0.62),
}
LARGURA_LETRA = 14.5  # media por caractere do rotulo de via, com o espacamento

FONTE = "'Helvetica Neue', Helvetica, Arial, sans-serif"


def buscar_osm() -> dict:
    lat0, lon0 = CENTRO
    meia_larg = LARGURA_M / 2 * 1.2
    meia_alt = LARGURA_M * ALTURA / LARGURA / 2 * 1.2
    dlat = meia_alt / 110540
    dlon = meia_larg / (111320 * math.cos(math.radians(lat0)))
    bbox = f"{lat0 - dlat},{lon0 - dlon},{lat0 + dlat},{lon0 + dlon}"
    tipos = "|".join(VIAS)
    consulta = f"""[out:json][timeout:60];
(
  way["highway"~"^({tipos})(_link)?$"]({bbox});
  way["leisure"="park"]({bbox});
  way["railway"="subway"]({bbox});
  node["station"="subway"]({bbox});
  node["railway"="station"]["subway"="yes"]({bbox});
  node["public_transport"="station"]["subway"="yes"]({bbox});
);
out geom;"""
    erros = []
    for servidor in OVERPASS:
        pedido = urllib.request.Request(
            servidor,
            data=urllib.parse.urlencode({"data": consulta}).encode(),
            headers={"User-Agent": "fukuoka-dental-clinic-site/1.0 (tools/make_mapa.py)"},
        )
        try:
            with urllib.request.urlopen(pedido, timeout=90) as resposta:
                return json.load(resposta)
        except OSError as erro:  # HTTPError e timeout herdam de OSError
            erros.append(f"{servidor}: {erro}")
    raise SystemExit("Overpass indisponivel:\n  " + "\n  ".join(erros))


def projetar(lat: float, lon: float) -> tuple[float, float]:
    """Equiretangular local: a regiao tem 2 km, a distorcao e desprezivel."""
    lat0, lon0 = CENTRO
    escala = LARGURA / LARGURA_M
    x = (lon - lon0) * 111320 * math.cos(math.radians(lat0)) * escala + LARGURA / 2
    y = -(lat - lat0) * 110540 * escala + ALTURA / 2
    return x, y


def _pontos(geometria: list[dict]) -> list[tuple[float, float]]:
    return [projetar(p["lat"], p["lon"]) for p in geometria]


def _d(pontos: list[tuple[float, float]], fechar: bool = False) -> str:
    corpo = "L".join(f"{x:.1f},{y:.1f}" for x, y in pontos)
    return f"M{corpo}{'Z' if fechar else ''}"


def _dentro(p: tuple[float, float], folga: float) -> bool:
    return -folga <= p[0] <= LARGURA + folga and -folga <= p[1] <= ALTURA + folga


def _encadear(trechos: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """Junta trechos de uma mesma via que se tocam nas pontas.

    O OSM quebra uma avenida em dezenas de ways; o rotulo precisa de um
    caminho continuo e longo para correr ao longo dela.
    """
    cadeias = [list(t) for t in trechos]
    juntou = True
    while juntou:
        juntou = False
        for i in range(len(cadeias)):
            for j in range(len(cadeias)):
                if i == j or not cadeias[i] or not cadeias[j]:
                    continue
                a, b = cadeias[i], cadeias[j]
                if a[-1] == b[0]:
                    cadeias[i] = a + b[1:]
                elif a[-1] == b[-1]:
                    cadeias[i] = a + b[-2::-1]
                else:
                    continue
                cadeias[j] = []
                juntou = True
        cadeias = [c for c in cadeias if c]
    return cadeias


def _comprimento(pontos: list[tuple[float, float]]) -> float:
    return sum(math.dist(a, b) for a, b in zip(pontos, pontos[1:]))


def _caminho_do_rotulo(trechos: list[list[tuple[float, float]]]) -> list[tuple[float, float]] | None:
    """O maior trecho continuo da via dentro do quadro, da esquerda para a direita."""
    melhor: list[tuple[float, float]] = []
    for cadeia in _encadear(trechos):
        atual: list[tuple[float, float]] = []
        for p in cadeia + [(-1e9, -1e9)]:  # sentinela fecha o ultimo trecho
            if _dentro(p, -40):
                atual.append(p)
                continue
            if _comprimento(atual) > _comprimento(melhor):
                melhor = atual
            atual = []
    if len(melhor) < 2:
        return None
    # Texto de cabeca para baixo e ilegivel: o caminho corre sempre para a direita.
    if melhor[0][0] > melhor[-1][0]:
        melhor.reverse()
    return melhor


def desenhar(dados: dict) -> str:
    vias: dict[str, list[str]] = {tipo: [] for tipo in VIAS}
    por_nome: dict[str, list[list[tuple[float, float]]]] = {}
    parques: list[str] = []
    metro: list[str] = []
    # Uma estacao costuma ter varios nos (plataforma, entrada): fica o primeiro.
    estacoes: dict[str, tuple[float, float]] = {}

    for el in dados["elements"]:
        tags = el.get("tags", {})
        if el["type"] == "node":
            if tags.get("name"):
                estacoes.setdefault(tags["name"], projetar(el["lat"], el["lon"]))
            continue
        pontos = _pontos(el.get("geometry", []))
        if len(pontos) < 2 or not any(_dentro(p, 200) for p in pontos):
            continue
        if tags.get("leisure") == "park":
            parques.append(_d(pontos, fechar=True))
        elif tags.get("railway") == "subway":
            metro.append(_d(pontos))
        else:
            tipo = tags["highway"].removesuffix("_link")
            vias[tipo].append(_d(pontos))
            if tags.get("name"):
                por_nome.setdefault(tags["name"], []).append(pontos)

    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {LARGURA} {ALTURA}" '
        f'width="{LARGURA}" height="{ALTURA}" role="img" '
        'aria-label="Mapa da região da Fukuoka Dental Clinic, na Praça Oswaldo Cruz, '
        'início da Avenida Paulista">',
        f'<rect width="{LARGURA}" height="{ALTURA}" fill="{CORES["terreno"]}"/>',
    ]
    if parques:
        partes.append(f'<path fill="{CORES["parque"]}" d="{"".join(parques)}"/>')

    # Vias finas primeiro: as largas passam por cima nos cruzamentos.
    ordem = sorted(VIAS, key=VIAS.get)
    defs = []
    for tipo in ordem:
        if vias[tipo]:
            defs.append(f'<path id="via-{tipo}" d="{"".join(vias[tipo])}"/>')
    partes.append(f"<defs>{''.join(defs)}</defs>")
    comum = 'fill="none" stroke-linecap="round" stroke-linejoin="round"'
    for tipo in ordem:
        if vias[tipo]:
            partes.append(
                f'<use href="#via-{tipo}" {comum} stroke="{CORES["contorno"]}" '
                f'stroke-width="{VIAS[tipo] + 2.5}"/>'
            )
    for tipo in ordem:
        if vias[tipo]:
            partes.append(
                f'<use href="#via-{tipo}" {comum} stroke="{CORES["rua"]}" '
                f'stroke-width="{VIAS[tipo]}"/>'
            )

    if metro:
        partes.append(
            f'<path d="{"".join(metro)}" {comum} stroke="{CORES["metro"]}" '
            'stroke-width="2.5" stroke-dasharray="10 8" opacity=".35"/>'
        )

    halo = (
        f'paint-order="stroke" stroke="{CORES["halo"]}" stroke-width="7" '
        'stroke-linejoin="round"'
    )

    for i, (rotulo, (nome, posicao)) in enumerate(ROTULOS_VIAS.items()):
        caminho = _caminho_do_rotulo(por_nome.get(nome, []))
        comprimento = _comprimento(caminho) if caminho else 0
        texto = len(rotulo) * LARGURA_LETRA
        if comprimento < texto + 20:
            continue
        meio = min(max(posicao * comprimento, texto / 2 + 10), comprimento - texto / 2 - 10)
        partes.append(f'<path id="rotulo-{i}" d="{_d(caminho)}" fill="none"/>')
        partes.append(
            f'<text font-family="{FONTE}" font-size="20" font-weight="500" '
            f'letter-spacing="2.4" fill="{CORES["texto"]}" {halo} dy="7">'
            f'<textPath href="#rotulo-{i}" startOffset="{meio:.0f}" text-anchor="middle">'
            f"{rotulo}</textPath></text>"
        )

    for nome, (x, y) in estacoes.items():
        if not _dentro((x, y), -30):
            continue
        partes.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="{CORES["navy"]}" '
            f'stroke="{CORES["rua"]}" stroke-width="3"/>'
        )
        rotulo = f"METRÔ {nome.split(' - ')[0].upper()}"
        # A pagina recorta as laterais do mapa (ao lado dos dados de contato,
        # e no celular). Nome sempre voltado para o centro: nunca sai do quadro.
        if x > LARGURA / 2:
            ancora, tx = ' text-anchor="end"', x - 20
        else:
            ancora, tx = "", x + 20
        partes.append(
            f'<text x="{tx:.1f}" y="{y + 7:.1f}"{ancora} font-family="{FONTE}" '
            f'font-size="19" font-weight="600" letter-spacing="2" '
            f'fill="{CORES["navy"]}" {halo}>{rotulo}</text>'
        )

    cx, cy = projetar(*CLINICA)
    partes += [
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="40" fill="{CORES["dourado"]}" opacity=".18"/>',
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="40" fill="none" '
        f'stroke="{CORES["dourado"]}" stroke-width="1.5"/>',
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="14" fill="{CORES["navy"]}" '
        f'stroke="{CORES["rua"]}" stroke-width="3.5"/>',
        f'<text x="{cx:.1f}" y="{cy - 82:.1f}" text-anchor="middle" font-family="{FONTE}" font-size="26" '
        f'font-weight="600" letter-spacing="3" fill="{CORES["navy"]}" {halo}>'
        "FUKUOKA DENTAL CLINIC</text>",
        f'<text x="{cx:.1f}" y="{cy - 54:.1f}" text-anchor="middle" font-family="{FONTE}" font-size="19" '
        f'fill="{CORES["texto"]}" {halo}>Praça Oswaldo Cruz, 47 · conj. 43</text>',
        f'<text x="{LARGURA - 16}" y="{ALTURA - 14}" text-anchor="end" font-family="{FONTE}" '
        f'font-size="15" fill="{CORES["texto"]}" {halo}>'
        "© colaboradores do OpenStreetMap</text>",
        "</svg>",
    ]
    return "\n".join(partes) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--osm-json", type=Path, help="usa dados ja baixados da Overpass")
    parser.add_argument(
        "--salvar-osm", type=Path,
        help="grava os dados baixados, para ajustar o desenho sem consultar de novo",
    )
    args = parser.parse_args(argv)

    if args.osm_json:
        dados = json.loads(args.osm_json.read_text(encoding="utf-8"))
    else:
        dados = buscar_osm()
        if args.salvar_osm:
            args.salvar_osm.write_text(json.dumps(dados), encoding="utf-8")
    DESTINO.write_text(desenhar(dados), encoding="utf-8", newline="\n")
    print(f"{DESTINO.relative_to(RAIZ)}: {DESTINO.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
