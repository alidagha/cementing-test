"""File-backed Arial presentation; engineering render inputs remain untouched."""
from hashlib import sha256
from pathlib import Path

from matplotlib.ft2font import FT2Font
from matplotlib.text import Text

_ASSETS = {
    (False, False): ('arial.ttf', 'c9b76220a5be42ead4733611e417cd65c5fd8aeaa33eb56576ac378a37d130a1'),
    (True, False): ('arialbd.ttf', '766f06ac8761f82f25d032a220e89438f6064591af9915061f20b949efdedf69'),
    (False, True): ('ariali.ttf', '79a5742b865cf06891d4ae43e42cac0e5169c7b7b06b5b3c24ef8e0966d27b62'),
    (True, True): ('arialbi.ttf', 'e432c1b3568bd207e30e3d52d41e6431ea53a679eb52dd79b1a36aa6a4f3b994'),
}


def apply_arial(figure, *, dpi):
    try:
        return _apply_arial(figure, dpi=dpi)
    except Exception:
        # Dispose only this caller-owned drawing; never close other sessions.
        from matplotlib import pyplot
        pyplot.close(figure)
        raise


def _apply_arial(figure, *, dpi):
    """Freeze original layout, then change only figure-local text face files.

    Validate assets on every export (nested assets are outside the App build
    fingerprint). No rcParams, global font registration or renderer patching.
    Missing/replaced fonts and newly clipped/overlapping text refuse export.
    """
    faces = {}
    for key, (name, digest) in _ASSETS.items():
        path = Path(__file__).resolve().parent / 'assets' / 'fonts' / name
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Chart Arial asset missing or changed: {name}. Restore the supplied font assets.')
        font = FT2Font(str(path))
        if font.family_name != 'Arial':
            raise ValueError(f'Chart font is not genuine Arial: {name}.')
        faces[key] = (path, font)
    if getattr(figure, '_arial_applied', False):
        return figure
    original_dpi = figure.dpi
    try:
        figure.set_dpi(dpi)
        figure.canvas.draw()
        texts = [t for t in figure.findobj(Text) if t.get_visible() and t.get_text()]
        renderer = figure.canvas.get_renderer()
        before = [t.get_window_extent(renderer).frozen() for t in texts]
        # Owner-authorized baseline geometry freeze, including secondary axes.
        figure.set_layout_engine('none')
        for text in figure.findobj(Text):
            prop = text.get_fontproperties().copy()
            weight = prop.get_weight()
            bold = weight >= 600 if isinstance(weight, (int, float)) else weight in ('semibold', 'demibold', 'demi', 'bold', 'heavy', 'extra bold', 'black')
            path, font = faces[bold, prop.get_style() != 'normal']
            if text.get_usetex() or (text.get_parse_math() and '$' in text.get_text()):
                raise ValueError('Chart math text requires explicit Arial glyph verification.')
            if any(ord(c) not in font.get_charmap() for c in text.get_text() if not c.isspace()):
                raise ValueError(f'Arial lacks a required chart glyph: {text.get_text()!r}.')
            prop.set_family(['Arial'])
            prop.set_file(str(path))
            text.set_fontproperties(prop)
        figure.canvas.draw()
        after = [t.get_window_extent(figure.canvas.get_renderer()).frozen() for t in texts]
        width, height = figure.canvas.get_width_height()
        for old, new, text in zip(before, after, texts, strict=True):
            for edge, baseline in zip((new.x0, new.y0, width-new.x1, height-new.y1), (old.x0, old.y0, width-old.x1, height-old.y1), strict=True):
                if edge < min(0., baseline) - 1.:
                    raise ValueError(f'Arial chart text would be clipped: {text.get_text()!r}.')
        for i in range(len(texts)):
            for j in range(i):
                if not before[i].overlaps(before[j]) and after[i].overlaps(after[j]):
                    raise ValueError(f'Arial chart labels would overlap: {texts[i].get_text()!r}, {texts[j].get_text()!r}.')
        figure._arial_applied = True
        return figure
    finally:
        figure.set_dpi(original_dpi)
