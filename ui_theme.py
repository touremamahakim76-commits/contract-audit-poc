"""
ui_theme.py — Habillage visuel de l'assistant public.

- Feuille de style globale (cartes, boutons, titres, barre latérale), lisible
  en thème clair comme sombre : les surfaces utilisent des couleurs
  semi-transparentes et le texte hérite de la couleur du thème.
- Déclare la page en français : sans cela, Streamlit annonce une page en
  anglais et le traducteur du navigateur « traduit » le français (ex. « bail »
  devient « caution »).

Contraintes de la politique de sécurité (Caddyfile) : pas de police externe,
d'où une pile de polices système.
"""

import base64
import html
import json
import os
import re

import streamlit as st
import streamlit.components.v1 as components

# Palette inspirée des sites éditoriaux sobres : blanc cassé, noir doux,
# vert profond comme seule couleur d'accent, illustrations en verre gris.
GREEN = "#0B3D2E"
GREEN_SOFT = "#E7EFEA"
INK = "#141413"
PAPER = "#FAFAF9"
LINE = "rgba(20, 20, 19, 0.10)"
# Anciens noms conservés pour compatibilité.
ACCENT = GREEN
NAVY = INK
BLUE = GREEN

# Icônes au trait (style Lucide, licence ISC), intégrées pour respecter la CSP.
ICONS = {
    "scale": '<path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/>'
             '<path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/>'
             '<path d="M7 21h10"/><path d="M12 3v18"/>'
             '<path d="M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
            '<path d="M14 2v6h6"/><path d="M16 13H8"/><path d="M16 17H8"/><path d="M10 9H8"/>',
    "compass": '<circle cx="12" cy="12" r="10"/>'
               '<polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/>'
            '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "book": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
             '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "leaf": '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10Z"/>'
            '<path d="M2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/>'
             '<path d="M12 9v4"/><path d="M12 17h.01"/>',
    "home": '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 22V12h6v10"/>',
    "briefcase": '<rect width="20" height="14" x="2" y="7" rx="2" ry="2"/>'
                 '<path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>',
    "cart": '<circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/>'
            '<path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/>',
    "family": '<circle cx="9" cy="7" r="3"/><circle cx="17" cy="9" r="2"/>'
              '<path d="M3 21v-2a5 5 0 0 1 10 0v2"/><path d="M14 21v-1.5a3.5 3.5 0 0 1 7 0V21"/>',
    "hammer": '<path d="m15 12-8.5 8.5a2.12 2.12 0 1 1-3-3L12 9"/>'
              '<path d="M17.64 15 22 10.64"/>'
              '<path d="m20.91 11.7-1.25-1.25c-.6-.6-.93-1.4-.93-2.25v-.86L16.01 4.6a5.56 5.56 0 0 0-3.94-1.64H9l.92.82A6.18 6.18 0 0 1 12 8.4v1.56l2 2h2.47l2.26 1.91"/>',
    "building": '<rect width="16" height="20" x="4" y="2" rx="2"/><path d="M9 22v-4h6v4"/>'
                '<path d="M8 6h.01"/><path d="M16 6h.01"/><path d="M12 6h.01"/><path d="M12 10h.01"/>'
                '<path d="M12 14h.01"/><path d="M16 10h.01"/><path d="M16 14h.01"/><path d="M8 10h.01"/>'
                '<path d="M8 14h.01"/>',
    "gavel": '<path d="m14 13-7.5 7.5c-.83.83-2.17.83-3 0 0 0 0 0 0 0a2.12 2.12 0 0 1 0-3L11 10"/>'
             '<path d="m16 16 6-6"/><path d="m8 8 6-6"/><path d="m9 7 8 8"/><path d="m21 11-8-8"/>',
    "globe": '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/>'
             '<path d="M2 12h20"/>',
    "landmark": '<line x1="3" x2="21" y1="22" y2="22"/><line x1="6" x2="6" y1="18" y2="11"/>'
                '<line x1="10" x2="10" y1="18" y2="11"/><line x1="14" x2="14" y1="18" y2="11"/>'
                '<line x1="18" x2="18" y1="18" y2="11"/><polygon points="12 2 20 7 4 7"/>',
    "arrow": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
}


def _svg_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def icon(name: str, size: int = 22) -> str:
    """
    Icône prenant la couleur du texte (currentColor).

    st.html retire les balises <svg> : le dessin passe donc par un masque CSS
    (image data:, autorisée par la CSP img-src) peint avec la couleur du texte.
    """
    uri = _svg_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        f"{ICONS[name]}</svg>"
    )
    return (
        f'<span class="aj-ico" aria-hidden="true" style="width:{size}px;height:{size}px;'
        f"-webkit-mask-image:url({uri});mask-image:url({uri})\"></span>"
    )


def esc(text: str) -> str:
    return html.escape(text, quote=False)


# --------------------------------------------------------------------------
# Illustrations « plaques de verre » (SVG en data: URI, aucune image externe)
# --------------------------------------------------------------------------
# Projection isométrique d'un carré de côté 80 : x' = 0,866(x - y), y' = 0,5(x + y).
_ISO = "matrix(0.866,0.5,-0.866,0.5,{x},{y})"


def _glass_defs() -> str:
    return (
        "<defs>"
        '<linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#FFFFFF" stop-opacity=".95"/>'
        '<stop offset=".55" stop-color="#E4E4E1" stop-opacity=".85"/>'
        '<stop offset="1" stop-color="#B9B9B5" stop-opacity=".9"/></linearGradient>'
        '<linearGradient id="e" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#8E8E8A"/><stop offset="1" stop-color="#3A3A37"/></linearGradient>'
        '<filter id="b" x="-50%" y="-50%" width="200%" height="200%">'
        '<feGaussianBlur stdDeviation="7"/></filter>'
        "</defs>"
    )


def _plate(x: float, y: float, label: str = "", glyph: str = "", opacity: float = 1.0) -> str:
    """Une plaque de verre vue en isométrie, avec texte ou icône gravés dessus."""
    iso = _ISO.format(x=x, y=y)
    out = (
        f'<g opacity="{opacity}">'
        # tranche (épaisseur) : même plaque décalée de 5 px vers le bas
        f'<rect transform="{_ISO.format(x=x, y=y + 5)}" width="80" height="80" rx="9" fill="url(#e)"/>'
        f'<rect transform="{iso}" width="80" height="80" rx="9" fill="url(#g)" '
        'stroke="#FFFFFF" stroke-opacity=".9" stroke-width="1"/>'
    )
    if glyph:
        out += (
            f'<g transform="{iso} translate(16 16) scale(2)" fill="none" stroke="{INK}" '
            f'stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" opacity=".85">{glyph}</g>'
        )
    if label:
        out += (
            f'<text transform="{iso}" x="40" y="44" text-anchor="middle" font-size="8.5" '
            f'font-family="Segoe UI, Arial, sans-serif" fill="{INK}" opacity=".8">{esc(label)}</text>'
        )
    return out + "</g>"


def glass_tile(icon_name: str) -> str:
    """Petite illustration de catégorie : deux plaques empilées, icône sur le dessus."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 150">'
        + _glass_defs()
        + '<ellipse cx="100" cy="128" rx="62" ry="12" fill="#000" opacity=".16" filter="url(#b)"/>'
        + _plate(100, 40, opacity=.75)
        + _plate(100, 22, glyph=ICONS[icon_name])
        + "</svg>"
    )
    return _svg_uri(svg)


def glass_stack(labels: list[str]) -> str:
    """Grande illustration d'accueil : plaques espacées, une étiquette par plaque."""
    n, gap = len(labels), 38
    top = 14
    bottom = top + gap * (n - 1) + 85
    plates = "".join(
        _plate(100, top + gap * (n - 1 - i), label=lab, opacity=1.0 if i == n - 1 else .55)
        for i, lab in enumerate(labels)
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 {bottom + 30}">'
        + _glass_defs()
        + f'<ellipse cx="100" cy="{bottom + 12}" rx="66" ry="11" fill="#000" opacity=".2" filter="url(#b)"/>'
        + plates
        + "</svg>"
    )
    return _svg_uri(svg)


_CSS = f"""
<style>
:root {{
  --aj-green: {GREEN};
  --aj-green-soft: {GREEN_SOFT};
  --aj-ink: {INK};
  --aj-paper: {PAPER};
  --aj-line: {LINE};
  --aj-muted: rgba(20, 20, 19, 0.62);
}}
html, body, [class*="st-"], .stMarkdown, button, input, textarea {{
  font-family: "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system,
               "Helvetica Neue", Arial, sans-serif;
}}
/* Les icônes de Streamlit (flèches, chevrons) gardent leur police d'icônes. */
[data-testid="stIconMaterial"], [class*="material-symbols"] {{
  font-family: "Material Symbols Rounded" !important;
}}
.block-container {{ padding-top: 2rem; max-width: 900px; }}
.stApp h1 {{ font-weight: 400 !important; letter-spacing: -0.035em; line-height: 1.05; }}
.stApp h2, .stApp h3 {{ font-weight: 450 !important; letter-spacing: -0.02em; }}

/* Boutons « pilule » ; le bouton principal porte une flèche dans un rond. */
.stButton > button, .stLinkButton > a, .stFormSubmitButton > button, .stDownloadButton > button {{
  border-radius: 999px; font-weight: 500; border: 1px solid var(--aj-line);
  transition: transform .15s ease, background-color .15s ease, box-shadow .15s ease;
}}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"] {{
  background: var(--aj-green); border-color: var(--aj-green); color: #fff;
  padding: .55rem .6rem .55rem 1.3rem; gap: .7rem;
}}
.stButton > button[kind="primary"]::after, .stFormSubmitButton > button[kind="primaryFormSubmit"]::after {{
  content: "→"; display: inline-grid; place-items: center; width: 1.65rem; height: 1.65rem;
  border-radius: 999px; background: #fff; color: var(--aj-green); font-weight: 700;
  transition: transform .15s ease;
}}
.stButton > button[kind="primary"]:hover::after,
.stFormSubmitButton > button[kind="primaryFormSubmit"]:hover::after {{ transform: translateX(3px); }}
.stButton > button:hover, .stDownloadButton > button:hover {{ transform: translateY(-1px); }}

/* Blocs Streamlit adoucis */
[data-testid="stExpander"] details {{ border-radius: 16px; border-color: var(--aj-line); background: #fff; }}
[data-testid="stForm"] {{ border-radius: 20px; border-color: var(--aj-line); background: #fff; }}
[data-testid="stAlert"] {{ border-radius: 16px; }}
[data-testid="stChatMessage"] {{ background: transparent; }}
[data-testid="stChatInput"] textarea {{ font-size: 1rem; }}
[data-baseweb="tab-list"] {{ gap: .35rem; }}
[data-baseweb="tab"] {{ border-radius: 999px; padding: .35rem .95rem !important; }}
[data-baseweb="tab"][aria-selected="true"] {{ background: var(--aj-green-soft); }}
[data-baseweb="tab-highlight"], [data-baseweb="tab-border"] {{ display: none; }}

/* Barre latérale */
[data-testid="stSidebar"] {{ background: #F3F3F1; }}
[data-testid="stSidebar"] .stButton > button {{ justify-content: flex-start; }}
.aj-ico {{
  display: inline-block; flex: none; background-color: currentColor;
  -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat;
  -webkit-mask-position: center; mask-position: center;
  -webkit-mask-size: contain; mask-size: contain;
}}
.aj-brand {{ display: flex; align-items: center; gap: .6rem; margin: .2rem 0 .6rem; }}
.aj-brand-mark {{
  width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center;
  background: var(--aj-green); color: #fff;
}}
.aj-brand-logo {{ width: 40px; height: 40px; object-fit: contain; border-radius: 10px; }}
.aj-brand-name {{ font-weight: 600; font-size: 1.02rem; line-height: 1.15; letter-spacing: -.01em; }}
.aj-brand-sub {{ font-size: .78rem; color: var(--aj-muted); }}

/* Bandeau d'annonce */
.aj-band {{
  background: var(--aj-green); color: #fff; text-align: center; font-size: .86rem;
  padding: .55rem 1rem; border-radius: 999px; margin-bottom: 1.4rem;
}}
.aj-band span {{ opacity: .72; }}

/* Accueil */
.aj-hero {{
  display: grid; grid-template-columns: 1.25fr 1fr; align-items: center; gap: 1rem;
  padding: 1.2rem 0 1.4rem;
}}
.aj-hero h1 {{
  font-size: clamp(2.2rem, 5vw, 3.2rem) !important; margin: 0 0 1rem !important; padding: 0 !important;
  color: var(--aj-ink);
}}
.aj-hero p {{ font-size: 1.12rem; line-height: 1.55; color: var(--aj-muted); margin: 0; max-width: 30rem; }}
.aj-hero img {{ width: 100%; max-width: 330px; justify-self: center; animation: aj-float 6s ease-in-out infinite; }}
@keyframes aj-float {{ 0%, 100% {{ transform: translateY(0); }} 50% {{ transform: translateY(-8px); }} }}
.aj-kicker {{ font-size: .8rem; letter-spacing: .14em; text-transform: uppercase; color: var(--aj-muted); margin: 2.2rem 0 .9rem; }}
.aj-stats {{ display: grid; grid-template-columns: repeat(3, 1fr); border-top: 1px solid var(--aj-line); margin-top: 2rem; }}
.aj-stat {{ padding: 1.1rem 1rem 0 0; }}
.aj-stat b {{ display: block; font-size: 2rem; font-weight: 400; letter-spacing: -.03em; color: var(--aj-ink); }}
.aj-stat span {{ font-size: .88rem; color: var(--aj-muted); }}
.aj-steps {{ display: grid; gap: 1px; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  background: var(--aj-line); border: 1px solid var(--aj-line); border-radius: 20px; overflow: hidden; }}
.aj-step {{ background: #fff; padding: 1.1rem 1.1rem 1.2rem; }}
.aj-step-num {{ font-size: .78rem; color: var(--aj-muted); font-variant-numeric: tabular-nums; }}
.aj-step h5 {{ margin: .4rem 0 .3rem; font-size: 1rem; font-weight: 600; padding: 0; }}
.aj-step p {{ margin: 0; font-size: .88rem; line-height: 1.45; color: var(--aj-muted); }}
.aj-note {{
  display: flex; gap: .7rem; padding: .9rem 1.1rem; border-radius: 16px; font-size: .9rem; line-height: 1.5;
  background: #fff; border: 1px solid var(--aj-line);
}}
.aj-note .aj-ico {{ flex: none; color: var(--aj-green); margin-top: .15rem; }}
.aj-note ul {{ margin: .2rem 0 0; padding-left: 1.1rem; }}

/* Cartes-boutons de catégories et d'exemples (classe CSS st-key-CLE ajoutée par Streamlit) */
[class*="st-key-cat_"] button {{
  width: 100%; min-height: 168px; border-radius: 20px !important; background-color: #fff;
  background-repeat: no-repeat; background-position: center 12px; background-size: auto 104px;
  display: flex; align-items: flex-end; justify-content: flex-start; padding: 0 1rem .9rem !important;
  text-align: left; box-shadow: 0 1px 0 rgba(0,0,0,.02);
}}
[class*="st-key-cat_"] button:hover {{ border-color: var(--aj-green); box-shadow: 0 10px 28px rgba(11,61,46,.10); }}
[class*="st-key-cat_"] button p {{ font-size: .95rem; font-weight: 550; line-height: 1.25; }}
[class*="st-key-ex_"] button {{
  width: 100%; justify-content: flex-start; text-align: left; background: #fff;
  border-radius: 16px !important; padding: .75rem 1rem !important;
}}
[class*="st-key-ex_"] button p {{ font-size: .93rem; }}
[class*="st-key-ex_"] button:hover {{ border-color: var(--aj-green); }}

/* Réponse de l'assistant */
.aj-lead {{ font-size: 1.12rem; line-height: 1.5; font-weight: 500; color: var(--aj-ink); margin: .1rem 0 .4rem; }}
.aj-ask {{
  display: flex; gap: .6rem; align-items: flex-start; padding: .75rem 1rem; border-radius: 16px;
  background: var(--aj-green-soft); color: var(--aj-green); font-size: .95rem; margin: .4rem 0;
}}
.aj-next {{
  display: flex; gap: .65rem; align-items: flex-start; padding: .8rem 1rem; border-radius: 16px;
  border: 1px solid var(--aj-green); font-size: .95rem; margin: .6rem 0 .3rem;
}}
.aj-next .aj-ico {{ color: var(--aj-green); margin-top: .1rem; }}
.aj-sol {{ border: 1px solid var(--aj-line); border-radius: 16px; padding: .8rem 1rem; background: #fff; }}
.aj-sol-head {{ display: flex; gap: .6rem; align-items: baseline; }}
.aj-sol-num {{ font-size: .8rem; color: var(--aj-muted); font-variant-numeric: tabular-nums; }}
.aj-sol h6 {{ margin: 0; padding: 0; font-size: 1rem; font-weight: 600; }}
.aj-sol p {{ margin: .3rem 0 .45rem; font-size: .9rem; line-height: 1.45; color: var(--aj-muted); }}
.aj-tags {{ display: flex; flex-wrap: wrap; gap: .35rem; }}
.aj-tag {{ font-size: .76rem; padding: .18rem .6rem; border-radius: 999px; background: #F1F1EE; color: var(--aj-ink); }}
.aj-tag.law {{ background: var(--aj-green-soft); color: var(--aj-green); }}
.aj-quote {{ border-left: 2px solid var(--aj-green); padding: .1rem 0 .1rem .9rem; margin: .3rem 0 .8rem;
  font-size: .9rem; line-height: 1.55; color: var(--aj-ink); }}
.aj-quote small {{ display: block; color: var(--aj-muted); margin-top: .3rem; }}

/* Le script « page en français » n'occupe aucune place à l'écran. */
.element-container:has(iframe[height="0"]),
[data-testid="stElementContainer"]:has(iframe[height="0"]) {{ display: none; }}
@media (max-width: 640px) {{
  .stApp h1 {{ font-size: 2.1rem !important; line-height: 1.1 !important; }}
  .block-container {{ padding-top: 3.2rem; }}
  .aj-band {{ font-size: .8rem; }}
  .aj-hero {{ grid-template-columns: 1fr; }}
  .aj-hero img {{ max-width: 230px; order: -1; }}
  .aj-stats {{ grid-template-columns: 1fr 1fr 1fr; }}
  .aj-stat b {{ font-size: 1.45rem; }}
  [class*="st-key-cat_"] button {{ min-height: 150px; background-size: auto 92px; }}
}}
</style>
"""

_FORCE_FRENCH = """
<script>
  const doc = window.parent.document;
  doc.documentElement.lang = "fr";
  doc.documentElement.setAttribute("translate", "no");
  if (!doc.querySelector('meta[name="google"]')) {
    const meta = doc.createElement("meta");
    meta.name = "google";
    meta.content = "notranslate";
    doc.head.appendChild(meta);
  }
</script>
"""


def apply_theme() -> None:
    """À appeler au début de chaque exécution de la page."""
    st.html(_CSS)
    components.html(_FORCE_FRENCH, height=0)


# --------------------------------------------------------------------------
# Marque blanche (partenaire : mairie, association, maison France services…)
# --------------------------------------------------------------------------
# Variables d'environnement, toutes facultatives :
#   PARTNER_NAME       nom affiché (« proposé par … »)
#   PARTNER_TAGLINE    remplace le sous-titre
#   PARTNER_LOGO_PATH  fichier local PNG, JPEG ou SVG (≤ 300 Ko). Il est intégré
#                      en data: URI, seule source d'image autorisée par la CSP.

_LOGO_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}
MAX_LOGO_BYTES = 300 * 1024


def partner() -> dict:
    name = os.getenv("PARTNER_NAME", "").strip()[:80]
    tagline = os.getenv("PARTNER_TAGLINE", "").strip()[:120]
    return {"name": name, "tagline": tagline, "logo": _partner_logo()}


def _partner_logo() -> str:
    path = os.getenv("PARTNER_LOGO_PATH", "").strip()
    if not path:
        return ""
    mime = _LOGO_MIME.get(os.path.splitext(path)[1].lower())
    try:
        if not mime or os.path.getsize(path) > MAX_LOGO_BYTES:
            return ""
        with open(path, "rb") as f:
            return f"data:{mime};base64," + base64.b64encode(f.read()).decode()
    except OSError:
        return ""


def render_brand() -> None:
    """Logo et nom du service, en tête de la barre latérale."""
    p = partner()
    sub = esc(p["tagline"]) if p["tagline"] else "Information gratuite · droit français"
    if p["name"]:
        sub += f'<br>Proposé par <b>{esc(p["name"])}</b>'
    mark = (f'<img class="aj-brand-logo" src="{p["logo"]}" alt="">' if p["logo"]
            else f'<div class="aj-brand-mark">{icon("scale", 22)}</div>')
    st.html(
        '<div class="aj-brand">'
        f"{mark}"
        '<div><div class="aj-brand-name">Assistant juridique</div>'
        f'<div class="aj-brand-sub">{sub}</div></div>'
        "</div>"
    )


# --------------------------------------------------------------------------
# Lecture à voix haute (synthèse vocale du navigateur, rien n'est envoyé)
# --------------------------------------------------------------------------

SPEECH_LANG = {"fr": "fr-FR", "en": "en-GB", "es": "es-ES", "ar": "ar-SA", "pt": "pt-PT", "tr": "tr-TR"}


def speech_text(markdown_text: str) -> str:
    """Texte débarrassé de la mise en forme Markdown, pour la lecture."""
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", markdown_text or "")
    t = re.sub(r"[*_`#>|]+", "", t)
    return re.sub(r"\s+", " ", t).strip()[:6000]


def listen_button(markdown_text: str, language: str = "fr") -> None:
    """Bouton « Écouter » / « Arrêter » utilisant speechSynthesis (local au navigateur)."""
    payload = json.dumps({"text": speech_text(markdown_text), "lang": SPEECH_LANG.get(language, "fr-FR")})
    components.html(
        f"""
<button id="b" style="font:500 14px system-ui,sans-serif;padding:6px 14px;border-radius:999px;
 border:1px solid rgba(128,128,128,.45);background:transparent;color:#2D5AA8;cursor:pointer">
 🔊 Écouter</button>
<script>
const d = {payload};
const b = document.getElementById("b");
const synth = window.speechSynthesis;
if (!synth) {{ b.disabled = true; b.textContent = "Lecture non disponible"; }}
b.onclick = () => {{
  if (synth.speaking) {{ synth.cancel(); b.textContent = "🔊 Écouter"; return; }}
  const u = new SpeechSynthesisUtterance(d.text);
  u.lang = d.lang; u.rate = 0.95;
  u.onend = () => {{ b.textContent = "🔊 Écouter"; }};
  synth.speak(u); b.textContent = "⏹ Arrêter";
}};
</script>""",
        height=44,
    )
