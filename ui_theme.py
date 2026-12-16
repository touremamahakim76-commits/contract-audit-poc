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

ACCENT = "#C9A227"      # or — rappel de la balance de la justice
NAVY = "#0F2A52"
BLUE = "#2D5AA8"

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
}


def icon(name: str, size: int = 22) -> str:
    """
    Icône prenant la couleur du texte (currentColor).

    st.html retire les balises <svg> : le dessin passe donc par un masque CSS
    (image data:, autorisée par la CSP img-src) peint avec la couleur du texte.
    """
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        f"{ICONS[name]}</svg>"
    )
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    return (
        f'<span class="aj-ico" aria-hidden="true" style="width:{size}px;height:{size}px;'
        f"-webkit-mask-image:url({uri});mask-image:url({uri})\"></span>"
    )


def esc(text: str) -> str:
    return html.escape(text, quote=False)


_CSS = f"""
<style>
:root {{
  --aj-accent: {ACCENT};
  --aj-navy: {NAVY};
  --aj-blue: {BLUE};
  --aj-surface: rgba(127, 127, 127, 0.07);
  --aj-border: rgba(127, 127, 127, 0.22);
}}
html, body, [class*="st-"], .stMarkdown, button, input, textarea {{
  font-family: "Segoe UI Variable", "Segoe UI", system-ui, -apple-system,
               "Helvetica Neue", Arial, sans-serif;
}}
/* Les icônes de Streamlit (flèches, chevrons) gardent leur police d'icônes. */
[data-testid="stIconMaterial"], [class*="material-symbols"] {{
  font-family: "Material Symbols Rounded" !important;
}}
.block-container {{ padding-top: 2.2rem; max-width: 880px; }}
h1, h2, h3 {{ letter-spacing: -0.02em; }}

/* Boutons */
.stButton > button, .stLinkButton > a, .stFormSubmitButton > button {{
  border-radius: 12px; font-weight: 600; transition: transform .12s ease, box-shadow .12s ease;
}}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"] {{
  background: linear-gradient(135deg, var(--aj-blue), var(--aj-navy));
  border: 0; color: #fff; padding: .7rem 1.2rem;
  box-shadow: 0 6px 18px rgba(15, 42, 82, .28);
}}
.stButton > button:hover, .stFormSubmitButton > button:hover {{ transform: translateY(-1px); }}

/* Blocs Streamlit adoucis */
[data-testid="stExpander"] details {{ border-radius: 14px; border-color: var(--aj-border); }}
[data-testid="stForm"] {{ border-radius: 16px; border-color: var(--aj-border); }}
[data-testid="stAlert"] {{ border-radius: 14px; }}

/* Barre latérale */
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
  background: linear-gradient(135deg, var(--aj-blue), var(--aj-navy)); color: var(--aj-accent);
}}
.aj-brand-logo {{ width: 40px; height: 40px; object-fit: contain; border-radius: 10px; }}
.aj-brand-name {{ font-weight: 700; font-size: 1.05rem; line-height: 1.15; }}
.aj-brand-sub {{ font-size: .78rem; opacity: .7; }}

/* Accueil */
.aj-hero {{
  position: relative; overflow: hidden; border-radius: 22px; padding: 2.4rem 2.2rem 2.2rem;
  background: radial-gradient(circle at 85% 15%, rgba(201,162,39,.28), transparent 42%),
              linear-gradient(135deg, var(--aj-navy) 0%, #1B3A6B 55%, var(--aj-blue) 100%);
  color: #fff; margin-bottom: 1.6rem; box-shadow: 0 14px 40px rgba(15, 42, 82, .30);
}}
.aj-hero-mark {{ position: absolute; right: -10px; bottom: -24px; color: rgba(255,255,255,.08); }}
.aj-eyebrow {{
  display: inline-flex; align-items: center; gap: .45rem; font-size: .78rem; font-weight: 700;
  letter-spacing: .08em; text-transform: uppercase; color: var(--aj-accent);
}}
.aj-hero h1 {{
  color: #fff; font-size: clamp(1.9rem, 4.4vw, 2.7rem); line-height: 1.1; margin: .55rem 0 .7rem;
  padding: 0; font-weight: 800;
}}
.aj-hero p {{ color: rgba(255,255,255,.86); font-size: 1.06rem; max-width: 34rem; margin: 0 0 1.2rem; }}
.aj-pills {{ display: flex; flex-wrap: wrap; gap: .5rem; }}
.aj-pill {{
  font-size: .82rem; font-weight: 600; padding: .32rem .75rem; border-radius: 999px;
  background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.22); color: #fff;
}}
.aj-section {{ font-size: 1.3rem; font-weight: 750; margin: 1.6rem 0 .8rem; letter-spacing: -0.01em; }}
.aj-grid {{ display: grid; gap: .9rem; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }}
.aj-card {{
  background: var(--aj-surface); border: 1px solid var(--aj-border); border-radius: 18px;
  padding: 1.2rem 1.15rem; transition: transform .15s ease, border-color .15s ease;
}}
.aj-card:hover {{ transform: translateY(-2px); border-color: rgba(201,162,39,.55); }}
.aj-card-icon {{
  width: 44px; height: 44px; border-radius: 13px; display: grid; place-items: center;
  margin-bottom: .85rem; color: #fff;
}}
.aj-card h4 {{ margin: 0 0 .4rem; font-size: 1.02rem; font-weight: 700; padding: 0; }}
.aj-card p {{ margin: 0; font-size: .92rem; line-height: 1.5; opacity: .78; }}
.aj-steps {{ display: grid; gap: .75rem; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); }}
.aj-step {{ border-left: 3px solid var(--aj-accent); padding: .2rem 0 .2rem .9rem; }}
.aj-step-num {{ font-size: .75rem; font-weight: 800; letter-spacing: .08em; color: var(--aj-accent); }}
.aj-step h5 {{ margin: .15rem 0 .3rem; font-size: .98rem; font-weight: 700; padding: 0; }}
.aj-step p {{ margin: 0; font-size: .88rem; line-height: 1.45; opacity: .75; }}
.aj-chips {{ display: flex; flex-wrap: wrap; gap: .5rem; }}
.aj-chip {{
  font-size: .88rem; padding: .45rem .8rem; border-radius: 12px;
  background: var(--aj-surface); border: 1px dashed var(--aj-border);
}}
.aj-trust {{
  display: grid; gap: .8rem; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  margin: 1.6rem 0 1.2rem; padding: 1rem 1.1rem; border-radius: 16px;
  background: var(--aj-surface); border: 1px solid var(--aj-border);
}}
.aj-trust-item {{ display: flex; gap: .6rem; align-items: flex-start; font-size: .88rem; line-height: 1.4; }}
.aj-trust-item .aj-ico {{ flex: none; color: var(--aj-accent); margin-top: .1rem; }}
.aj-note {{
  display: flex; gap: .7rem; padding: .9rem 1rem; border-radius: 14px; font-size: .9rem; line-height: 1.5;
  background: rgba(201,162,39,.10); border: 1px solid rgba(201,162,39,.35);
}}
.aj-note .aj-ico {{ flex: none; color: var(--aj-accent); margin-top: .15rem; }}
.aj-note ul {{ margin: .2rem 0 0; padding-left: 1.1rem; }}
/* Le script « page en français » n'occupe aucune place à l'écran. */
.element-container:has(iframe[height="0"]),
[data-testid="stElementContainer"]:has(iframe[height="0"]) {{ display: none; }}
@media (max-width: 640px) {{
  .stApp h1 {{ font-size: 2rem !important; line-height: 1.15 !important; }}
  .block-container {{ padding-top: 1.2rem; }}
  .aj-hero {{ padding: 1.7rem 1.3rem; }}
  .aj-hero-mark {{ display: none; }}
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
