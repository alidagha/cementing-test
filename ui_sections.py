"""Shared presentation architecture for the Cementing Engineering Report app.

Single owner of the application presentation contract (GUX-R4 live alignment
of the approved GUX-R2/R3 design system onto current Main). Public API:

- install_styles(): the one stylesheet installation. Call exactly once from
  main.py before phase routing.
- phase_heading(text): semantic H2 phase title bar (#173B61).
- section_heading(text, *, level=3): standalone structural dark heading.
- section_panel(key, text, *, level=3, density="normal"): context manager
  creating one stable uniquely keyed outer panel, attaching its shared
  header, and yielding a distinct keyed native body container.
- subsection_heading(text, *, level=4): pale semantic band.

Design tokens, keyed selectors and the relocated B8/UX-B1/UAT27 rules are
documented inline in the stylesheet below. No JavaScript, no DOM
manipulation, no new dependency, no persisted or canonical state; container
keys are transient and never saved.
"""
import html as _html

import streamlit as st

__all__ = [
    "install_styles",
    "phase_heading",
    "section_heading",
    "section_panel",
    "subsection_heading",
    "dataset_band",
]

_PANEL_LEVELS = (3, 4, 5)
_DENSITIES = ("normal", "dense")


def _native_option(name):
    value = st.get_option(name)
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(f"Native theme option {name} is required by install_styles().")
    return value.strip()


def _escape(text):
    return _html.escape(str(text), quote=True)


def _heading_markup(tag, classes, text, *, density=None):
    attrs = ""
    if density is not None:
        attrs = f' data-gux-density="{density}"'
    return f'<{tag} class="{classes}"{attrs}>{_escape(text)}</{tag}>'


def install_styles():
    """Install the one shared stylesheet (document-level, style-only)."""
    native_primary = _native_option("theme.primaryColor")
    native_sidebar_bg = _native_option("theme.sidebar.backgroundColor")
    stylesheet = _build_stylesheet(native_primary=native_primary,
                                   native_sidebar_bg=native_sidebar_bg)
    st.html(stylesheet)


def _build_stylesheet(*, native_primary, native_sidebar_bg):
    return f"""
<style>
/* GUX-R4 shared presentation contract: one stylesheet owner relocated from the
   two former main.py st.html blocks (B8 numeric alignment + UX-B1 prototype
   rules) plus the approved shared component styles. Scoped CSS only; no JS, no
   DOM mutation. Selectors are scoped to keyed native widgets or verified native
   testids on Streamlit 1.64.0. */

:root {{
  /* ---- Native-owned theme values (public st.get_option reads, 1.64.0). ---- */
  --gux-native-primary: {native_primary};          /* canonical section blue */
  --gux-native-sidebar-bg: {native_sidebar_bg};    /* phase bar structural navy */
  --gux-native-surface: #FFFFFF;                   /* white surface alias */
  --gux-native-workspace: #F5F7FA;
  --gux-native-text: #233247;
  --gux-native-widget-border: #788CA2;             /* native rest borders, kept */

  /* ---- UX control family (UX-B1 accepted values). ---- */
  --gux-ctrl-surface: #FFFFFF;       /* tab/secondary-button control surface */
  --gux-ctrl-border: #667F99;        /* control border (tab, secondary button, expander) */
  --gux-ctrl-text: #203247;          /* control label text */
  --gux-ctrl-hover-surface: #F0F5FA;
  --gux-ctrl-hover-border: #174E85;
  --gux-ctrl-active-surface: #DCE8F4;
  --gux-emph-surface: #174E85;       /* selected tab / primary button emphasis */
  --gux-emph-hover: #123F6D;
  --gux-emph-active: #0E3258;

  /* ---- Focus (UX focus ring role; distinct from native primary). ---- */
  --gux-focus: #003D83;

  /* ---- Keyed tab tray chrome. ---- */
  --gux-tray-bg: #E7EEF5;
  --gux-tray-border: #D0DCE8;

  /* ---- Sidebar navigation rail family. ---- */
  --gux-rail-dark: #19416B;          /* sidebar secondary base surface */
  --gux-rail-hover: #20476B;
  --gux-rail-selected: #244F78;
  --gux-rail-press: #102E4B;
  --gux-rail-accent: #B8D7F5;        /* rail focus/selected accent */
  --gux-rail-caption: #AFC9E4;
  --gux-rail-caption-selected: #D0E1F2;
  --gux-rail-surface: #F5F7FA;
  --gux-rail-border: #AFC9E4;

  /* ---- Field interaction (hover/focus edge on native carriers). ---- */
  --gux-input-hover-border: #526577;

  /* ---- Expander summary surfaces. ---- */
  --gux-summary-surface: #EEF2F6;
  --gux-summary-hover: #F0F5FA;
  --gux-summary-open: #E1EBF5;

  /* ---- Typed alert feedback roles (content/severity unchanged). ---- */
  --gux-warn-bg: #FFF5DF;
  --gux-warn-fg: #7A4B08;
  --gux-warn-accent: #A36B13;
  --gux-err-bg: #FFF0EE;
  --gux-err-fg: #9F241B;
  --gux-err-accent: #B42318;

  /* ---- Shared structural components (Word-inspired approved design). ---- */
  --gux-phase-bar-bg: {native_sidebar_bg};  /* phase heading bar */
  --gux-phase-bar-fg: #FFFFFF;
  --gux-section-bg: {native_primary};       /* major attached heading */
  --gux-section-fg: #FFFFFF;
  --gux-band-bg: #E7EEF5;                   /* subsection/dataset band */
  --gux-band-fg: #173B61;
  --gux-panel-bg: #FFFFFF;                  /* panel body */
  --gux-panel-border: #A8BACD;
  --gux-panel-padding: 12px;                /* normal body inset */
  --gux-panel-padding-dense: 8px;           /* dense body inset */
  --gux-panel-gap: 10px;                    /* body internal gap */
  --gux-radius: 6px;
  --gux-band-radius: 4px;

  /* ---- Neutral engineering values and real statuses (no new authority). ---- */
  --gux-neutral-value: #1F497D;
  --gux-reviewed: #158237;
  --gux-readings-valid: #0054A3;
  --gux-attention: #A04E0A;
}}

/* UAT29-A: only read-only Phase IV timing surfaces, not editable controls or other alerts. */
[class*="st-key-phase4_time_"] {{container-type:inline-size;}}
[class*="st-key-phase4_time_"] > [data-testid="stElementContainer"]:first-child [data-testid="stMarkdown"] {{height:1.75rem;}}
[class*="st-key-phase4_time_"] > [data-testid="stElementContainer"]:first-child [data-testid="stMarkdown"] > div {{height:100%;}}
[class*="st-key-phase4_time_"] > [data-testid="stElementContainer"]:first-child p {{
  font-size:14px; line-height:1.3; margin:0; white-space:nowrap;
}}
@container (max-width:120px) {{
  [class*="st-key-phase4_time_"] > [data-testid="stElementContainer"]:first-child [data-testid="stMarkdown"] {{height:3.05rem;}}
}}
[class*="st-key-phase4_time_"] [data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {{
  box-sizing:border-box; height:2.5rem; min-height:2.5rem; padding:0.375rem 0.75rem;
  display:flex; align-items:center;
}}
[class*="st-key-phase4_time_"] [data-testid="stAlertContentInfo"] p {{margin:0;}}

/* ---------- B8 static dataset tables: exact keyed numeric alignment ---------- */
:is([class^="st-key-b8_static_"], [class*=" st-key-b8_static_"])
  [data-testid="stTable"] table :is(th, td) {{
  text-align: center !important;
}}

/* ---------- UX-B1 keyed native tab trays (four keyed groups incl. Pre-flush) ---------- */
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tablist"] {{
  gap:4px; background:var(--gux-tray-bg); border:1px solid var(--gux-tray-border); border-radius:6px; padding:3px; border-bottom:1px solid var(--gux-tray-border);
  /* F3: tray hugs its tabs (no long empty decorative track); constrained by real available width when
     overflowing. The tablist is the verified native scroller; buttons anchor to the full-width strip
     container, panels are separate siblings — panel width is unchanged. */
  width:fit-content; max-width:100%; box-sizing:border-box; align-self:flex-start;
}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"] {{
  height:36px; padding:0 12px; margin:0; flex-shrink:0; align-self:center;
  border:1px solid var(--gux-ctrl-border); border-radius:5px; background:var(--gux-ctrl-surface); color:var(--gux-ctrl-text);
  transition:background-color 100ms,border-color 100ms,color 100ms;
}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"] p {{font-size:14px;line-height:1.2;margin:0;font-weight:600;}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"]:hover:not([aria-selected="true"]) {{background:var(--gux-ctrl-hover-surface);border-color:var(--gux-ctrl-hover-border);}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"]:active:not([aria-selected="true"]) {{background:var(--gux-ctrl-active-surface);}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"][aria-selected="true"] {{background:var(--gux-emph-surface);border-color:var(--gux-emph-surface);color:#FFFFFF;}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"][aria-selected="true"] p {{font-weight:700;color:#FFFFFF;}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"][aria-selected="true"]:hover {{background:var(--gux-emph-hover);border-color:var(--gux-emph-hover);}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"][aria-selected="true"]:active {{background:var(--gux-emph-active);border-color:var(--gux-emph-active);}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"]:focus-visible {{outline:2px solid var(--gux-focus);outline-offset:-3px;}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"][aria-selected="true"]:focus-visible {{outline-color:#FFFFFF;}}
:is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"] .react-aria-SelectionIndicator {{display:none;}}

/* Streamlit 1.64.0 native number-step group; keep the editor and its feedback. */
[data-testid="stNumberInputContainer"] > div:has(> [data-testid="stNumberInputStepDown"]):has(> [data-testid="stNumberInputStepUp"]) {{
  display:none;
}}

/* R2 verified native radio wrapper. Ensure actual parent's available width, not viewport width. */
/* F1: the keyed element container itself is the verified shrink-to-fit ancestor (computed 192.3px inside
   the 242.5px sidebar content column); stretch it to the column, scoped to this widget only. */
.st-key-_app_mode_key {{width:100%;min-width:0;}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] {{width:100%;align-items:stretch;gap:3px;}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div {{
  box-sizing:border-box;width:100%;max-width:100%;min-width:0;align-self:stretch;
  border-left:3px solid transparent;border-radius:6px;padding:1px 6px 1px 7px;margin:0;
  transition:background-color 100ms,border-color 100ms;
}}
.st-key-_app_mode_key label[data-testid="stRadioOption"] {{box-sizing:border-box;width:100%;min-height:28px;padding:2px 0;}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div:hover:not(:has(input:checked)) {{background:var(--gux-rail-hover);}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div:has(input:checked) {{background:var(--gux-rail-selected);border-left-color:var(--gux-rail-accent);}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div:has(input:checked) label[data-testid="stRadioOption"] p {{font-weight:600;}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div:active {{background:var(--gux-rail-press);}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div:has(:focus-visible) {{outline:2px solid var(--gux-rail-accent);outline-offset:1px;}}
/* F4: one coherent focus treatment — suppress only Chromium's default auto ring on the rail's own radio
   inputs; the row outline above is the proven equivalent visible replacement (scoped to this widget). */
.st-key-_app_mode_key [data-testid="stRadioOption"] input:focus {{outline:none;}}
/* F2: the caption's text-bearing wrapper carries native opacity:.6 (build-hash style) — that dimmed the
   declared token. Restore effective color on the verified carrier; selected caption lightened. */
.st-key-_app_mode_key [data-testid="stRadioCaption"] {{color:var(--gux-rail-caption);line-height:1.2;}}
.st-key-_app_mode_key [data-testid="stRadioCaption"] > div {{color:var(--gux-rail-caption);opacity:1;}}
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div:has(input:checked) [data-testid="stRadioCaption"],
.st-key-_app_mode_key [data-testid="stRadioGroup"] > div:has(input:checked) [data-testid="stRadioCaption"] > div {{color:var(--gux-rail-caption-selected);}}

/* Native role-scoped main actions; disabled controls untouched. */
section[data-testid="stMain"] button:is([kind="primary"],[kind="secondary"]):not(:disabled) {{border-radius:5px;transition:background-color 100ms,border-color 100ms,color 100ms;}}
section[data-testid="stMain"] button[kind="primary"]:not(:disabled) {{background:var(--gux-emph-surface);border-color:var(--gux-emph-surface);color:#FFFFFF;}}
section[data-testid="stMain"] button[kind="primary"]:not(:disabled):hover {{background:var(--gux-emph-hover);border-color:var(--gux-emph-hover);}}
section[data-testid="stMain"] button[kind="primary"]:not(:disabled):active {{background:var(--gux-emph-active);border-color:var(--gux-emph-active);}}
section[data-testid="stMain"] button[kind="secondary"]:not(:disabled) {{background:var(--gux-ctrl-surface);border-color:var(--gux-ctrl-border);color:var(--gux-ctrl-text);}}
section[data-testid="stMain"] button[kind="secondary"]:not(:disabled):hover {{background:var(--gux-ctrl-hover-surface);border-color:var(--gux-ctrl-hover-border);color:var(--gux-ctrl-hover-border);}}
section[data-testid="stMain"] button[kind="secondary"]:not(:disabled):active {{background:var(--gux-ctrl-active-surface);}}
section[data-testid="stMain"] button:is([kind="primary"],[kind="secondary"]):focus-visible {{outline:2px solid var(--gux-focus);outline-offset:2px;}}
section[data-testid="stMain"] [data-testid="stAlertContentWarning"],
section[data-testid="stMain"] [data-testid="stAlertContentWarning"] p {{color:var(--gux-warn-fg);}}
/* ---------- D3 sidebar secondary family (verified native kind anchors; PM/upload controls) ---------- */
[data-testid="stSidebar"] button[kind="secondary"]:not(:disabled) {{
  background:var(--gux-rail-dark);border-color:var(--gux-rail-border);color:var(--gux-rail-surface);border-radius:5px;
  transition:background-color 100ms,border-color 100ms,color 100ms;
}}
[data-testid="stSidebar"] button[kind="secondary"]:not(:disabled):hover {{background:var(--gux-rail-hover);border-color:var(--gux-rail-surface);}}
[data-testid="stSidebar"] button[kind="secondary"]:not(:disabled):active {{background:var(--gux-rail-press);}}
[data-testid="stSidebar"] button[kind="secondary"]:focus-visible {{outline:2px solid var(--gux-rail-accent);outline-offset:1px;}}

@media (prefers-reduced-motion:reduce) {{
  :is(.st-key-_phase7_fluid_tabs,.st-key-_phase5_slurry_tabs,.st-key-_phase6_spacer_tabs,.st-key-_phase6_preflush_tabs) [role="tab"],
  .st-key-_app_mode_key [data-testid="stRadioGroup"] > div,
  section[data-testid="stMain"] button:is([kind="primary"],[kind="secondary"]):not(:disabled),
  [data-testid="stSidebar"] button[kind="secondary"]:not(:disabled) {{transition:none;}}
}}

/* ---------- D4 field interaction (verified testid border carriers; native rest borders kept) ---------- */
/* Subtle hover edge; visible focus on the native outer control surface. Invalid inputs excluded. */
section[data-testid="stMain"] [data-testid="stTextInputRootElement"]:not(:has([aria-invalid="true"])):hover,
section[data-testid="stMain"] [data-testid="stNumberInputContainer"]:not(:has([aria-invalid="true"])):hover,
section[data-testid="stMain"] [data-testid="stTextAreaRootElement"]:not(:has([aria-invalid="true"])):hover {{
  border-color:var(--gux-input-hover-border);
}}
section[data-testid="stMain"] [data-testid="stTextInputRootElement"]:not(:has([aria-invalid="true"])):focus-within,
section[data-testid="stMain"] [data-testid="stNumberInputContainer"]:not(:has([aria-invalid="true"])):focus-within,
section[data-testid="stMain"] [data-testid="stTextAreaRootElement"]:not(:has([aria-invalid="true"])):focus-within {{
  border-color:var(--gux-focus);
}}
/* Selectbox: border carrier is a build-hash class with no stable testid on 1.64.0 — NOT APPLIED. */

/* ---------- D4 expanders (verified native details/summary anchors) ---------- */
section[data-testid="stMain"] [data-testid="stExpander"] details {{
  border-color:var(--gux-ctrl-border);border-radius:5px;
}}
section[data-testid="stMain"] [data-testid="stExpander"] details > summary {{
  background:var(--gux-summary-surface);transition:background-color 100ms;
}}
section[data-testid="stMain"] [data-testid="stExpander"] details > summary:hover {{background:var(--gux-summary-hover);}}
section[data-testid="stMain"] [data-testid="stExpander"] details > summary:focus-visible {{outline:2px solid var(--gux-focus);outline-offset:1px;}}
section[data-testid="stMain"] [data-testid="stExpander"] details[open] > summary {{background:var(--gux-summary-open);}}
@media (prefers-reduced-motion:reduce) {{
  section[data-testid="stMain"] [data-testid="stExpander"] details > summary {{transition:none;}}
}}

/* ---------- D5 typed feedback surfaces (verified :has() typed wrappers; content unchanged) ---------- */
section[data-testid="stMain"] [data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) [data-testid="stAlertContainer"] {{
  background-color:var(--gux-warn-bg);border-left:3px solid var(--gux-warn-accent);color:var(--gux-warn-fg);
}}
section[data-testid="stMain"] [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) [data-testid="stAlertContainer"] {{
  background-color:var(--gux-err-bg);border-left:3px solid var(--gux-err-accent);color:var(--gux-err-fg);
}}
section[data-testid="stMain"] [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) [data-testid="stAlertContentError"],
section[data-testid="stMain"] [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) [data-testid="stAlertContentError"] p {{color:var(--gux-err-fg);}}
/* Sidebar unsaved-changes warning: amber instead of the native yellow-over-navy read. */
[data-testid="stSidebar"] [data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) [data-testid="stAlertContainer"] {{
  background-color:var(--gux-warn-bg);border-left:3px solid var(--gux-warn-accent);
}}
[data-testid="stSidebar"] [data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]),
[data-testid="stSidebar"] [data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) p,
[data-testid="stSidebar"] [data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) [data-testid="stAlertContainer"] {{color:var(--gux-warn-fg);}}

/* ---------- Shared structural components (GUX-R2/R3 approved design, adapted) ---------- */
/* Phase heading (semantic H2): full-width navy title bar, standalone. */
section[data-testid="stMain"] h2.gux-phase-heading {{
  background:var(--gux-phase-bar-bg);color:var(--gux-phase-bar-fg);
  font-size:20px;font-weight:700;line-height:1.3;
  padding:9px 12px;border-radius:var(--gux-radius);margin:0;box-sizing:border-box;
}}

/* Section heading (H3/H4/H5): structural dark bar. Attached form takes top
   corners only; standalone form takes the full radius. */
section[data-testid="stMain"] :is(h3,h4,h5).gux-section-heading {{
  background:var(--gux-section-bg);color:var(--gux-section-fg);
  font-size:16px;font-weight:700;line-height:1.25;min-height:36px;
  padding:8px 12px;margin:0;box-sizing:border-box;
  display:flex;align-items:center;
}}
section[data-testid="stMain"] :is(h3,h4,h5).gux-section-heading.gux-standalone {{border-radius:var(--gux-radius);}}
section[data-testid="stMain"] :is(h3,h4,h5).gux-section-heading:not(.gux-standalone) {{border-radius:6px 6px 0 0;}}

/* Subsection/dataset band (H4/H5): pale semantic band, standalone. */
section[data-testid="stMain"] :is(h4,h5).gux-band-heading {{
  background:var(--gux-band-bg);color:var(--gux-band-fg);
  font-size:14px;font-weight:600;line-height:1.35;
  padding:6px 10px;border-radius:var(--gux-band-radius);margin:0;box-sizing:border-box;
}}

/* Neutralize the native markdown wrappers around shared headings so the bars
   are visually continuous with their bodies (verified 1.64.0 DOM chain:
   stElementContainer > stMarkdown > wrapper > stMarkdownContainer >
   stHeadingWithActionElements > heading). */
section[data-testid="stMain"] [data-testid="stMarkdownContainer"]:has(> [data-testid="stHeadingWithActionElements"] > :is(h2.gux-phase-heading, h3.gux-section-heading, h4.gux-section-heading, h5.gux-section-heading, h4.gux-band-heading, h5.gux-band-heading)) {{margin:0;padding:0;}}
section[data-testid="stMain"] [data-testid="stHeadingWithActionElements"]:has(> :is(h2.gux-phase-heading, h3.gux-section-heading, h4.gux-section-heading, h5.gux-section-heading, h4.gux-band-heading, h5.gux-band-heading)) {{margin:0;padding:0;width:100%;}}
section[data-testid="stMain"] [data-testid="stMarkdown"]:has(> div > [data-testid="stMarkdownContainer"] > [data-testid="stHeadingWithActionElements"] > :is(h2.gux-phase-heading, h3.gux-section-heading, h4.gux-section-heading, h5.gux-section-heading, h4.gux-band-heading, h5.gux-band-heading)) {{margin:0;}}
section[data-testid="stMain"] [data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] h2.gux-phase-heading),
section[data-testid="stMain"] [data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] :is(h3,h4,h5).gux-section-heading),
section[data-testid="stMain"] [data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] :is(h4,h5).gux-band-heading) {{margin:0;}}

/* Panel outer host: transparent keyed wrapper; zero gap joins header to body. */
section[data-testid="stMain"] [class^="st-key-gux_p_"],
section[data-testid="stMain"] [class*=" st-key-gux_p_"] {{
  padding:0;border:0;background:transparent;
}}

/* Panel body: white surface, approved border, attached bottom corners,
   centralized normal body inset and internal gap. */
section[data-testid="stMain"] [class^="st-key-gux_b_"],
section[data-testid="stMain"] [class*=" st-key-gux_b_"] {{
  background:var(--gux-panel-bg);
  border:1px solid var(--gux-panel-border);
  border-radius:0 0 var(--gux-radius) var(--gux-radius);
  padding:var(--gux-panel-padding);
  gap:var(--gux-panel-gap);
  box-sizing:border-box;width:100%;
}}
/* Dense body variant (explicit dense density only). */
section[data-testid="stMain"] [data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] :is(h3,h4,h5).gux-section-heading[data-gux-density="dense"]) + [data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"] {{
  padding:var(--gux-panel-padding-dense);
}}

/* Native dataset selection row: pale band on the keyed presentational wrapper
   (the checkbox keeps its one label, key, callback and accessible name). */
section[data-testid="stMain"] [class^="st-key-gux_d_"],
section[data-testid="stMain"] [class*=" st-key-gux_d_"] {{
  background: var(--gux-band-bg);
  border-radius: var(--gux-band-radius);
  padding: 6px 10px;
}}

/* Keyboard focus stays visible on native interactive controls (no suppression). */
</style>
"""


def phase_heading(text):
    """Semantic H2 phase title bar; exact existing phase wording."""
    st.markdown(_heading_markup("h2", "gux-phase-heading", text),
                unsafe_allow_html=True)


def section_heading(text, *, level=3):
    """Standalone structural dark heading for approved unwrappable boundaries."""
    if level not in _PANEL_LEVELS:
        raise ValueError(f"Unsupported section heading level: {level!r}")
    st.markdown(_heading_markup(f"h{level}", "gux-section-heading gux-standalone", text),
                unsafe_allow_html=True)


def subsection_heading(text, *, level=4):
    """Pale semantic band for true subgroups (and native dataset bands)."""
    if level not in (4, 5):
        raise ValueError(f"Unsupported subsection heading level: {level!r}")
    st.markdown(_heading_markup(f"h{level}", "gux-band-heading", text),
                unsafe_allow_html=True)


def dataset_band(key):
    """Keyed native row/container treatment for a dataset selection checkbox."""
    return st.container(key=f"gux_d_{key}", border=False, gap=None)


def section_panel(key, text, *, level=3, density="normal"):
    """Attached shared heading + keyed native body (context manager).

    The outer host container (key ``gux_p_<key>``) joins the heading bar and
    the keyed body container (``gux_b_<key>``) with zero internal gap so the
    dark header is visually attached to the white body. Caller widget keys,
    defaults, callbacks and ordering are untouched; panel keys are transient
    DOM identity only and never persist.
    """
    if level not in _PANEL_LEVELS:
        raise ValueError(f"Unsupported section panel level: {level!r}")
    if density not in _DENSITIES:
        raise ValueError(f"Unsupported density: {density!r}")

    import contextlib

    @contextlib.contextmanager
    def _panel():
        with st.container(key=f"gux_p_{key}", border=False, gap=None):
            st.markdown(
                _heading_markup(f"h{level}", "gux-section-heading", text,
                                density=density),
                unsafe_allow_html=True)
            with st.container(key=f"gux_b_{key}", border=False) as body:
                yield body

    return _panel()
