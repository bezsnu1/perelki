"""Cennik odsprzedaży. Dopasowania po samej nazwie służą wyłącznie do ręcznego porównania."""
import json
import math
import re
import time
from collections import defaultdict
from .core import matching as M
from .core.vinted import parse_catalog_items, _quantile_price, build_query, store_kind, is_new_condition
from .models import vinted_search_url
from .history7 import sizes, DAY
from .http import fetch, is_blocked

# Tylko kody wariantu, nigdy identyfikator sklepu, ogólny rdzeń ani sama nazwa serii.
CODES = {
    'Nike':r'(?:[A-Z]{2}\d{4}[- ]?\d{3}|\d{6}[- ]\d{3})',
    'adidas':r'(?:[A-Z]{2}\d{4}|[A-Z]\d{5})',
    'Puma':r'\d{6}[-_ ]\d{2}',
    'New Balance':r'[A-Z]{1,3}\d{3,4}[A-Z]{2,4}',
    'Reebok':r'(?:100\d{6}|HM\d{4})',
    'Converse':r'[A-Z]\d{5}C',
    'Under Armour':r'\d{7}[- ]\d{3}',
    'The North Face':r'(?:NF)?0A[A-Z0-9]{4,8}',
    'Salomon':r'L[C4]\d{6,7}',
    'Carhartt WIP':r'I0\d{5}(?:[- ]?[A-Z0-9]{4}|\d)?',
    'Tommy Hilfiger':r'(?:MW|WW|DM|DW|KB|KG|UM|UW)0[A-Z]{2}\d{5}',
    'Calvin Klein':r'(?:J30J|J20J|K10K|K20K|LV04)\d{5,6}',
    'Vans':r'VN0[A-Z0-9]{5,8}',
    'Asics':r'\d{4}[A-Z]\d{3}(?:[- ]?\d{3})?',
    'Lacoste':r'(?:TH|SH|PH|BH|XH|CH|EF|PF|SF)\d{4}',
    'Lyle & Scott':r'(?:TS|ML|JK|SH|KN)\d{3,4}[A-Z]{1,3}(?:-[A-Z0-9]{2,5})?',
    'Dickies':r'DK0A[A-Z0-9]{4,8}',
    'Levi\'s':r'(?:A\d{4}[- ]?\d{4}|\d{5}[- ]\d{4})',
    'Champion':r'(?:11\d{4}|2[012]\d{4})(?:[- ]?[A-Z]{2}\d{3})?',
    'Ellesse':r'SH[A-Z]\d{5}',
    'Fila':r'F[A-Z]{2}\d{4}',
    'Kappa':r'3[01][A-Z0-9]{5}',
}
CODES['Jordan'] = CODES['Nike']
_FALSE_CODE_RE = re.compile(
    r'^(?:(?:SS|FW|AW|SP|FA|HO|SU|EU|PL|UK|US|DE|XL|XS|XX)20[123]\d|(?:PL|EU|UK|US|XL|XS|XX|NO)\d{4})$'
)
COLORS = {'black':'black schwarz czarn noir nero', 'white':'white weiss bial blanc bianco',
          'red':'red rot czerwon scarlet rouge', 'blue':'blue blau niebies granat navy',
          'green':'green grun zielon', 'pink':'pink rozow', 'yellow':'yellow zol',
          'grey':'grey gray grau szar', 'brown':'brown brazow', 'purple':'purple fiolet'}


def codes(brand, value):
    if brand not in CODES:
        return set()
    hits = re.findall(r'(?<![A-Z0-9])('+CODES[brand]+r')(?![A-Z0-9])',value.upper())
    return {c for x in hits if not _FALSE_CODE_RE.match(c := re.sub('[-_ ]','',x))}


def code(o):
    # MandM ma wewnętrzne kody towaru. Nie wolno ich traktować jak kodów producenta.
    src = o.title+' '+o.sku
    if 'mandm.com' not in o.url:
        src += ' '+o.url.split('?')[0]
    matches = codes(o.brand,src)
    if len(matches) != 1:
        return ''
    return next(iter(matches))


def search(o):
    sku = code(o)
    if sku and o.brand in ('Nike','Jordan','Under Armour'):
        sku = sku[:-3]+'-'+sku[-3:]
    elif sku and o.brand == 'Puma' and len(sku) == 8 and sku.isdigit():
        sku = sku[:-2]+'-'+sku[-2:]
    return (o.brand+' '+sku) if sku else build_query(o.brand,o.title)


def colors(title):
    words = M.norm(title).split()
    return {c for c,toks in COLORS.items() if any(
        w==tok or (tok in ('czarn','bial','czerwon','granat','niebies','zielon','rozow','szar','fiolet','brazow') and w.startswith(tok))
        for w in words for tok in toks.split())}


def groups(o, items):
    key = code(o)
    out = defaultdict(list)
    if not key:
        return {}
    seen = set()
    palette = colors(o.title)
    valid = set(sizes(o))
    if not valid:
        return {}
    for it in items:
        title = it['title']
        if (not it.get('id') or it['id'] in seen or codes(o.brand,title)!={key}
                or M.brand_of('',it.get('brand','')) != o.brand):
            continue
        if re.search(r'\b(replika|fake|zestaw|pudelko|box|junior|dziec\w*|kids|uszkodz\w*)\b',M.norm(title)):
            continue
        other = colors(title)
        if palette and other and palette!=other:
            continue
        kind = store_kind(o.title,o.category)
        other_kind = store_kind(title,'')
        if kind and other_kind and kind!=other_kind:
            continue
        size = M.clean_size_token(it.get('size','')).upper().replace(',','.').removeprefix('EU ').strip()
        if size not in valid:
            continue
        cond = M.norm(it.get('condition','')).strip()
        if not cond:
            continue
        if re.search(r'\b(nie|not|uzywan\w*|used)\b',cond):
            continue
        if is_new_condition(cond):
            label = 'no_tag' if ('bez' in cond or 'without' in cond) else 'tag'
        elif 'bardzo dobr' in cond or 'very good' in cond:
            label = 'used'
        else:
            continue
        if 1 <= it['price'] < 10000:
            out[label,size].append(it['price'])
            seen.add(it['id'])
    chosen={}
    for (label,size),vals in out.items():
        if len(vals)<3:
            continue
        p=round(_quantile_price(vals,.25),2)
        if label not in chosen or p<chosen[label][0]:
            chosen[label]=[p,len(vals),size]
    return chosen


def economics(cost, target, reserve, quotes):
    comparable = [v[0] for k,v in quotes.items() if k in ('tag','no_tag') and v[1]>=3]
    ref = min(comparable) if comparable else None
    return dict(ref=ref, profit=round(ref*(1-reserve)-cost,2) if ref else None,
                needed=math.ceil((cost+target)/(1-reserve)-1e-8))


PREMIUM_BRANDS = {
    'Carhartt WIP', 'The North Face', 'Ralph Lauren', 'Patagonia', 'Salomon', 'Lacoste',
    'Tommy Hilfiger', 'Calvin Klein', "Levi's", 'Dickies', 'Hugo Boss', 'Diesel',
    'Napapijri', 'Helly Hansen', 'Stüssy', "Arc'teryx", 'Champion', 'Lyle & Scott',
    'Fred Perry', 'Gant', 'EA7', 'Timberland', 'Jordan',
}
HYPE_SUBLINE_RE = re.compile(
    r'\b(?:tech fleece|solo ?swoosh|club fleece|phoenix fleece|acg|nike sb|firebird|beckenbauer|'
    r'adicolor|originals|zne|z n e|terrex|reverse weave|premium|gore ?tex|chase|american script|'
    r'pierce|single knee|double knee|detroit|nuptse|drew peak|denali|better sweater|synchilla|'
    r'torrentshell|874|eisenhower|half ?zip|samba|gazelle|spezial|campus|dunk|air force|9060|2002r|xt ?6)\b'
)
BRAND_JEANS_STRIP_RE = re.compile(r'\b(?:(?:calvin klein|tommy|pepe|armani|trussardi|versace|hilfiger)\s+jeans|polo\s+ralph\s+lauren)\b')
QUARTER_ZIP_FLEECE_RE = re.compile(r'\b(?:quarter\s*zip|1/4\s*zip|half\s*zip|glacier|polar|fleece)\b')
REAL_JACKET_RE = re.compile(r'\b(?:kurtk\w*|plaszcz\w*|jacke\w*|jacket\w*|coat|parka|windbreaker|bomber|anorak|softshell|puchow\w*|down|puffer|shell)\b')
BOTTOMS_RE = re.compile(r'\b(?:spodn\w*|jogger\w*|pants?|hose\w*|trouser\w*|shorts?|szort\w*|spodenk\w*)\b')
SWEATER_VEST_RE = re.compile(r'\b(?:sweater\s*vest|bezrekaw\w*\s+dzianin\w*|kamizelk\w*\s+dzianin\w*)\b')
TRACK_TOP_RE = re.compile(r'\btrack ?tops?\b')
# Kolejnosc ma znaczenie: shorts przed pants, pants przed hoodie (zeby "Fleece Pant" nie wpadal jako bluza!),
# ale "Calvin Klein Jeans T-Shirt", "Polo Ralph Lauren Hoodie", "Track Top" i "Quarter-Zip Fleece" / "Sweater Vest" maja wlasne reguly.
GARMENT_RULES = (
    ('jacket', re.compile(r'\b(?:kurtk\w*|plaszcz\w*|jacke\w*|jacket\w*|coat|parka|windbreaker|bomber|anorak|softshell|kamizel\w*|bezrekaw\w*|gilet|vest|weste|puchow\w*)\b')),
    ('shorts', re.compile(r'\b(?:szort\w*|spodenk\w*|shorts?|bermud\w*)\b')),
    ('pants', re.compile(r'\b(?:spodn\w*|jogger\w*|jeans\w*|dresow\w*\s+spodn\w*|track ?pant\w*|tracksuit|hose\w*|trouser\w*|pants?|chinos?|cargo)\b')),
    ('tee', re.compile(r'\b(?:koszul\w*|t ?shirt\w*|tee|polo|bluzk\w*|top|tank|longsleeve|singlet|jersey|trikot)\b')),
    ('hoodie', re.compile(r'\b(?:bluz(?:a|y|e|ie|o)?|hood\w*|sweatshirt\w*|sweater\w*|polar\w*|fleece|swet\w*|pullover|crewneck|crew neck|cardigan|kardigan|track ?tops?)\b')),
)

# Biala lista konkretnych serii i modeli z realnymi przedzialami Vinted PL (low, mid, high, cel_zysku).
MODEL_WHITELIST = (
    ('Nike', 'Nike Tech Fleece', re.compile(r'\btech\s*fleece\b'), {
        'hoodie': (210, 275, 355, 70), 'pants': (185, 240, 305, 60),
        'jacket': (240, 315, 420, 80), 'shorts': (115, 155, 200, 45),
    }),
    ('Nike', 'Nike Solo Swoosh', re.compile(r'\bsolo\s*swoosh\b'), {
        'hoodie': (190, 245, 315, 65), 'pants': (175, 230, 295, 60),
        'jacket': (240, 310, 400, 75), 'tee': (85, 115, 155, 35),
    }),
    ('Nike', 'Nike ACG', re.compile(r'\b(?:acg|all conditions gear)\b'), {
        'jacket': (260, 360, 500, 90), 'hoodie': (195, 260, 340, 65),
        'pants': (185, 245, 325, 60), 'shorts': (105, 145, 190, 40), 'tee': (90, 125, 170, 35),
    }),
    ('Nike', 'Nike SB', re.compile(r'\bnike\s*sb\b|\bsb\s+(?:hood|fleece|jacket|pant|tee|crew|icon)'), {
        'hoodie': (155, 205, 275, 55), 'jacket': (210, 285, 385, 75),
        'pants': (145, 195, 255, 55), 'tee': (75, 105, 145, 30), 'shoe': (250, 340, 450, 95),
    }),
    ('Nike', 'Nike Club Fleece', re.compile(r'\b(?:club\s*fleece|sportswear\s*club|phoenix\s*fleece)\b'), {
        'hoodie': (130, 170, 220, 50), 'pants': (120, 160, 205, 50), 'shorts': (75, 100, 130, 30),
    }),
    ('Nike', 'Nike Sportswear / Dri-FIT', re.compile(r'\b(?:nsw|sportswear|futura|repeat|therma\s*fit|dri\s*fit\s*(?:academy|strike|park|standard|challenger))\b'), {
        'hoodie': (120, 160, 210, 45), 'pants': (110, 150, 195, 45),
        'jacket': (170, 235, 315, 65), 'shorts': (60, 85, 115, 30), 'tee': (55, 78, 110, 25),
    }),
    ('Nike', 'Nike Hype Sneakers', re.compile(r'\b(?:dunk|air\s*force\s*1|af1|air\s*max\s*(?:90|95|97|1|plus|tn)|p[\s-]*6000|vomero)\b'), {
        'shoe': (270, 360, 470, 100),
    }),
    ('Jordan', 'Jordan Essentials / Flight', re.compile(r'\b(?:flight|essentials?|brooklyn|fleece|retro|jumpman|chicago|varsity|sport|mvp)\b'), {
        'hoodie': (165, 220, 290, 55), 'pants': (145, 195, 255, 50),
        'jacket': (230, 310, 420, 75), 'tee': (75, 105, 140, 30), 'shoe': (290, 390, 520, 110),
    }),
    ('adidas', 'adidas Firebird / Beckenbauer', re.compile(r'\b(?:firebird|beckenbauer|sst\s*track)\b'), {
        'hoodie': (165, 220, 285, 55), 'jacket': (175, 230, 300, 60), 'pants': (155, 205, 265, 55),
    }),
    ('adidas', 'adidas Z.N.E.', re.compile(r'\b(?:zne|z n e)\b'), {
        'hoodie': (160, 215, 280, 55), 'pants': (140, 185, 240, 50), 'jacket': (185, 245, 320, 65),
    }),
    ('adidas', 'adidas Terrex', re.compile(r'\bterrex\b'), {
        'jacket': (230, 315, 430, 80), 'hoodie': (165, 220, 290, 55),
        'pants': (165, 225, 295, 60), 'shoe': (230, 310, 420, 90),
    }),
    ('adidas', 'adidas Originals / Adicolor', re.compile(r'\b(?:adicolor|originals|trefoil)\b'), {
        'hoodie': (145, 195, 255, 50), 'pants': (135, 180, 235, 50),
        'jacket': (190, 255, 340, 65), 'tee': (65, 90, 125, 30), 'shorts': (75, 105, 140, 30),
    }),
    ('adidas', 'adidas 3-Stripes / Tiro / All SZN', re.compile(r'\b(?:3\s*stripes|3s\b|all\s*szn|future\s*icons|tiro\s*(?:23|24|25|26)|entrada\s*(?:22|24|26)|condivo|essentials)\b'), {
        'hoodie': (120, 160, 210, 45), 'pants': (110, 150, 195, 45),
        'jacket': (165, 225, 300, 60), 'shorts': (55, 80, 110, 25), 'tee': (50, 72, 100, 25),
    }),
    ('adidas', 'adidas Classics Sneakers', re.compile(r'\b(?:samba|gazelle|spezial|handball\s*(?:top|pro)|campus\s*00s|sl\s*72)\b'), {
        'shoe': (260, 340, 440, 95),
    }),
    ('Carhartt WIP', 'Carhartt WIP Chase / Script', re.compile(r'\b(?:chase|american\s*script|vista|nelson|hooded\s*sweat)\b'), {
        'hoodie': (195, 260, 340, 70), 'tee': (95, 130, 175, 40),
        'pants': (175, 230, 300, 60), 'shorts': (115, 155, 205, 45),
    }),
    ('Carhartt WIP', 'Carhartt WIP Detroit / Active', re.compile(r'\b(?:detroit|active\s*jacket|nimbus|michigan|chore|santa\s*fe)\b'), {
        'jacket': (320, 440, 600, 110),
    }),
    ('Carhartt WIP', 'Carhartt WIP Work Pants', re.compile(r'\b(?:pierce|single\s*knee|double\s*knee|rebel|simple\s*pant|newel|brandon|aviation|cargo)\b'), {
        'pants': (175, 235, 310, 65),
    }),
    ('The North Face', 'TNF Nuptse / Mountain / Gore-Tex', re.compile(r'\b(?:nuptse|himalayan|mountain\s*jacket|gore\s*tex|1996|denali|mcmurdo)\b'), {
        'jacket': (380, 520, 720, 130), 'hoodie': (210, 280, 360, 70),
    }),
    ('The North Face', 'TNF Drew Peak / Quest', re.compile(r'\b(?:drew\s*peak|quest|box\s*nse|fine\s*hoodie|standard|glacier)\b'), {
        'hoodie': (175, 230, 295, 60), 'jacket': (230, 310, 410, 75), 'tee': (80, 110, 145, 35),
    }),
    ('Ralph Lauren', 'Ralph Lauren Knit / Polo', re.compile(r'\b(?:half\s*zip|cable|knit|sweter|sweater|hoodie|polo|oxford)\b'), {
        'hoodie': (210, 285, 380, 75), 'tee': (130, 180, 240, 50), 'jacket': (280, 390, 540, 100),
    }),
    ('Patagonia', 'Patagonia Classics', re.compile(r'\b(?:better\s*sweater|synchilla|torrentshell|retro\s*x|p\s*6|baggies)\b'), {
        'jacket': (290, 395, 530, 100), 'hoodie': (210, 280, 365, 70),
        'tee': (95, 130, 175, 40), 'shorts': (115, 155, 205, 45),
    }),
    ('Dickies', 'Dickies 874 / Eisenhower', re.compile(r'\b(?:874|873|eisenhower|oakport|mapleton|double\s*knee|carpenter)\b'), {
        'pants': (135, 180, 235, 50), 'jacket': (195, 265, 350, 70), 'hoodie': (135, 180, 235, 50),
    }),
    ('Salomon', 'Salomon Sportstyle', re.compile(r'\b(?:xt\s*6|xt\s*4|acs\s*pro|speedcross|xa\s*pro)\b'), {
        'shoe': (320, 430, 560, 110),
    }),
    ('New Balance', 'New Balance Hype', re.compile(r'\b(?:9060|2002r|1906r|530|550|990(?:v6)?|991|992|993)\b'), {
        'shoe': (270, 355, 460, 95),
    }),
    ('Asics', 'Asics Sportstyle Hype', re.compile(r'\b(?:gel\s*kayano\s*14|kayano\s*14|gel\s*nyc|gt\s*2160|gel\s*1130)\b'), {
        'shoe': (290, 390, 520, 100),
    }),
)

NEUTRAL_COLOR_RE = re.compile(
    r'\b(?:black|schwarz|czarn\w*|noir|nero|grey|gray|grau|szar\w*|heather|charcoal|anthracite|'
    r'navy|granat\w*|dark\s*blue|dunkelblau|white|weiss|bial\w*|cream|ecru|off\s*white|ivory|sail|'
    r'beige|bezow\w*|sand|khaki|olive|oliwkow\w*|dark\s*green|forest|brown|brazow\w*|stone|ash)\b'
)
# Sprzet dla waskiej grupy: tanio kupisz, ale na Vinted czeka tygodniami.
SPORT_NICHE_RE = re.compile(
    r'\b(?:sedziow\w*|referee|schiedsrichter\w*|bramkar\w*|torwart\w*|goalkeeper|kolarsk\w*|cycling|radsport|rugby|'
    r'triathlon|kr[iy]kiet\w*|cricket|handball|volleyball|siatkar\w*|siatkowk\w*|zapasnicz\w*|wrestling|lacrosse|bokser\w*|boxing)\b'
)
WHITE_COLOR_RE = re.compile(r'\b(?:white|weiss|bial\w*|cloud\s*white|ivory|ecru)\b')
LOUD_COLOR_RE = re.compile(
    r'\b(?:neon|fluorescent|volt|lime|limonk\w*|orange|pomarancz\w*|impact\s*orange|solar|'
    r'yellow|zolt\w*|gelb|pink|rozow\w*|magenta|fuchsia|coral|turquoise|turkus\w*|violet|purple|fiolet\w*)\b'
)
SLIM_NICHE_RE = re.compile(
    r'\b(?:turtleneck|golf|mock\s*neck|slim\s*fit|tight\s*fit|bodycon|crop(?:ped)?\s*top|cropped|'
    r'seamless|ribbed|fitted|thermal|base\s*layer)\b'
)
CORE_LIQUID_APPAREL = {'M', 'L', 'XL', '38', '40', '42', '48', '50', '52', '54'}
SMALL_BORDER_APPAREL = {'S', '36', '46'}
CORE_LIQUID_PANTS = {'M', 'L', 'XL', '30', '31', '32', '33', '34', '36', 'W30', 'W31', 'W32', 'W33', 'W34', 'W36', '38', '40', '42'}
SMALL_BORDER_PANTS = {'S', '28', '29', 'W28', 'W29'}
CORE_LIQUID_SHOES = {'40', '40.5', '41', '41.5', '42', '42.5', '43', '43.5', '44', '44.5', '45'}
SMALL_BORDER_SHOES = {'38', '38.5', '39', '39.5', '45.5', '46'}


def size_tiers_for(garment):
    if garment == 'shoe':
        return CORE_LIQUID_SHOES, SMALL_BORDER_SHOES
    if garment == 'pants':
        return CORE_LIQUID_PANTS, SMALL_BORDER_PANTS
    return CORE_LIQUID_APPAREL, SMALL_BORDER_APPAREL


def match_whitelist(brand, title, garment):
    t = M.norm(title)
    for b, label, pat, bands in MODEL_WHITELIST:
        if b == brand and pat.search(t):
            return label, bands.get(garment)
    return '', None


def color_tier_of(title):
    t = M.norm(title)
    if LOUD_COLOR_RE.search(t) and not re.search(r'\b(?:black|czarn\w*|schwarz|navy|granat\w*)\b', t):
        return 'loud'
    if NEUTRAL_COLOR_RE.search(t):
        return 'neutral'
    return 'other'


TIER2_STREET_BRANDS = {
    'Carhartt WIP', 'The North Face', 'Ralph Lauren', 'Patagonia', 'Salomon', 'Asics',
    'Dickies', "Levi's", 'New Balance', 'Stüssy', "Arc'teryx", 'Lacoste',
    'Tommy Hilfiger', 'Calvin Klein',
}


def liquidity_profile(brand, title, garment, gender, sizes_list, cost, est_mid, age_h=None, is_rss=False, has_drop=False, is_local=False):
    """Ocenia jak szybko rzecz faktycznie zejdzie na Vinted PL (0-100) + ROI% + ocena A/B/C.
    Priorytet rynkowy: Nike, Jordan i adidas rotuja najszybciej; niszowe marki dostaja nizsza plynnosc."""
    t_norm = M.norm(title)
    hype_line, _ = match_whitelist(brand, title, garment)
    ctier = color_tier_of(title)
    sz = {str(s).upper().split('/')[0] for s in (sizes_list or []) if s}
    core_set, small_set = size_tiers_for(garment)
    core_hits = len(sz & core_set)
    small_hits = len(sz & small_set)
    only_extreme = bool(sz) and core_hits == 0 and small_hits == 0
    is_slim_niche = bool(SLIM_NICHE_RE.search(t_norm))
    white_pants = garment == 'pants' and bool(WHITE_COLOR_RE.search(t_norm))
    score = 38
    if brand in TOP_SPORT_BRANDS:
        score += 18
    elif brand in TIER2_STREET_BRANDS:
        score += 7
    else:
        score -= 8
    if hype_line:
        score += 16
    if white_pants:
        score -= 8
    elif ctier == 'neutral':
        score += 8
    elif ctier == 'loud' and not hype_line:
        score -= 18
    if is_slim_niche:
        score -= 15
    if SPORT_NICHE_RE.search(t_norm):
        score -= 16
    if core_hits >= 2:
        score += 15
    elif core_hits == 1:
        score += 9
    elif small_hits > 0:
        score += 2
    elif only_extreme:
        score -= 28
    elif not sz and not is_rss:
        score -= 10
    if garment in ('hoodie', 'jacket', 'pants', 'shoe'):
        score += 6
    elif garment in ('tee', 'shorts'):
        score -= 5
    if gender in ('m', 'u') and garment in ('hoodie', 'jacket', 'pants'):
        score += 7
    elif gender == 'w' and core_hits == 0 and not hype_line:
        score -= 5
    if has_drop:
        score += 9
    if age_h is not None:
        if age_h <= 6:
            score += 7
        elif age_h >= 168 and not has_drop:
            score -= 16
    score = max(0, min(98, int(round(score))))
    roi_pct = int(round(100.0 * est_mid / cost)) if cost and cost > 0 else 0
    stale = age_h is not None and age_h >= 240 and not has_drop
    hero = brand in TOP_SPORT_BRANDS
    if is_local:
        if hero and not only_extreme and not is_slim_niche and score >= 62 and est_mid >= 45 and roi_pct >= 45:
            grade = 'A'
        elif hero and not only_extreme and score >= 48 and est_mid >= 25:
            grade = 'B'
        else:
            grade = 'C'
    elif (not only_extreme and not stale and not is_slim_niche and score >= (62 if hero else 68) and
            ((est_mid >= (42 if hero else 52) and roi_pct >= (35 if hero else 45)) or (est_mid >= 32 and roi_pct >= 65 and hype_line) or (is_rss and est_mid >= 30))):
        grade = 'A'
    elif not only_extreme and score >= (48 if hero else 54) and (est_mid >= (30 if hero else 38) or (est_mid >= 22 and roi_pct >= 50)):
        grade = 'B'
    else:
        grade = 'C'
    return dict(hype_line=hype_line, color_tier=ctier, liquidity=score, roi_pct=roi_pct, buy_grade=grade)


# Orientacyjne przedzialy Vinted PL (low, mid, high, realny_cel_zysku) skalibrowane z data/vinted_prices.json.
VINTED_BANDS = {
    ('tee', False): (40, 58, 80, 25),
    ('tee', True): (70, 100, 145, 35),
    ('shorts', False): (45, 70, 95, 25),
    ('shorts', True): (80, 115, 160, 40),
    ('pants', False): (90, 125, 165, 50),
    ('pants', True): (135, 185, 250, 50),
    ('hoodie', False): (95, 135, 175, 50),
    ('hoodie', True): (150, 205, 280, 50),
    ('jacket', False): (145, 210, 290, 70),
    ('jacket', True): (220, 310, 450, 70),
    ('shoe', False): (145, 195, 260, 80),
    ('shoe', True): (200, 280, 390, 80),
    ('other', False): (55, 80, 115, 30),
    ('other', True): (90, 130, 185, 45),
}


def garment_of(title, ptype='', category='apparel'):
    if category == 'footwear':
        return 'shoe'
    t_title = BRAND_JEANS_STRIP_RE.sub(' ', M.norm(title))
    if SWEATER_VEST_RE.search(t_title):
        return 'hoodie'
    if re.search(r'\b(?:windbreaker|track|shell|rain|fleece)\s+(?:pants?|trouser\w*|spodn\w*|jogger\w*|hose\w*)\b', t_title):
        return 'pants'
    if TRACK_TOP_RE.search(t_title) and not BOTTOMS_RE.search(t_title) and not REAL_JACKET_RE.search(t_title):
        return 'hoodie'
    if (re.search(r'\b(?:quarter\s*zip|1/4\s*zip|half\s*zip|glacier)\b', t_title) and not BOTTOMS_RE.search(t_title)
            and not re.search(r'\b(?:windbreaker|kurtk\w*|anorak)\b', t_title)):
        return 'hoodie'
    if QUARTER_ZIP_FLEECE_RE.search(t_title) and not REAL_JACKET_RE.search(t_title) and not BOTTOMS_RE.search(t_title):
        return 'hoodie'
    t = t_title + ' ' + BRAND_JEANS_STRIP_RE.sub(' ', M.norm(ptype))
    for kind, pat in GARMENT_RULES:
        if pat.search(t):
            return kind
    return 'other'


TOP_SPORT_BRANDS = {'Nike', 'Jordan', 'adidas'}
VINTED_BANDS_TOP_SPORT = {
    'tee': (50, 72, 105, 25),
    'shorts': (55, 82, 115, 30),
    'pants': (105, 145, 195, 50),
    'hoodie': (115, 160, 215, 50),
    'jacket': (165, 240, 340, 70),
    'shoe': (165, 225, 310, 80),
    'other': (65, 95, 135, 35),
}


# Ile realnie da sie dostac za nowa rzecz wzgledem jej ceny katalogowej (low, mid, high).
# Skalibrowane na ofertach z pewna wycena Lens: najtanszy inny sklep to srednio 0,66 ceny katalogowej.
GUESS_CAP = (0.42, 0.55, 0.68)


def market_realism(garment, brand, title, price, fee, free_threshold, shipping_unknown, reserve=0.1, original=None, split=4):
    """Szacunek odsprzedazy z widelek dla rodzaju ubrania (pojedynczo i w paczce 4 szt.).
    To tylko przypuszczenie: cena katalogowa moze je obnizyc, nigdy podniesc."""
    wl_label, wl_band = match_whitelist(brand, title, garment)
    hype = bool(wl_label or HYPE_SUBLINE_RE.search(M.norm(title)))
    premium = brand in PREMIUM_BRANDS or hype
    if wl_band:
        low, mid, high, cat_goal = wl_band
    elif brand in TOP_SPORT_BRANDS and not hype and brand != 'Jordan':
        low, mid, high, cat_goal = VINTED_BANDS_TOP_SPORT.get(garment, VINTED_BANDS[('other', False)])
    else:
        low, mid, high, cat_goal = VINTED_BANDS.get((garment, premium), VINTED_BANDS[('other', False)])
    if original and original > price * 1.05:
        low, mid, high = (min(band, round(original * share)) for band, share in zip((low, mid, high), GUESS_CAP))
    if shipping_unknown:
        basket_fee = 0.0
    elif free_threshold and price * split >= free_threshold:
        basket_fee = 0.0
    else:
        basket_fee = round(fee / split, 2)
    basket_cost = round(price + basket_fee, 2)
    est_mid = round(mid * (1 - reserve) - basket_cost, 2)
    est_high = round(high * (1 - reserve) - basket_cost, 2)
    if est_mid >= 50:
        verdict = 'hit50'
    elif est_mid >= 20:
        verdict = 'basket'
    else:
        verdict = 'tight'
    return dict(garment=garment, cat_goal=cat_goal, band=[low, mid, high],
                basket_fee=basket_fee, basket_cost=basket_cost,
                est_mid=est_mid, est_high=est_high, verdict=verdict)


def lookup(db, candidates, budget, now, interval=1.5):
    """Jedno wspólne wyszukanie stanu i rozmiaru. Bez ponawiania po odmowie."""
    blocked = db.execute("SELECT 1 FROM limits WHERE domain='vinted.pl' AND until>?",(now,)).fetchone()
    stats = {'queries':0,'blocked':int(bool(blocked)),'priced':0}
    last = 0
    for o,d in candidates:
        if not d['sku'] or not sizes(o):
            continue
        key = search(o)
        row = db.execute('SELECT stamp,payload FROM quotes WHERE ref=?',(key,)).fetchone()
        if (not row or now-row[0]>DAY) and not blocked and stats['queries']<budget:
            time.sleep(max(0,interval-(time.monotonic()-last)))
            status,body = fetch(vinted_search_url(key,False),timeout=10,retries=0,use_cache=False)
            last=time.monotonic()
            stats['queries']+=1
            if is_blocked(status):
                blocked=True
                stats['blocked']=1
                with db:
                    db.execute("INSERT OR REPLACE INTO limits VALUES('vinted.pl',?)",(now+12*3600,))
            elif status==200:
                listings=parse_catalog_items(body)
                if listings:
                    row=(now,json.dumps(listings,ensure_ascii=False))
                    with db:
                        db.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?)',(key,*row))
        if row and now-row[0] <= 2*DAY:
            d['quotes'] = groups(o,json.loads(row[1]))
            if d['quotes']:
                d['quote_at']=row[0]
                stats['priced']+=1
    return stats


def google_lookup(db, candidates, now, max_daily=90):
    """Opcjonalna darmowa weryfikacja cen przez Google Custom Search API (100/dzień).
    Działa tylko po ustawieniu zmiennych GOOGLE_CSE_KEY i GOOGLE_CSE_CX. Cache 7 dni."""
    import os
    from urllib.parse import urlencode
    key, cx = os.environ.get('GOOGLE_CSE_KEY','').strip(), os.environ.get('GOOGLE_CSE_CX','').strip()
    if not key or not cx:
        return 0
    day_key = 'gcse_' + time.strftime('%Y%m%d', time.gmtime(now))
    row = db.execute('SELECT v FROM meta WHERE k=?', (day_key,)).fetchone()
    used = int(row[0]) if row else 0
    hits = 0
    for o, d in candidates:
        if used >= max_daily or not d.get('sku') or d.get('market'):
            continue
        q = search(o)
        cache_k = 'gcse:' + q
        cached = db.execute('SELECT stamp,payload FROM quotes WHERE ref=?', (cache_k,)).fetchone()
        if cached and now - cached[0] <= 7 * DAY:
            vals = json.loads(cached[1])
        else:
            url = 'https://www.googleapis.com/customsearch/v1?' + urlencode(dict(key=key, cx=cx, q=q + ' cena', num=5, gl='pl', hl='pl'))
            st, body = fetch(url, timeout=8, retries=0, use_cache=False)
            used += 1
            with db:
                db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (day_key, str(used)))
            if st != 200:
                if st in (403, 429):
                    break
                continue
            vals = []
            try:
                items = json.loads(body).get('items') or []
            except ValueError:
                items = []
            sku_norm = re.sub(r'[-_ ]', '', d['sku']).upper()
            for it in items:
                blob = (it.get('title','') + ' ' + it.get('snippet',''))
                if d['brand'].lower() not in blob.lower() or sku_norm not in re.sub(r'[-_ ]', '', blob).upper():
                    continue
                for m in re.findall(r'(\d{2,4}[.,]\d{2})\s*(?:zł|PLN)', blob):
                    p = float(m.replace(',', '.'))
                    if 15 <= p < 5000:
                        vals.append(p)
            with db:
                db.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?)', (cache_k, now, json.dumps(vals)))
        if len(vals) >= 2:
            vals.sort()
            d['market'] = round(vals[len(vals)//2], 2)
            d['competitors'] = max(d.get('competitors', 0), len(vals))
            hits += 1
    return hits
