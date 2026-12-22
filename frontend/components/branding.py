"""Logo and shared markup."""
LOGO_SVG = ('<svg width="{s}" height="{s}" viewBox="0 0 40 40"><defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#3B6BE8"/><stop offset="1" stop-color="#A3CF3B"/></linearGradient></defs>'
            '<rect width="40" height="40" rx="12" fill="url(#lg)"/><path d="M11 29L20 10l9 19" fill="none" stroke="#fff" '
            'stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/><path d="M15 23h10" stroke="#fff" '
            'stroke-width="3.4" stroke-linecap="round"/></svg>')


def logo_row(size: int = 38) -> str:
    return f'<div class="logo-row">{LOGO_SVG.format(s=size)}<span>Arzadzz</span></div>'
