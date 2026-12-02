"""Where the visual-brand folder lives and what is in it."""
from django.conf import settings

BRAND_DIR = settings.BASE_DIR / 'visual-brand'
ICON_NAMES = frozenset(p.stem for p in (BRAND_DIR / 'icons').glob('*.svg'))
TAPE_VARIANTS = ('', 'spike', 'go', 'standby')

