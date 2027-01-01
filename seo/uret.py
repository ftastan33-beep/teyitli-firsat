#!/usr/bin/env python3
"""Düşero SEO üreticisi.

veri.json'dan Google'ın JavaScript çalıştırmadan okuyabileceği statik sayfalar üretir:
  /indirimler/                      tüm kategori ve mağazaların merkezi (sayfalı: /indirimler/2/ …)
  /indirimler/<kategori-veya-magaza>/   (sayfalı: …/2/, …/3/ … en fazla SAYFA_EN_FAZLA sayfa)
  /kacirilmaz-firsatlar/  /cok-satanlar/
  /kuponlar/                        yalnızca verideki gerçek kupon kodlarından
  /indirim-kodu/<magaza>/           ana sayfanın kopyası: kupon penceresi o mağaza seçili açılır (eski /kuponlar/<magaza>/)
  /hakkinda/                        Düşero nedir, nasıl çalışır?
  sitemap.xml  robots.txt  <indexnow-anahtarı>.txt
Ayrıca index.html ve yasal.html'e canonical, Open Graph ve yapılandırılmış veri ekler
(işaretli bloklar her çalışmada yeniden yazılır; site tasarımı güncellense de kaybolmaz).

Ürün kartları programın sunucuda yazdığı ürün sayfalarına (/u/<ad>-<kimlik>) bağlanır; adres programdaki
yayin.urun_sayfa_yolu ile birebir aynı kuralla hesaplanır (kasim-firsatlari/tests/test_seo.py iki tarafı karşılaştırır).
İndirim ölçüsü ve sıralama sitedeki app.js ile aynıdır (dusus / olcum / kacMi / siralayici).

Yalnızca Python standart kütüphanesi kullanır. Kullanım: python3 seo/uret.py [site_dizini] [--gerekirse]
GitHub Actions'ta saatte bir çalışır; site_dizini verilirse (önizleme) o klasöre yazar.
"""
import hashlib
import html
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

SITE = "https://dusero.com"
AD = "Düşero"
SLOGAN = "Acele etme, düşer o"
TELEGRAM = "https://t.me/dusero_tr"
KAPAK = f"{SITE}/paylasim.jpg"
# Liste sayfalarındaki sayaç (site kökündeki sayac.js; program deposunda site/sayac.js). Adres ana sayfadaki
# <meta name="sayac-adresi"> ve yayin.py SAYAC_ADRESI ile aynıdır. Boş bırakılırsa liste sayfalarına sayaç konmaz.
SAYAC_ADRESI = "https://api.dusero.com"
SAYAC_SURUM = "1"
TR = timezone(timedelta(hours=3))
_ARG = [a for a in sys.argv[1:] if not a.startswith("--")]
KOK = os.path.abspath(_ARG[0] if _ARG else os.path.join(os.path.dirname(__file__), ".."))
SEO_DIZIN = os.path.dirname(os.path.abspath(__file__))
SAYFA_URUN = 60          # bir sayfada gösterilecek ürün sayısı
SAYFA_EN_FAZLA = 10      # bir liste en fazla bu kadar sayfaya bölünür (10 × 60 = 600 ürün)
MAGAZA_ESIK = 10         # bu sayıdan az ürünü olan mağazaya ayrı sayfa açılmaz (yayin.py de bu eşiği kullanır)
ONE_CIKAN = 40           # ana sayfadaki "Bugünün öne çıkan indirimleri" listesindeki ürün sayısı
INDEXNOW_EN_FAZLA = 500  # (iş akışında) bir yayında IndexNow'a bildirilecek en fazla adres
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
         "Eylül", "Ekim", "Kasım", "Aralık"]
# Bu klasörlerin altındaki sayfaları yalnızca bu betik üretir; artık üretilmeyen sayfalar silinir
YONETILEN = ("indirimler", "kacirilmaz-firsatlar", "cok-satanlar", "kuponlar", "hakkinda", "fiyat-karsilastirma", "kampanyalar",
             "rapor", "marka", "aktuel", "indirim-kodu")

# Kategoriye özgü kısa tanıtımlar (Google'ın sayfayı ayırt etmesi için her sayfada farklı metin)
KAT_METIN = {
    "elektronik": "Akıllı telefon, televizyon, kulaklık, akıllı saat ve diğer elektronik ürünlerde fiyatı gerçekten düşenler.",
    "bilgisayar": "Dizüstü bilgisayar, monitör, ekran kartı, SSD, oyun konsolu ve aksesuarlarda gerçek fiyat düşüşleri.",
    "beyaz": "Buzdolabı, çamaşır ve bulaşık makinesi, süpürge, airfryer ve küçük ev aletlerinde gerçek indirimler.",
    "kozmetik": "Parfüm, cilt bakımı, makyaj, saç bakımı ve tıraş ürünlerinde fiyatı gerçekten düşenler.",
    "giyim": "Mont, sweatshirt, pantolon, elbise ve diğer giyim ürünlerinde fiyatı gerçekten düşenler.",
    "gida": "Kahve, çay, atıştırmalık, temel gıda ve içeceklerde fiyatı gerçekten düşenler.",
    "ev": "Mutfak gereçleri, tencere ve tava setleri, ev tekstili, dekorasyon ve mobilyada gerçek indirimler.",
    "bebek": "Bebek bezi, mama, bebek bakım ürünleri ve oyuncaklarda fiyatı gerçekten düşenler.",
    "evcil": "Kedi ve köpek maması, kum ve evcil hayvan ürünlerinde gerçek fiyat düşüşleri.",
    "temizlik": "Deterjan, yumuşatıcı, tuvalet kâğıdı, kâğıt havlu ve temizlik ürünlerinde gerçek indirimler.",
    "yapi": "Matkap, el aletleri, bahçe ürünleri ve yapı market ürünlerinde fiyatı gerçekten düşenler.",
    "oto": "Oto aksesuar, lastik, bakım ürünleri, motosiklet ve elektrikli scooterlarda gerçek indirimler.",
    "spor": "Spor ekipmanı, kamp ve outdoor ürünlerinde fiyatı gerçekten düşenler.",
}
ATLANAN_KATEGORI = {"diger"}

# Sitedeki (app.js / yayin.py) gerçek kural; sayfalardaki tüm açıklamalar bu metinlerden gelir
KURAL_KISA = ("İndirim oranı mağazanın üstü çizili fiyatından değil, kendi fiyat kayıtlarımızdan hesaplanır: indirimden önceki "
              "30 günün en düşük fiyatı ile ürünün olağan fiyatından hangisi düşükse ona göre.")
KURAL_UZUN = (
    "Her ürünün fiyatı ve stoğu mağaza sayfasından (bazı çok satanlarda mağazanın çok satanlar listesinden) okunur. "
    + KURAL_KISA +
    " İlk ve son fiyat kaydı arasında en az 7 gün olmayan ya da kayıtları en az 3 farklı güne yayılmayan üründe oran "
    "ve olağan fiyat gösterilmez; ürün “Yeni takipte” görünür. Bu ölçüye göre %10 ve üzeri düşenler "
    "“Kaçırılmaz”, dönemin en düşük fiyatına inip daha az düşenler “Gerçek indirim”, %5–9 "
    "düşenler “İyi fiyat” olarak işaretlenir. Önce fiyatı artırılıp sonra “indirim” diye sunulan "
    "ürünler bu etiketleri almaz. Fiyatlar mağazalarca anlık değişebilir; satın almadan önce mağazadaki son fiyatı "
    "kontrol edin.")
ORTAKLIK = (f"{AD} bağımsız bir fiyat takip sitesidir; satış yapmaz. Sitedeki bazı bağlantılar satış ortaklığı (reklam) "
            f"bağlantısıdır; bu bağlantılardan alışveriş yaptığınızda {AD} komisyon kazanabilir, ödediğiniz fiyat değişmez.")


# ---------- ayarlar ----------
AYAR_VARSAYILAN = {"google_dogrulama": "", "bing_dogrulama": "", "yandex_dogrulama": "",
                   "indexnow_anahtar": "", "urun_sayfasi_linki": True, "sayfa_en_fazla": 10}


def ayar_oku():
    a = dict(AYAR_VARSAYILAN)
    try:
        with open(os.path.join(SEO_DIZIN, "ayar.json"), encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            a.update({k: v for k, v in d.items() if k in AYAR_VARSAYILAN})
    except (OSError, ValueError):
        pass
    return a


AYAR = ayar_oku()


# ---------- yardımcılar ----------
def e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def kucuk(s):
    return (s or "").replace("I", "ı").replace("İ", "i").lower()


def slug(s):
    """Kategori/mağaza sayfası adresi. yayin.py'deki seo_slug ile birebir aynı olmalı (ürün sayfasındaki sayfa yolu)."""
    s = kucuk(s)
    for a, b in (("ç", "c"), ("ğ", "g"), ("ı", "i"), ("ö", "o"), ("ş", "s"), ("ü", "u"), ("â", "a"), ("î", "i"), ("û", "u")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "diger"


# Ürün sayfası adresi: yayin.py'deki _TR_HARF / urun_kisa_ad / urun_sayfa_yolu ile birebir aynı
_TR_HARF = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u",
                          "Ç": "c", "Ğ": "g", "I": "i", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u"})


def urun_kisa_ad(baslik):
    s = (baslik or "").translate(_TR_HARF).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > 70:
        s = s[:71].rsplit("-", 1)[0]
    return s or "urun"


def urun_yolu(u):
    """Ürünün sitedeki sayfası (/u/<ad>-<kimlik>); ayarda kapatılmışsa ana sayfadaki ayrıntı penceresi."""
    if not AYAR.get("urun_sayfasi_linki", True) or not u.get("id"):
        return f"/#u-{u.get('id') or ''}"
    return f"/u/{urun_kisa_ad(u.get('baslik'))}-{u['id']}"


def buyuk_bas(k):
    if not k:
        return k
    ilk = {"i": "İ", "ı": "I"}.get(k[0], k[0].upper())
    return ilk + k[1:]


def baslik_hali(s):
    return " ".join(w if (w.isupper() or w == "&" or not w[0].isalpha()) else buyuk_bas(w) for w in (s or "").split())


def de_eki(ad):
    """Mağaza adına bulunma eki (yayin._de ile aynı): Trendyol'da, n11'de, Amazon'da."""
    ad = (ad or "").strip()
    son = ad[-1:].lower()
    if son.isdigit():
        kalin, sert = son in "069", son in "345"
    else:
        unluler = [c for c in ad.lower().replace("I", "ı") if c in "aıoueiöü"]
        kalin, sert = bool(unluler) and unluler[-1] in "aıou", son in "fstkçşhp"
    return f"{ad}'{'t' if sert else 'd'}{'a' if kalin else 'e'}"


def tl(x):
    if x is None:
        return ""
    if abs(x - round(x)) < 0.005:
        return f"{int(round(x)):,}".replace(",", ".") + " TL"
    t = f"{x:,.2f}"
    return t.replace(",", "X").replace(".", ",").replace("X", ".") + " TL"


def tarih_yazi(ts):
    d = datetime.fromtimestamp(ts, TR)
    return f"{d.day} {AYLAR[d.month - 1]} {d.year} {d:%H:%M}"


def gun_yazi(ts):
    d = datetime.fromtimestamp(ts, TR)
    return f"{d.day} {AYLAR[d.month - 1]}"


def iso(ts):
    return datetime.fromtimestamp(ts, TR).isoformat(timespec="seconds")


def kisalt(metin, n):
    """Kelime ortasında kesmeden en fazla n karakter."""
    metin = " ".join(str(metin or "").split())
    if len(metin) <= n:
        return metin
    k = metin[:n + 1].rsplit(" ", 1)[0].rstrip(" ,;:-–·")
    return k or metin[:n]


def ld_json(veri):
    """<script type=application/ld+json> içine güvenle konacak JSON (</script> kaçışı)."""
    return json.dumps(veri, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def aciklama_sec(bas, adet, dusen, en_oran, en_fazla=150):
    """Liste sayfası açıklaması: verideki sayılardan, en fazla en_fazla karakter (cümle ortasında kesmeden)."""
    sayi = f"{adet} ürün takipte" + (f", {dusen} üründe gerçek fiyat düşüşü" if dusen else "")
    eb = f", en büyük düşüş %{en_oran}" if en_oran > 0 else ""
    return ilk_uygun([f"{bas}: {sayi}{eb}. İndirim, ürünün fiyat geçmişine göre ölçülür.",
                      f"{bas}: {sayi}{eb}. İndirim fiyat geçmişine göre.",
                      f"{bas}: {sayi}{eb}.", f"{bas}: {adet} ürün takipte."], en_fazla)


def ilk_uygun(adaylar, en_fazla):
    for a in adaylar:
        if len(a) <= en_fazla:
            return a
    return adaylar[-1]


# ---------- indirim ölçüsü (site/app.js ile aynı) ----------
GUN = 86400
DUSUS_EN_AZ = 10       # app.js DUSUS_EN_AZ: "Kaçırılmaz" için en az %10 Düşero ölçümü
KARAR_SIRA = {"dip": 0, "iyi": 1, "sisirilmis": 3}


def olcum(u):
    """app.js olcum(): Düşero'nun kendi ölçtüğü indirim (yayin.gercek_indirim kararı)."""
    g = u.get("gercek") if isinstance(u.get("gercek"), dict) else {}
    if u.get("karar") == "sisirilmis" or g.get("d") != "gercek" or g.get("k") not in ("gecmis", "piyasa"):
        return None
    try:
        o, r = int(round(float(g.get("o") or 0))), float(g.get("r") or 0)
    except (TypeError, ValueError):
        return None
    if o <= 0 or not r > u["fiyat"]:
        return None
    return {"oran": o, "tl": r - u["fiyat"], "ref": r}


def dusus(u):
    """app.js dusus(): kartta gösterilen düşüş (geçmişe göre normal fiyat ya da Düşero ölçümü)."""
    if u.get("karar") == "sisirilmis":
        return None
    gy, nr = u.get("gercek_yuzde") or 0, u.get("ref") or u.get("normal") or 0    # ref: 4.72 indirim ölçüsü
    if u.get("karar") in ("dip", "iyi") and gy > 0 and nr > u["fiyat"]:
        return {"oran": int(gy), "tl": nr - u["fiyat"], "ref": nr}
    return olcum(u)


def normallestir(u, an):
    """Ürüne bir kez hesaplanan ölçüleri ekler (_g: düşüş, _kac: Kaçırılmaz mı)."""
    g = dusus(u)
    u["_g"] = g
    o = olcum(u)
    u["_kac"] = bool(o and o["oran"] >= DUSUS_EN_AZ and (u.get("kac") or an - (u.get("ilk") or 0) <= GUN))


def indirim(u):
    return u.get("_g")


def oran(u):
    """app.js indirimOrani()."""
    i = indirim(u)
    return i["oran"] if i else max(0, int(u.get("gercek_yuzde") or 0))


def sirala(ls):
    """app.js siralayici() "Önerilen" sırası: Kaçırılmazlar, ölçülen düşüşü olanlar, karar, gerçek oran, yeni olan."""
    def anahtar(u):
        gy = u.get("gercek_yuzde")
        return (-int(bool(u.get("_kac"))), -int(bool(oran(u))), KARAR_SIRA.get(u.get("karar"), 2),
                -(gy if gy is not None else -1000), -(u.get("yuzde") or 0), -(u.get("ilk") or 0))
    return sorted(ls, key=anahtar)


def kac_sirala(ls):
    """app.js kacSiralayici(): oran, TL farkı, yeni olan."""
    def anahtar(u):
        o = olcum(u)
        return (-(o["oran"] if o else 0), -(o["tl"] if o else 0), -(u.get("ilk") or 0))
    return sorted(ls, key=anahtar)


ETIKET = {
    "dip": ("Gerçek indirim", "k-dip"),
    "iyi": ("İyi fiyat", "k-iyi"),
}


# ---------- sayfa parçaları ----------
def kart(u):
    i = indirim(u)
    resim = u.get("resim")
    gorsel = (f'<img src="{e(resim)}" alt="{e(u["baslik"])}" loading="lazy" decoding="async" referrerpolicy="no-referrer">'
              if resim else "")
    rozet = f'<span class="oran-rozet">%{i["oran"]}</span>' if i and i["oran"] > 0 else ""
    eski = f'<s class="eski">{tl(i["ref"])}</s>' if i else ""
    etk = ""
    if u.get("_kac"):
        etk = '<span class="etk k-kac">Kaçırılmaz</span>'
    elif u.get("karar") in ETIKET:
        ad, sinif = ETIKET[u["karar"]]
        etk = f'<span class="etk {sinif}">{ad}</span>'
    not_ = ""
    if u.get("dip"):
        not_ = f'<span class="kosul">{e(u["dip"])}</span>'
    elif u.get("cok"):
        c = u["cok"]
        not_ = f'<span class="cok">{e(c.get("m"))} {e(c.get("k"))} kategorisinde {e(c.get("s"))}. en çok satan</span>'
    return (
        '<article class="kart">'
        f'<a class="kart-link" href="{e(urun_yolu(u))}">'
        f'<div class="gorsel{"" if resim else " yok"}">{rozet}{gorsel}</div>'
        '<div class="govde">'
        f'<span class="magaza">{e(u.get("magaza_ad"))}</span>'
        f'<h3 class="baslik">{e(u["baslik"])}</h3>'
        f'{eski}<span class="fiyat-satir"><span class="fiyat">{tl(u.get("fiyat"))}</span></span>'
        f'{etk}{not_}'
        '</div></a></article>'
    )


EK_STIL = """<style>
.seo-yol{font-size:13px;color:var(--soluk);margin:14px 0 4px}.seo-yol a{color:inherit}
.seo-giris{max-width:760px;color:var(--gri-yazi);line-height:1.55;margin:6px 0 4px}
.seo-zaman{font-size:13px;color:var(--soluk);margin:0 0 14px}
.seo-linkler{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 18px;padding:0;list-style:none}
.seo-linkler a{display:inline-block;padding:7px 12px;border:1px solid var(--cizgi-koyu);border-radius:999px;background:var(--kart);color:var(--murekkep);text-decoration:none;font-size:14px;font-weight:600}
.seo-linkler a[aria-current]{background:var(--vurgu);border-color:var(--vurgu);color:#fff}
.seo-sayfalar{justify-content:center;margin:20px 0 6px}
.seo-blok{margin:26px 0 8px}.seo-blok h2{font-size:18px;margin:0 0 6px}.seo-blok h3{font-size:15.5px;margin:16px 0 4px}.seo-blok p{color:var(--gri-yazi);line-height:1.55;max-width:760px}
.seo-blok ul.seo-madde{color:var(--gri-yazi);line-height:1.55;max-width:760px;padding-left:20px}
.seo-tumu{margin:18px 0 6px;text-align:center}
.seo-kpn{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px;margin:6px 0 10px}
.seo-kpn .kpn-kod{user-select:all}.seo-kpn .kpn-not{margin:8px 0 0}
.kart .kosul,.kart .cok,.kart .etk{display:inline-block}
.seo-ust{margin:4px 0 18px}.seo-ust h2{margin-top:0}
.seo-urunler{list-style:none;margin:8px 0 14px;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));column-gap:22px}
.seo-urunler li{display:flex;align-items:baseline;gap:8px;min-width:0;padding:7px 0;border-bottom:1px solid var(--cizgi);font-size:14px}
.seo-urunler a{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--murekkep);text-decoration:none;font-weight:600}.seo-urunler a:hover{text-decoration:underline}
.seo-urunler b{white-space:nowrap}.seo-urunler span{white-space:nowrap;color:var(--soluk);font-size:12.5px}
.seo-urunler i{font-style:normal;font-weight:800;color:var(--vurgu-yazi);white-space:nowrap}
.seo-kupon-mini{list-style:none;margin:8px 0 6px;padding:0;display:flex;flex-wrap:wrap;gap:8px}
.seo-kupon-mini li{display:flex;align-items:center;gap:8px;padding:6px 10px;border:1.5px dashed var(--cizgi-koyu);border-radius:10px;background:var(--kart);font-size:13.5px}
.seo-kupon-mini .kpn-kod{height:auto;padding:0;border:0;background:none;font-weight:800;letter-spacing:.04em}
.seo-kupon-mini span{color:var(--soluk)}
.seo-ara{display:flex;gap:8px;max-width:560px;margin:8px 0 16px}
.seo-ara input{flex:1;min-width:0;height:44px;padding:0 14px;border:1px solid var(--cizgi-koyu);border-radius:12px;background:var(--kart);color:var(--murekkep);font:inherit}
.seo-takvim time{color:var(--gri-yazi)}.seo-takvim span{color:var(--soluk)}
@media (max-width:719px){body.seo-sayfa{padding-bottom:0}}
</style>"""


def link_listesi(sayfalar, aktif=None):
    li = []
    for s in sayfalar:
        cur = ' aria-current="page"' if s["yol"] == aktif else ""
        li.append(f'<li><a href="{s["yol"]}"{cur}>{e(s["kisa"])}</a></li>')
    return '<ul class="seo-linkler">' + "".join(li) + "</ul>"


def sayfa_yolu(yol, n):
    return yol if n <= 1 else f"{yol}{n}/"


def sayfa_gezinti(yol, n, toplam):
    """Sayfa numaraları (‹ Önceki · 1 2 3 · Sonraki ›); tek sayfada boş."""
    if toplam <= 1:
        return ""
    li = []
    if n > 1:
        li.append(f'<li><a href="{sayfa_yolu(yol, n - 1)}" rel="prev">‹ Önceki sayfa</a></li>')
    for k in range(1, toplam + 1):
        cur = ' aria-current="page"' if k == n else ""
        li.append(f'<li><a href="{sayfa_yolu(yol, k)}"{cur}>{k}</a></li>')
    if n < toplam:
        li.append(f'<li><a href="{sayfa_yolu(yol, n + 1)}" rel="next">Sonraki sayfa ›</a></li>')
    return '<nav aria-label="Sayfalar"><ul class="seo-linkler seo-sayfalar">' + "".join(li) + "</ul></nav>"


def sayfa_en_fazla():
    """Bir listenin en fazla sayfa sayısı (seo/ayar.json "sayfa_en_fazla"; 1–20, varsayılan SAYFA_EN_FAZLA)."""
    try:
        return max(1, min(20, int(AYAR.get("sayfa_en_fazla") or SAYFA_EN_FAZLA)))
    except (TypeError, ValueError):
        return SAYFA_EN_FAZLA


def sayfa_sayisi(s):
    if s.get("tek"):
        return 1
    return max(1, min(sayfa_en_fazla(), math.ceil(len(s.get("urunler") or []) / SAYFA_URUN)))


def sayac_etiketi():
    """Sayfanın sonuna konan sayaç betiği (çerezsiz; sayfa türünü adresten kendisi bulur)."""
    if not SAYAC_ADRESI:
        return ""
    return f'<script src="/sayac.js?v={SAYAC_SURUM}" defer data-s="{e(SAYAC_ADRESI)}"></script>\n'


# Ortak üst bant: ana sitenin başlığıyla aynı (logo + arama + bölümler) ve telefonda alt menü. Stil program deposundaki
# site/ustbant.css'te; ürün sayfaları (yayin.py ust_bant_html / UST_BANT_ALT_MENU) aynı HTML'i üretir, ikisi birebir tutulur.
UST_BANT_ALT_MENU = (
    '<nav class="ub-alt" aria-label="Alt menü">'
    '<a href="/"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 12 4l9 7v9h-6v-6H9v6H3z"/></svg>Ana sayfa</a>'
    '<a href="/indirimler/"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="7" height="7" rx="1.5"/>'
    '<rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/>'
    '<rect x="13" y="13" width="7" height="7" rx="1.5"/></svg>Kategoriler</a>'
    '<a href="/#kac"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-4-1-6 1-9z"/></svg>Kaçırılmaz</a>'
    '<a href="/#fav"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>Favoriler</a>'
    '</nav>\n')


def ust_bant_html():
    return (
        '<header class="ust ub"><div class="kap ub-ic">'
        f'<a class="ub-marka" href="/" aria-label="{AD} ana sayfa"><img src="/logo-koyu.png" width="661" height="240" alt="{AD}"></a>'
        '<nav class="ub-menu" aria-label="Bölümler"><a class="ub-dar" href="/">Tüm fırsatlar</a>'
        '<a class="ub-genis" href="/#kac">Kaçırılmazlar</a><a class="ub-genis" href="/#cok">En çok satanlar</a>'
        '<a class="ub-genis" href="/kampanyalar/">Kampanyalar</a></nav>'
        '<form class="ub-ara" action="/" method="get" role="search"><svg viewBox="0 0 24 24" aria-hidden="true">'
        '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>'
        '<label class="ub-sr" for="ub-q">Ürün ara</label>'
        '<input id="ub-q" name="q" type="search" placeholder="Ürün, marka ya da model ara" required maxlength="80" '
        'enterkeyhint="search" autocomplete="off"><button type="submit">Ara</button></form>'
        '</div></header>')


def cerceve(baslik, aciklama, url, govde, ld, v, tv, ek_head=""):
    """Tüm statik sayfaların ortak kabuğu (üst bant, alt bilgi, stil)."""
    tema = f'<link rel="stylesheet" href="/tema.css?v={e(tv)}">\n' if tv else ""
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(baslik)}</title>
<meta name="description" content="{e(aciklama)}">
<link rel="canonical" href="{url}">
<meta name="robots" content="index, follow, max-image-preview:large">
<meta name="theme-color" content="#14213d">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{AD}">
<meta property="og:locale" content="tr_TR">
<meta property="og:title" content="{e(baslik)}">
<meta property="og:description" content="{e(aciklama)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{KAPAK}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
{ek_head}<link rel="icon" href="/favicon.png" type="image/png">
<link rel="apple-touch-icon" href="/ikon-192.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="stylesheet" href="/stil.css?v={e(v)}">
{tema}{EK_STIL}
<link rel="stylesheet" href="/duzen.css?v={e(v)}">
<link rel="stylesheet" href="/ustbant.css?v={e(v)}">
<script src="/tema.js?v={e(v)}"></script>
<script type="application/ld+json">{ld_json(ld)}</script>
</head>
<body class="seo-sayfa ub-var">
{ust_bant_html()}
<main class="kap">
{govde}
</main>
<footer class="alt">
<div class="kap alt-ic">
<div><span class="marka-ad">{AD}</span>
<p>{e(ORTAKLIK)}</p></div>
<nav aria-label="Yasal" class="alt-menu"><a href="/hakkinda/">{AD} nedir?</a> <a href="/yasal.html">Yasal bilgiler</a> <a href="/yasal.html#kvkk">Kişisel veriler</a> <a href="/yasal.html#iletisim">İletişim</a></nav>
</div>
<p class="kap telif">© {datetime.now(TR).year} {AD}</p>
</footer>
{UST_BANT_ALT_MENU}{sayac_etiketi()}</body>
</html>
"""


def kirinti_html(kirinti, yol):
    return " › ".join(f'<a href="{y}">{e(ad)}</a>' if y != yol else e(ad) for ad, y in kirinti)


def kirinti_ld(kirinti):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": ad, "item": SITE + y}
                                for i, (ad, y) in enumerate(kirinti)]}


def alt_bloklar(tum_kat, tum_mag, aktif):
    return f"""<section class="seo-blok">
<h2>Kategoriye göre indirimler</h2>
{link_listesi(tum_kat, aktif)}
<h2>Mağazaya göre indirimler</h2>
{link_listesi(tum_mag, aktif)}
{("<h2>Markalara göre indirimler</h2>" + link_listesi(MARKA_LINKLER, aktif)) if MARKA_LINKLER else ""}
</section>
<section class="seo-blok">
<h2>{AD} indirimleri nasıl kontrol ediyor?</h2>
<p>{e(KURAL_UZUN)}</p>
<p>Fiyat düştüğü anda haber almak için <a href="{TELEGRAM}" rel="noopener">{AD} Telegram kanalına</a> katılabilirsiniz. <a href="/hakkinda/">{AD} nedir, nasıl çalışır?</a></p>
</section>"""


def sayfa_html(s, n, tum_kat, tum_mag, guncelleme, v, tv):
    """Bir liste sayfasının n. sayfası."""
    toplam = sayfa_sayisi(s)
    yol = sayfa_yolu(s["yol"], n)
    url = SITE + yol
    ek = f" – Sayfa {n}" if n > 1 else ""
    baslik = s["title"](ek) if callable(s["title"]) else s["title"] + ek
    aciklama = s["aciklama"] if n == 1 else ilk_uygun([f"Sayfa {n}/{toplam} · " + s["aciklama"],
                                                        f"Sayfa {n} · " + s["aciklama"], s["aciklama"]], 165)
    kirinti = [("Ana sayfa", "/")] + s.get("ust", []) + [(s["kisa"], s["yol"])]
    if n > 1:
        kirinti.append((f"Sayfa {n}", yol))
    bas = (n - 1) * SAYFA_URUN
    gosterilen = s["urunler"][bas:bas + SAYFA_URUN]
    ld = [
        kirinti_ld(kirinti),
        {"@context": "https://schema.org", "@type": "CollectionPage",
         "name": s["h1"] + ek, "description": aciklama, "url": url, "inLanguage": "tr-TR",
         "dateModified": iso(guncelleme),
         "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}},
    ]
    if gosterilen:
        ld.append({"@context": "https://schema.org", "@type": "ItemList", "name": s["h1"] + ek,
                   "numberOfItems": len(gosterilen),
                   "itemListElement": [{"@type": "ListItem", "position": bas + i + 1,
                                        "url": SITE + urun_yolu(u) if urun_yolu(u).startswith("/u/") else SITE + "/",
                                        "name": u["baslik"]}
                                       for i, u in enumerate(gosterilen)]})
    sss = s.get("sss") if n == 1 else None
    if sss:
        ld.append(sss_ld(sss))
    ek_head = ""
    if n > 1:
        ek_head += f'<link rel="prev" href="{SITE + sayfa_yolu(s["yol"], n - 1)}">\n'
    if n < toplam:
        ek_head += f'<link rel="next" href="{SITE + sayfa_yolu(s["yol"], n + 1)}">\n'
    kartlar = "".join((s.get("kart") or kart)(u) for u in gosterilen)
    bos = ('<p class="durum">' + e(s.get("bos") or "Şu anda bu bölümde yayında ürün yok; liste gün içinde güncellenir.")
           + "</p>") if not s["urunler"] else ""
    ust_blok = s.get("ust_blok", "") if n == 1 else ""      # sayfaya özgü üst bölüm (kupon, en büyük düşüşler …)
    adet = len(s["urunler"])
    zaman = f"Son güncelleme: {tarih_yazi(guncelleme)} · {adet} ürün"
    if toplam > 1:
        zaman += f" · sayfa {n}/{toplam}"
        if adet > toplam * SAYFA_URUN:
            zaman += f" (ilk {toplam * SAYFA_URUN} ürün listelenir)"
    giris = s["giris"] if n == 1 else f"{s['h1']} listesinin {n}. sayfası. " + s["giris"]
    # Ürün varsa: başlık → ürün kartları → (altında) tanıtım yazısı ve metin listeleri. Ürün yoksa yazı üstte kalır.
    yazi = f'<p class="seo-giris">{e(giris)}</p>'
    ust_yazi, alt_yazi = ("", f'<section class="seo-blok seo-hakkinda"><h2>{e(s["h1"])} hakkında</h2>{yazi}</section>{ust_blok}') \
        if gosterilen else (yazi, ust_blok)
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html(kirinti, yol)}</nav>
<h1>{e(s["h1"] + ek)}</h1>
{ust_yazi}<p class="seo-zaman">{zaman}</p>
{"" if gosterilen else ust_blok}{bos}<div class="izgara">{kartlar}</div>
{sayfa_gezinti(s["yol"], n, toplam)}
<p class="seo-tumu"><a class="dugme turuncu" href="/">Tüm fırsatları ve fiyat geçmişlerini gör</a></p>
{alt_yazi if gosterilen else ""}{s.get("rehber", "") if n == 1 else ""}{sss_html(sss) if sss else ""}{s.get("alt_ek", "")}{alt_bloklar(tum_kat, tum_mag, s["yol"])}"""
    return cerceve(baslik, aciklama, url, govde, ld, v, tv, ek_head)


# ---------- fiyat karşılaştırma (ürünün "kars" alanı; yayin.kars_satirlari ile aynı kural) ----------
KARS_TUTARLI = 2.0       # en yüksek / en düşük satır oranı bunu aşarsa eşleşme şüpheli sayılır, karşılaştırma sayfasına girmez
                         # (yayin.KARS_ORAN'ın üst sınırı: ürün fiyatının 2 katından pahalı satır başka ürün/paket sayılır)
KARS_KAT_ESIK = 20       # bu kadar karşılaştırmalı ürünü olan kategoriye ayrı karşılaştırma sayfası açılır
EN_UCUZ_SERIT = 6        # kategori sayfasındaki "En ucuz mağazada" şeridinde en fazla ürün
EN_UCUZ_EN_AZ = 3        # şerit ancak bu kadar ürün varsa gösterilir
DUSUS_SERIT = 5          # mağaza sayfasındaki "Bugünün en büyük gerçek düşüşleri"
DUSUS_SERIT_EN_AZ = 3


def kars_satirlari(u):
    """yayin.kars_satirlari: geçerli fiyatlı satırlar, ucuzdan pahalıya; başka satıcı yoksa []."""
    k = u.get("kars") if isinstance(u.get("kars"), dict) else {}
    l = sorted((x for x in k.get("l") or [] if isinstance(x, dict) and isinstance(x.get("f"), (int, float)) and x["f"] > 0
                and (x.get("m") or x.get("mk"))), key=lambda x: (x["f"], not x.get("bu")))
    return l if any(not x.get("bu") for x in l) else []


def karsilastirma(u):
    """Ürünün mağaza karşılaştırması özeti ya da None. tutarli: en yüksek / en düşük ≤ KARS_TUTARLI;
    anlamli: fark en az 1 TL ve %1 (sitedeki "daha ucuzu var" eşiği, kars.js)."""
    l = kars_satirlari(u)
    if not l:
        return None
    en, pah = l[0], l[-1]
    fark = pah["f"] - en["f"]
    return {"l": l, "en": en["f"], "en_m": str(en.get("m") or en.get("mk")), "pah": pah["f"],
            "pah_m": str(pah.get("m") or pah.get("mk")), "adet": len(l), "fark": fark,
            "yuzde": int(round(fark / pah["f"] * 100)) if pah["f"] else 0,
            "tutarli": pah["f"] <= en["f"] * KARS_TUTARLI, "anlamli": fark >= max(1.0, en["f"] * 0.01)}


def en_ucuz_magazada(u):
    """Sitedeki "✓ En ucuz mağaza" etiketi (app.js/kars.js: gercek.d == "ucuz") ve karşılaştırmada gerçekten en ucuz."""
    g = u.get("gercek") if isinstance(u.get("gercek"), dict) else {}
    k = u.get("_k") or karsilastirma(u)
    return bool(g.get("d") == "ucuz" and k and k["tutarli"] and u["fiyat"] <= k["en"] * 1.0005)


def kart_kars(u):
    """Karşılaştırma kartı: en ucuz mağaza ve fiyatı, karşılaştırılan en yüksek fiyat ve mağaza sayısı."""
    k = u["_k"]
    resim = u.get("resim")
    gorsel = (f'<img src="{e(resim)}" alt="{e(u["baslik"])}" loading="lazy" decoding="async" referrerpolicy="no-referrer">'
              if resim else "")
    return (
        '<article class="kart">'
        f'<a class="kart-link" href="{e(urun_yolu(u))}">'
        f'<div class="gorsel{"" if resim else " yok"}">{gorsel}</div>'
        '<div class="govde">'
        f'<span class="magaza">En ucuz: {e(k["en_m"])}</span>'
        f'<h3 class="baslik">{e(u["baslik"])}</h3>'
        f'<span class="fiyat-satir"><span class="fiyat">{tl(k["en"])}</span></span>'
        f'<span class="etk k-iyi">{tl(round(k["fark"]))} fark</span>'
        f'<span class="kosul">{k["adet"]} mağaza · en yüksek {tl(k["pah"])} ({e(k["pah_m"])})</span>'
        '</div></a></article>'
    )


def mini_liste(urunler, ek):
    """Sayfa üstündeki kısa ürün listesi (ad · ek bilgi · fiyat · mağaza), ürün sayfasına bağlı."""
    return '<ol class="seo-urunler">' + "".join(
        f'<li><a href="{e(urun_yolu(u))}">{e(u["baslik"])}</a><i>{e(ek(u))}</i><b>{tl(u["fiyat"])}</b>'
        f'<span>{e(u.get("magaza_ad"))}</span></li>' for u in urunler) + "</ol>"


ARAMA_FORMU = ('<form class="seo-ara" action="/" method="get" role="search">'
               '<label class="sr" for="seo-q">Ürün ara</label>'
               '<input id="seo-q" name="q" type="search" placeholder="Ürün, marka ya da model ara" required '
               'maxlength="80" enterkeyhint="search"><button class="dugme turuncu" type="submit">Ara</button></form>')

KARS_ACIKLAMA = (
    "Aynı ürünün başka mağazalardaki fiyatı, mağazaların ürün listelerinden ve Düşero'nun kendi takip ettiği "
    "ürünlerden bulunur. Ürünler barkod, model kodu ya da başlıktaki ayırt edici kelimeler tutuyorsa eşleştirilir; "
    "markası, rengi ya da paket içeriği çelişen başlıklar eşleştirilmez. Fiyatı ürünün fiyatının yarısından az ya da "
    "iki katından fazla olan satır başka bir ürün ya da paket sayılıp alınmaz; bu sayfada ayrıca en yüksek fiyatı en "
    "düşüğünün iki katını aşan karşılaştırmalar da gösterilmez. Her fiyat, o mağazadan okunduğu andaki fiyattır; ürün "
    "sayfasında güncellenme saati yazar. Satıcı, renk ya da beden farkı olabilir; satın almadan önce mağazadaki son "
    "fiyatı kontrol edin.")


def kars_ust_blok(kat_linkleri, aktif):
    """Karşılaştırma sayfalarının üstü: arama kutusu ve kategori bağlantıları (yalnızca 1. sayfada)."""
    return ('<section class="seo-blok seo-ust"><h2>Aradığın ürünü karşılaştır</h2>' + ARAMA_FORMU
            + (f"<h2>Kategoriye göre fiyat karşılaştırma</h2>{link_listesi(kat_linkleri, aktif)}" if kat_linkleri else "")
            + "</section>")


def kars_alt_ek():
    return f'<section class="seo-blok"><h2>Fiyatlar nasıl eşleştiriliyor?</h2><p>{e(KARS_ACIKLAMA)}</p></section>'


def kupon_mini(kuponlar, hedef, ad):
    """Mağaza sayfasının üstünde o mağazanın güncel kupon kodları (kısa; tam liste /kuponlar/<mağaza>/)."""
    li = []
    for k in kuponlar[:3]:
        buyuk, alt = kupon_metni(k)
        li.append(f'<li><span class="kpn-kod">{e(k["kod"])}</span> <b>{e(buyuk)}</b> <span>{e(alt)}</span></li>')
    return (f'<section class="seo-blok seo-ust"><h2>{e(ad)} kupon kodları</h2><ul class="seo-kupon-mini">{"".join(li)}</ul>'
            f'<p><a href="{hedef}">Tüm {e(ad)} kuponları, koşulları ve kontrol durumu ›</a></p></section>')


# ---------- kampanya takvimi (site/kampanyalar.json: ana sayfadaki geri sayımla aynı kaynak) ----------
def kampanyalari_oku(an):
    """kampanyalar.json → [{"ad", "bas", "bit", "not", "b", "s", "suruyor"}]: bitmemiş kampanyalar, başlangıca göre sıralı.
    Tarihler Türkiye saatiyle; bit günü dahil. Dosya yoksa ya da bozuksa []."""
    try:
        with open(os.path.join(KOK, "kampanyalar.json"), encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        return []
    liste = v.get("kampanyalar") if isinstance(v, dict) else v
    sonuc = []
    for k in liste if isinstance(liste, list) else []:
        try:
            b = datetime.fromisoformat(k["bas"] + "T00:00:00+03:00").timestamp()
            s_ = datetime.fromisoformat(k["bit"] + "T23:59:59+03:00").timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if not isinstance(k.get("ad"), str) or s_ < an or s_ < b:
            continue
        not_ = k.get("not") if isinstance(k.get("not"), str) else None
        if not_ and k.get("notGun"):
            try:
                if datetime.fromisoformat(k["notGun"] + "T23:59:59+03:00").timestamp() < an:
                    not_ = None
            except (TypeError, ValueError):
                not_ = None
        sonuc.append({"ad": k["ad"], "bas": k["bas"], "bit": k["bit"], "not": not_, "b": b, "s": s_, "suruyor": b <= an})
    return sorted(sonuc, key=lambda x: (x["b"], x["s"]))


def tarih_gun(gun_metni, yil_goster=False):
    d = datetime.fromisoformat(gun_metni)
    return f"{d.day} {AYLAR[d.month - 1]}" + (f" {d.year}" if yil_goster else "")


def kampanyalar_html(kampanyalar, kupon_magaza, kupon_yol, dusus_magaza, mag_yol, an, guncelleme, v, tv, tum_kat, tum_mag, ay):
    yol = "/kampanyalar/"
    url = SITE + yol
    suren = [k for k in kampanyalar if k["suruyor"]]
    gelen = [k for k in kampanyalar if not k["suruyor"]]
    yil = datetime.fromtimestamp(an, TR).year
    baslik = f"Güncel Kampanyalar ve İndirim Takvimi, {ay} | {AD}"
    ozet = (f"Şu an sürüyor: {', '.join(k['ad'] for k in suren)}." if suren else "Şu an süren kampanya yok.") + \
        (f" Sıradaki: {gelen[0]['ad']} ({tarih_gun(gelen[0]['bas'])})." if gelen else "")
    aciklama = ilk_uygun([f"Güncel kampanyalar ve indirim takvimi. {ozet} Mağazaların kupon kodları ve gerçek fiyat düşüşleri.",
                          f"Kampanya ve indirim takvimi. {ozet}", "Güncel kampanyalar ve indirim takvimi: süren ve "
                          "yaklaşan indirim dönemleri, mağazaların kupon kodları ve gerçek fiyat düşüşleri."], 165)
    if len(aciklama) < 70:
        aciklama = ("Güncel kampanyalar ve indirim takvimi: süren ve yaklaşan indirim dönemleri, mağazaların kupon kodları "
                    "ve gerçek fiyat düşüşleri.")
    kirinti = [("Ana sayfa", "/"), ("Kampanyalar", yol)]

    def satir(k):
        yg = datetime.fromisoformat(k["bit"]).year != yil
        if k["suruyor"]:
            zaman = f"sürüyor · son gün {tarih_gun(k['bit'], yg)}"
        elif k["bas"] == k["bit"]:
            zaman = tarih_gun(k["bas"], yg)
        else:
            zaman = f"{tarih_gun(k['bas'], datetime.fromisoformat(k['bas']).year != yil)} – {tarih_gun(k['bit'], yg)}"
        ad_ = k["ad"] + (f" {k['bas'][:4]}" if datetime.fromisoformat(k["bas"]).year != yil else "")
        ad_html = (f'<a href="{kampanya_yolu(k)}">{e(ad_)}</a>' if kampanya_sayfasi_uygun(k, an) else e(ad_))
        return (f'<li><b>{ad_html}</b> <time datetime="{e(k["bas"])}">{e(zaman)}</time>'
                + (f' <span>· {e(k["not"])}</span>' if k["not"] else "") + "</li>")
    takvim = ""
    if suren:
        takvim += '<h2>Şu an süren kampanyalar</h2><ul class="seo-madde seo-takvim">' + "".join(map(satir, suren)) + "</ul>"
    if gelen:
        takvim += '<h2>Yaklaşan kampanyalar</h2><ul class="seo-madde seo-takvim">' + "".join(map(satir, gelen)) + "</ul>"
    if not takvim:
        takvim = '<p>Takvimde şu an süren ya da yaklaşan kampanya yok; yeni dönemler eklendikçe burada görünür.</p>'
    kpn = ""
    if kupon_magaza:
        kpn = ('<h2>Mağazaların güncel kupon kodları</h2><ul class="seo-linkler">' + "".join(
            f'<li><a href="{kupon_yol[ad]}">{e(ad)}: {len(l)} kod</a></li>'
            for ad, l in sorted(kupon_magaza.items(), key=lambda x: -len(x[1])) if ad in kupon_yol)
            + '</ul><p>Kodların tamamı, koşulları ve kontrol durumu <a href="/kuponlar/">indirim kuponları</a> sayfasında.</p>')
    else:
        kpn = ('<h2>Mağazaların güncel kupon kodları</h2><p>Şu an doğrulanmış kupon kodu yok. Yeni kodlar '
               '<a href="/kuponlar/">indirim kuponları</a> sayfasında listelenir.</p>')
    dl = [(ad, n) for ad, n in sorted(dusus_magaza.items(), key=lambda x: -x[1]) if n and ad in mag_yol]
    dus = ""
    if dl:
        dus = ('<h2>Mağazalarda şu an gerçek fiyat düşüşü</h2><p>Kampanya dönemlerinde mağazaların gösterdiği indirimin '
               f'hepsi gerçek değildir. {AD}, ürünün kendi fiyat geçmişine göre fiyatı gerçekten düşen ürünleri sayar:</p>'
               '<ul class="seo-linkler">' + "".join(f'<li><a href="{mag_yol[ad]}">{e(ad)}: {n} ürün</a></li>' for ad, n in dl)
               + "</ul>")
    ld = [kirinti_ld(kirinti),
          {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Güncel Kampanyalar ve İndirim Takvimi",
           "description": aciklama, "url": url, "inLanguage": "tr-TR", "dateModified": iso(guncelleme),
           "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}}]
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html(kirinti, yol)}</nav>
<h1>Güncel Kampanyalar ve İndirim Takvimi</h1>
<p class="seo-giris">Büyük indirim dönemlerinin tarihleri, mağazaların şu an geçerli kupon kodları ve kampanyalarda fiyatı gerçekten düşen ürünler tek sayfada. Takvim, ana sayfadaki kampanya geri sayımıyla aynı listeden gelir; tarihi geçen kampanya kendiliğinden düşer.</p>
<p class="seo-zaman">Son güncelleme: {tarih_yazi(guncelleme)}</p>
<section class="seo-blok seo-ust">{takvim}</section>
<section class="seo-blok">{kpn}{dus}</section>
<p class="seo-tumu"><a class="dugme turuncu" href="/">Tüm fırsatları ve fiyat geçmişlerini gör</a></p>
{alt_bloklar(tum_kat, tum_mag, yol)}"""
    return cerceve(baslik, aciklama, url, govde, ld, v, tv), suren, gelen


# ---------- raporlar (/rapor/): seo/raporlar/*.json dondurulmuş veri anlık görüntülerinden ----------
RAPOR_DIZIN = os.path.join(SEO_DIZIN, "raporlar")


def raporlari_oku():
    """seo/raporlar/*.json → {kimlik: anlık görüntü}; yalnızca yazıcısı olan raporlar."""
    sonuc = {}
    try:
        adlar = sorted(os.listdir(RAPOR_DIZIN))
    except OSError:
        return sonuc
    for ad in adlar:
        if not ad.endswith(".json"):
            continue
        try:
            with open(os.path.join(RAPOR_DIZIN, ad), encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and r.get("kimlik") in RAPOR_YAZICI and (r.get("evren") or {}).get("kohort"):
            sonuc[r["kimlik"]] = r
    return sonuc


def yz(x):
    """Yüzde metni: 39.7 → "%39,7" (tam sayıysa "%40")."""
    if x is None:
        return "—"
    x = float(x)
    return "%" + (str(int(x)) if x == int(x) else f"{x:.1f}".replace(".", ","))


def sayi(x):
    return f"{int(x):,}".replace(",", ".")


def cubuk_svg(baslik, satirlar, renk="var(--vurgu)"):
    """Yatay çubuk grafik (JavaScript'siz). satirlar: [(etiket, değer)]; metin karşılığı aria-label'da."""
    en = max((d for _, d in satirlar), default=0) or 1
    yuk = 30 * len(satirlar) + 6
    parca = []
    for i, (etiket, d) in enumerate(satirlar):
        y = 6 + 30 * i
        g = 0 if not d else max(2.0, d / en * 380)
        parca.append(f'<text x="0" y="{y + 15}" class="gr-e">{e(etiket)}</text>'
                     f'<rect x="150" y="{y + 2}" width="{g:.1f}" height="18" rx="4" fill="{renk}"/>'
                     f'<text x="{150 + g + 6:.1f}" y="{y + 15}" class="gr-d">{sayi(d)}</text>')
    metin = baslik + ": " + "; ".join(f"{a} {sayi(d)}" for a, d in satirlar)
    return (f'<figure class="rp-grafik"><svg viewBox="0 0 600 {yuk}" role="img" aria-label="{e(metin)}">'
            + "".join(parca) + f'</svg><figcaption>{e(baslik)}</figcaption></figure>')


RAPOR_STIL = """<style>
.rapor{max-width:760px}.rapor p,.rapor li{line-height:1.6;color:var(--gri-yazi)}.rapor h2{font-size:20px;margin:30px 0 8px}
.rp-ozet{background:var(--kart);border:1px solid var(--cizgi);border-radius:14px;padding:14px 18px;margin:14px 0 6px}
.rp-ozet h2{margin:0 0 6px;font-size:17px}.rp-ozet ul{margin:0;padding-left:20px}.rp-ozet li{color:var(--murekkep)}
.rp-tablo{overflow-x:auto;margin:10px 0 8px}.rp-tablo table{border-collapse:collapse;width:100%;font-size:14px;background:var(--kart)}
.rp-tablo th,.rp-tablo td{padding:8px 10px;border-bottom:1px solid var(--cizgi);text-align:right;white-space:nowrap}
.rp-tablo th:first-child,.rp-tablo td:first-child{text-align:left;white-space:normal}.rp-tablo thead th{font-size:12.5px;color:var(--soluk)}
.rp-grafik{margin:12px 0}.rp-grafik svg{width:100%;max-width:600px;height:auto;display:block}
.rp-grafik figcaption{font-size:12.5px;color:var(--soluk)}.gr-e{font-size:13px;fill:var(--murekkep)}.gr-d{font-size:13px;fill:var(--gri-yazi)}
.rp-not{font-size:13px;color:var(--soluk)}
</style>"""


def bf2026_baslik(r):
    ev, s = r["evren"], r["siniflar"]
    return (f"Black Friday 2026: İzlediğimiz {sayi(ev['kohort'])} üründen {sayi(s['dusus'])} tanesinde fiyat gerçekten "
            f"düştü, {sayi(s['ayni'])} tanesinde değişmedi")


def bf2026_ozet(r):
    s, sy = r["siniflar"], r["siniflar_yuzde"]
    return (f"Düşero'nun Black Friday'den önce zaten izlediği {sayi(r['evren']['kohort'])} üründe fiyat geçmişine göre: "
            f"{yz(sy['dusus'])} gerçekten ucuzladı, {yz(sy['ayni'])} değişmedi, {yz(sy['artis'])} pahalandı.")


def tablo(basliklar, satirlar):
    return ('<div class="rp-tablo"><table><thead><tr>' + "".join(f'<th scope="col">{b}</th>' for b in basliklar)
            + "</tr></thead><tbody>" + "".join("<tr>" + "".join(
                (f'<th scope="row">{h}</th>' if i == 0 else f"<td>{h}</td>") for i, h in enumerate(sat)) + "</tr>"
                for sat in satirlar) + "</tbody></table></div>")


def bf2026_html(r, baglam, v, tv, tum_kat, tum_mag):
    """Black Friday 2026 makalesi: her sayı anlık görüntüden (r) gelir."""
    P, ev, s, sy = r["parametreler"], r["evren"], r["siniflar"], r["siniflar_yuzde"]
    N = ev["kohort"]
    yol = f"/rapor/{r['kimlik']}/"
    url = SITE + yol
    baslik_h1 = bf2026_baslik(r)
    title = f"Black Friday 2026 Raporu: Fiyatlar Gerçekten Düştü mü? | {AD}"
    aciklama = kisalt(f"Black Friday 2026 veri raporu: {AD}'nun önceden izlediği {sayi(N)} üründe Black Friday haftasının en "
                      f"düşük fiyatı, 1–23 Kasım fiyatıyla karşılaştırıldı. {yz(sy['dusus'])} gerçekten ucuzladı.", 160)
    dz = datetime.fromtimestamp(r["veri_zamani"], TR)
    bilesim = r["bilesim"]
    bf = r["bf_en_dusuk"]
    zam = r["zam_sonra_indirim"]
    idd, kap = r.get("iddia_olcum"), r["iddia_kapsam"]
    dis = ev["dislanan"]
    kov = r["dusus_kovalari"]
    esik = P["esik_yuzde"]
    mag_yol, kat_yol, urun_var = baglam["magaza"], baglam["kategori"], baglam["urun"]

    def grup_satiri(g, link, tur="mağaza"):
        ad = f'<a href="{link}">{e(g["ad"])}</a>' if link else e(g["ad"])
        if g["anahtar"] == "diger":
            ad = e(f"Diğer ({g['grup_sayisi']} {tur}, " + ("" if g["grup_sayisi"] == 1 else "her biri ")
                   + f"{P['grup_en_az']} üründen az)")
        return [ad, sayi(g["adet"]), sayi(g["dusus"]), sayi(g["ayni"]), sayi(g["artis"]),
                yz(g["dusus_orani"]) if g.get("dusus_orani") is not None else "—",
                yz(g["ortanca_dusus"]) if g.get("ortanca_dusus") is not None else "—"]
    bas_g = ["", "İzlenen ürün", "Gerçek düşüş", "Değişmedi", "Arttı", "Düşüş oranı", "Ortanca düşüş"]
    mag_t = tablo(["Mağaza"] + bas_g[1:], [grup_satiri(g, mag_yol.get(g["anahtar"])) for g in r["magazalar"]])
    kat_t = tablo(["Kategori"] + bas_g[1:], [grup_satiri(g, kat_yol.get(g["anahtar"]), "kategori") for g in r["kategoriler"]])
    ilk = tablo(["Ürün", "Mağaza", "1–23 Kasım ortanca", "Black Friday haftası en düşük", "Değişim"], [
        [(f'<a href="{e(urun_var[x["id"]])}">{e(kisalt(x["baslik"], 70))}</a>' if x["id"] in urun_var
          else e(kisalt(x["baslik"], 70))), e(x["magaza"]), tl(x["baz"]), tl(x["bf"]),
         ("−" + yz(-x["degisim"])) if x["degisim"] < 0 else yz(x["degisim"])]
        for x in r["en_buyuk_dususler"]])
    sinif_g = cubuk_svg(f"{sayi(N)} ürünün Black Friday haftasındaki durumu (ürün sayısı)",
                        [("Gerçek düşüş", s["dusus"]), ("Değişmedi (±%5)", s["ayni"]), ("Arttı", s["artis"])])
    kova_g = cubuk_svg(f"Fiyatı düşen {sayi(s['dusus'])} üründe düşüşün büyüklüğü (ürün sayısı)",
                       [(k["ad"], k["adet"]) for k in kov])
    # önce zam: küçük sayılarda yüzde yazılmaz
    zam_metin = (f"Bu soruya verimiz güçlü bir cevap vermiyor. Pencereden önceki 21 günü kapsayan geçmişi olan "
                 f"{sayi(zam['aday'])} üründen yalnız {sayi(zam['zam_olan'])} tanesinde fiyat, Black Friday'den önceki iki "
                 f"haftada önceki haftanın seviyesine göre kalıcı olarak (ortanca fiyatla) en az %{P['zam_yuzde']} arttı; "
                 f"bunlardan {sayi(zam['adet'])} tanesinde Black Friday haftasındaki fiyat, artış öncesi seviyenin altına "
                 "inmeden düştü. Sayılar küçük olduğu için oran vermiyoruz. Tek tek okumalara bakıldığında daha fazla "
                 "“zam” görünüyor; ancak bunların önemli bir kısmı pazar yerinde farklı satıcıların fiyatı gibi kısa "
                 "süreli okumalar olduğundan kalıcı fiyat değişimi saymadık.")
    if idd and idd["adet"] >= P["grup_en_az"]:
        iddia_metin = (f"Mağazanın üstü çizili fiyat gösterdiği {sayi(idd['adet'])} üründe mağazanın gösterdiği oranın "
                       f"ortancası {yz(idd['iddia_ortanca'])}, bizim önceki döneme göre ölçtüğümüz düşüşün ortancası "
                       f"{yz(idd['olculen_ortanca'])}.")
    else:
        iddia_metin = (f"Mağazanın üstü çizili fiyatı yayındaki {sayi(kap['ust_cizili_olan_tum_urun'])} üründe var; ancak "
                       f"bu raporun kohortunda ve Black Friday fiyatı hâlâ geçerliyken yalnız {sayi(kap['kohortta'])} "
                       f"üründe görülüyor. Bu sayı bir karşılaştırma için az olduğundan sonuç çıkarmıyoruz.")
    elle = r.get("elle_ayiklanan_neden") or []
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html([("Ana sayfa", "/"), ("Raporlar", "/rapor/"), ("Black Friday 2026", yol)], yol)}</nav>
<article class="rapor">
<h1>{e(baslik_h1)}</h1>
<p class="seo-zaman">Veri: {tarih_yazi(r["veri_zamani"])} itibarıyla · yayın: {tarih_yazi(r["olusturma"])}</p>
<p><b>Önemli sınır:</b> Bu rapor Türkiye'deki tüm Black Friday indirimlerini değil, yalnızca {AD}'nun Black Friday'den önce zaten fiyatını izlediği <b>{sayi(N)} ürünü</b> anlatıyor. Ürünlerin {yz(bilesim["en_buyuk_magaza_yuzde"])} kadarı tek bir mağazadan ({e(bilesim["en_buyuk_magaza"])}), {yz(bilesim["ilk_iki_magaza_yuzde"])} kadarı iki mağazadan geliyor. Sonuçlar bu ürünler için geçerlidir; mağazaların ya da pazarın tamamı için genelleme yapılmamalıdır.</p>
<section class="rp-ozet" aria-labelledby="rp-oc"><h2 id="rp-oc">Öne çıkanlar</h2><ul>
<li>{sayi(s["dusus"])} üründe ({yz(sy["dusus"])}) Black Friday haftasındaki en düşük fiyat, 1–23 Kasım ortanca fiyatının en az %{esik} altındaydı; bu ürünlerde ortanca düşüş {yz(r["ortanca_dusus"])}.</li>
<li>{sayi(s["ayni"])} üründe ({yz(sy["ayni"])}) fiyat önceki dönemin ±%{esik} içinde kaldı; {sayi(s["artis"])} üründe ({yz(sy["artis"])}) haftanın en düşük fiyatı bile önceki dönemden en az %{esik} yüksekti.</li>
<li>{sayi(bf["yeni_dip"])} ürün ({yz(bf["yeni_dip_yuzde"])}) Black Friday haftasında, kaydettiğimiz önceki bütün fiyatlarından daha ucuza indi.</li>
<li>Black Friday'den önceki iki haftada kalıcı zam görülen ürün az: yeterli geçmişi olan {sayi(zam["aday"])} üründen {sayi(zam["zam_olan"])} tanesi.</li>
</ul></section>
<h2>Fiyatlar düştü mü?</h2>
<p>Her ürün için Black Friday haftasında (24–28 Kasım) okuduğumuz en düşük fiyatı, aynı ürünün 1–23 Kasım arasındaki ortanca fiyatıyla karşılaştırdık. En az %{esik} aşağıdaysa “gerçek düşüş”, ±%{esik} içindeyse “değişmedi”, en az %{esik} yukarıdaysa “arttı” saydık.</p>
{sinif_g}
<h2>Ne kadar düştü?</h2>
<p>Fiyatı düşen {sayi(s["dusus"])} üründe ortanca düşüş {yz(r["ortanca_dusus"])}. Düşüşlerin çoğu %20'nin altında kaldı: {sayi(kov[0]["adet"])} ürün %5–10, {sayi(kov[1]["adet"])} ürün %10–20 aralığında; %30 ve üzeri düşen ürün sayısı {sayi(kov[3]["adet"])}.</p>
{kova_g}
<h2>Black Friday en düşük fiyat mıydı?</h2>
<p>{sayi(bf["adet"])} üründe ({yz(bf["yuzde"])}) Black Friday haftasındaki fiyat, kaydettiğimiz önceki fiyatların hiçbirinden yüksek değildi; bunların bir kısmında fiyat hiç değişmediği için bu sayı “en düşük fiyata eşit” olanları da içerir. Önceki bütün kayıtlarından gerçekten daha ucuza inen ürün sayısı {sayi(bf["yeni_dip"])} ({yz(bf["yeni_dip_yuzde"])}).</p>
<h2>Önce zam, sonra indirim?</h2>
<p>{e(zam_metin)}</p>
<h2>Mağazanın gösterdiği indirim ile ölçtüğümüz düşüş</h2>
<p>{e(iddia_metin)}</p>
<h2>Mağazalara göre</h2>
<p>Tablo yalnızca sayıları gösterir; mağazaları sıralamak ya da değerlendirmek için hazırlanmadı. Bir mağazada izlediğimiz ürünler o mağazanın tüm ürünlerini temsil etmez. {P["grup_en_az"]} üründen az olan gruplar “Diğer” satırında toplanır ve oran verilmez.</p>
{mag_t}
<h2>Kategorilere göre</h2>
{kat_t}
<h2>En büyük 10 düşüş</h2>
<p>Her biri tek tek incelendi; hatalı okuma ya da farklı ürün şüphesi olan {sayi(dis["elle_ayiklanan"])} ürün listeden ve hesaplardan çıkarıldı. Fiyatlar okunduğu andaki mağaza fiyatlarıdır.</p>
{ilk}
<h2>Yöntem</h2>
<ul>
<li><b>Veri:</b> {AD}'nun sitede yayınladığı ürünlerin fiyat kayıtları ({tarih_yazi(r["veri_zamani"])} itibarıyla {sayi(ev["yayindaki_urun"])} ürün, bunların {sayi(ev["gecmisli_urun"])} tanesinde fiyat geçmişi var). Kayıtlar sitede grafik için seyreltilir; fiyatın değiştiği her an korunduğu için fiyat, okumalar arasında sabit kabul edilerek yeniden kurulur ve ortanca fiyat süreye göre hesaplanır.</li>
<li><b>Kohort:</b> en az {P["en_az_kayit"]} fiyat kaydı olan, 1–23 Kasım döneminde en az {P["baz_en_az_saat"] // 24} gün izlenmiş ve bu dönemde en az {P["baz_en_az_okuma"]} kez okunmuş, Black Friday haftasında en az {P["pencere_en_az_okuma"]} kez (biri 27 Kasım bitmeden) okunmuş ürünler: {sayi(N)} ürün.</li>
<li><b>Önceki dönem:</b> ürünün ilk kaydı ya da 1 Kasım (hangisi sonraysa) ile 23 Kasım sonu arası ortanca fiyat. <b>Black Friday haftası:</b> 24–28 Kasım arasındaki okumaların en düşüğü.</li>
<li><b>Eşikler:</b> ±%{esik}; mağaza ve kategori kırılımı en az {P["grup_en_az"]} üründe.</li>
<li><b>Çıkarılanlar:</b> az kayıt {sayi(dis["az_kayit"])}; izlemeye 1–23 Kasım döneminde çok geç başlanan {sayi(dis["gec_baslayan"])}; önceki dönemde yeterince okunmayan {sayi(dis["onceki_donemde_az_okuma"])}; Black Friday haftasında yeterince okunmayan {sayi(dis["pencerede_okuma_yok"])}; dönem içinde en yüksek fiyatı en düşüğünün {str(P["suphe_kat"]).replace(".0", "")} katını aşan (hatalı okuma ya da farklı ürün şüphesi) {sayi(dis["supheli_sicrama"])}; bir saat içinde %{P["celiski_yuzde"]}'den fazla farklı iki fiyat okunan (farklı satıcı/varyant) {sayi(dis["celiskili_okuma"])}; tek tek incelemede çıkarılan {sayi(dis["elle_ayiklanan"])}{(" (" + e("; ".join(elle)) + ")") if elle else ""}.</li>
</ul>
<h2>Sınırlar</h2>
<ul>
<li>Kohort küçük ve dengesiz: {sayi(N)} ürün, {sayi(bilesim["magaza_sayisi"])} mağaza, {sayi(bilesim["kategori_sayisi"])} kategori; en büyük mağazanın payı {yz(bilesim["en_buyuk_magaza_yuzde"])}, en büyük kategorinin payı {yz(bilesim["en_buyuk_kategori_yuzde"])}. Ürünler, Düşero'nun fırsat kanallarında, çok satanlar listelerinde ve aramalarda gördüğü ürünlerden gelir; rastgele seçilmiş değildir.</li>
<li>Fiyat geçmişi kısa: kohortun büyük kısmı Kasım ortasından beri izleniyor. 1–23 Kasım dönemi 11.11 gibi kampanya günlerini de içerir; bu, önceki dönemin ortanca fiyatını düşürebilir.</li>
<li>Fiyatlar farklı anlarda okunur; bir ürünün Black Friday haftasında birkaç saatlik daha düşük bir fiyatı olmuşsa ve o anda okunmadıysa görünmez. Pazar yerlerinde fiyat satıcıya göre değişebilir.</li>
<li>Yalnızca şu anda sitede yayında olan ürünler incelendi; Black Friday'de tükenen ya da listeden düşen ürünler kohortta yok.</li>
<li>{e(ORTAKLIK)}</li>
</ul>
<h2>Bu veriyi kullanmak isteyenler için</h2>
<p>Bu rapordaki sayıları kaynak göstererek kullanabilirsiniz: “{AD}, Black Friday 2026 veri raporu” ve bu sayfanın bağlantısı (<a href="{yol}">{url}</a>). Sorular için <a href="/yasal.html#iletisim">iletişim bilgilerimiz</a>. İlgili sayfalar: <a href="/fiyat-karsilastirma/">fiyat karşılaştırma</a>, <a href="/indirimler/">güncel indirimler</a>, <a href="/hakkinda/">{AD} nasıl çalışır?</a></p>
</article>
{alt_bloklar(tum_kat, tum_mag, yol)}"""
    ld = [kirinti_ld([("Ana sayfa", "/"), ("Raporlar", "/rapor/"), ("Black Friday 2026", yol)]),
          {"@context": "https://schema.org", "@type": "Article", "headline": kisalt(baslik_h1, 110), "description": aciklama,
           "datePublished": iso(r["olusturma"]), "dateModified": iso(r["olusturma"]), "inLanguage": "tr-TR",
           "mainEntityOfPage": url, "url": url, "image": [KAPAK],
           "author": {"@type": "Organization", "@id": SITE + "/#org", "name": AD, "url": SITE + "/"},
           "publisher": {"@type": "Organization", "@id": SITE + "/#org", "name": AD,
                         "logo": {"@type": "ImageObject", "url": SITE + "/ikon-512.png"}}}]
    return cerceve(title, aciklama, url, RAPOR_STIL + govde, ld, v, tv, '<meta property="article:published_time" content="'
                   + iso(r["olusturma"]) + '">\n')


RAPOR_YAZICI = {"black-friday-2026": (bf2026_html, bf2026_baslik, bf2026_ozet)}


def rapor_dizini_html(raporlar, guncelleme, v, tv, tum_kat, tum_mag):
    yol = "/rapor/"
    url = SITE + yol
    li = []
    for k, r in sorted(raporlar.items(), key=lambda x: -x[1]["olusturma"]):
        _, bas, ozet = RAPOR_YAZICI[k]
        li.append(f'<li><h2><a href="/rapor/{k}/">{e(bas(r))}</a></h2><p>{e(ozet(r))}</p>'
                  f'<p class="rp-not">Yayın: {tarih_yazi(r["olusturma"])}</p></li>')
    aciklama = (f"{AD} raporları: Düşero'nun kendi fiyat kayıtlarından hazırlanan veri raporları. Her raporda yöntem, "
                "sınırlar ve kullanılan ürün sayısı açıkça yazılır.")
    ld = [kirinti_ld([("Ana sayfa", "/"), ("Raporlar", yol)]),
          {"@context": "https://schema.org", "@type": "CollectionPage", "name": f"{AD} Raporları", "description": aciklama,
           "url": url, "inLanguage": "tr-TR", "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}}]
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html([("Ana sayfa", "/"), ("Raporlar", yol)], yol)}</nav>
<h1>{AD} Raporları</h1>
<p class="seo-giris">{AD}'nun kendi kaydettiği fiyatlardan hazırlanan veri raporları. Her rapor, hazırlandığı andaki verinin dondurulmuş bir kopyasından üretilir; sayılar sonradan değişmez. Yöntem ve sınırlar her raporun içinde yazılıdır.</p>
<section class="seo-blok"><ul class="seo-madde rp-liste">{"".join(li)}</ul></section>
{alt_bloklar(tum_kat, tum_mag, yol)}"""
    return cerceve(f"{AD} Raporları: İndirim ve Fiyat Verileri | {AD}", aciklama, url, RAPOR_STIL + govde, ld, v, tv)


# ---------- kuponlar ----------
MAGAZA_RENK = {"trendyol": "#f27a1a", "hepsiburada": "#ff6000", "amazon": "#232f3e", "n11": "#7d2ae8", "pazarama": "#0f6bff",
               "ciceksepeti": "#5a9a2f", "teknosa": "#0b4ea2", "mediamarkt": "#df0000", "vatan": "#d6001c", "boyner": "#111111",
               "karaca": "#9b1b30", "migros": "#ff7f00", "a101": "#00a0e3", "getir": "#5d3ebc", "lcwaikiki": "#1e3c96",
               "koton": "#000000", "defacto": "#1f2a44"}


def magaza_rengi(k):
    """app.js magazaRengi()."""
    if k in MAGAZA_RENK:
        return MAGAZA_RENK[k]
    h = 0
    for c in str(k):
        h = (h * 31 + ord(c)) % 360
    return f"hsl({h} 55% 42%)"


def kuponlari_ayikla(veri, an):
    """veri.json'daki kuponlar: yalnızca kodu ve mağazası olan, son günü geçmemiş kayıtlar (hiçbir şey uydurulmaz)."""
    sonuc, gorulen = [], set()
    for k in veri.get("kuponlar") or []:
        if not isinstance(k, dict) or not k.get("kod") or not (k.get("magaza_ad") or k.get("magaza")):
            continue
        if k.get("son") and k["son"] < an:
            continue
        anahtar = (k.get("magaza"), k["kod"])
        if anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        sonuc.append(k)
    return sonuc


def kampanyalari_ayikla(veri, an):
    """veri.json'daki mağaza kampanyaları (2. ürüne %50, 3 al 2 öde …): mağazası, etiketi ve başlığı olan, son günü
    geçmemiş kayıtlar. Program (yayin.py magaza_kampanya_listesi) zaten süzer; burada yalnız bozuk kayıt atılır."""
    sonuc = []
    for k in veri.get("magaza_kampanyalari") or []:
        if not isinstance(k, dict) or not k.get("magaza") or not k.get("etiket") or not k.get("baslik"):
            continue
        if k.get("son") and k["son"] < an:
            continue
        sonuc.append(k)
    return sonuc


def kampanya_karti(k, an):
    """app.js kampanyalarCiz() ile aynı kart (stil.css .mkp-k)."""
    ad = k.get("magaza_ad") or k.get("magaza")
    etk = [x for x in (k.get("yer") == "magaza" and "Yalnızca mağazada", k.get("uye") and "Üyelere / ilk alışverişe",
                       k.get("uygulama") and "Uygulamada",
                       k.get("son") and ("Bugün son gün" if k["son"] - an < 86400 else f"Son gün: {gun_yazi(k['son'])}"),
                       k.get("kosul")) if x]
    git = (f'<a class="kpn-git" href="{e(k["link"])}" target="_blank" rel="nofollow sponsored noopener" '
           f'data-kupon="{e(ad)}" data-kt="kampanyaya-git">Kampanyaya git ›</a>'
           if isinstance(k.get("link"), str) and k["link"].startswith("http") else "")
    return (f'<li class="mkp-k" style="--m:{e(magaza_rengi(k.get("magaza") or ad))}">'
            f'<div class="mkp-ust"><span class="mkp-magaza">{e(ad)}</span><b class="mkp-etiket">{e(k["etiket"])}</b></div>'
            f'<p class="mkp-ad">{e(k["baslik"])}</p>'
            + (('<div class="kpn-etkler">' + "".join(f'<span class="kpn-etk">{e(x)}</span>' for x in etk) + "</div>") if etk else "")
            + (f'<div class="kpn-alt"><span class="kpn-kod">{e(k["kod"])}</span></div>' if k.get("kod") else "")
            + git + "</li>")


def kampanya_blogu(kampanyalar, an, ad=None):
    if not kampanyalar:
        return ""
    return (f'<section class="seo-blok mkp"><h2>{e(ad) + " kampanyaları" if ad else "Mağaza kampanyaları"}</h2>'
            '<p>Kod gerektirmeyen mağaza kampanyaları: 2. ürüne indirim, X al Y öde, belli tutar üzerine indirim. '
            'Mağazaların kendi kampanya sayfalarından ve fırsat kanallarından toplanır; tarihi geçen kampanya '
            'kendiliğinden listeden çıkar.</p>'
            '<ul class="mkp-liste">' + "".join(kampanya_karti(k, an) for k in kampanyalar) + "</ul></section>")


def kupon_metni(k):
    """app.js kuponMetni()."""
    if k.get("tutar") and k.get("limit"):
        return tl(k["tutar"]), f"{tl(k['limit'])} ve üzeri alışverişe"
    if k.get("tutar"):
        return tl(k["tutar"]), "indirim"
    return "Kod", "indirim kodu"


def kupon_karti(k):
    ad = k.get("magaza_ad") or k.get("magaza")
    buyuk, alt = kupon_metni(k)
    etk = [x for x in (k.get("ilk") and "İlk siparişe özel", k.get("uygulama") and "Uygulamada geçerli",
                       k.get("son") and f"Son gün: {gun_yazi(k['son'])}") if x]
    t = k.get("teyit") if isinstance(k.get("teyit"), dict) else {}
    kontrol = []
    if t.get("s") == "kod" and t.get("z"):
        kontrol.append(f"Kod kampanya sayfasında görüldü ({tarih_yazi(t['z'])})")
    elif t.get("s") == "acik" and t.get("z"):
        kontrol.append(f"Kampanya sayfası açık ({tarih_yazi(t['z'])})")
    if t.get("iyi"):
        kontrol.append(f"{int(t['iyi'])} ziyaretçi “çalıştı” dedi")
    git = (f'<a class="kpn-git" href="{e(k["link"])}" target="_blank" rel="nofollow sponsored noopener" '
           f'data-kupon="{e(ad)}" data-kt="magazaya-git">'
           f'{e(ad)} kampanya sayfası ›</a>' if isinstance(k.get("link"), str) and k["link"].startswith("http") else "")
    return (f'<li class="kpn" style="--m:{e(magaza_rengi(k.get("magaza") or ad))}">'
            f'<div class="kpn-bas"><div class="kpn-kim"><span class="kpn-magaza">{e(ad)}</span>'
            f'<span class="kpn-zaman">paylaşıldı {e(tarih_yazi(k["ts"])) if k.get("ts") else ""}</span></div>'
            f'<div class="kpn-tutar"><b>{e(buyuk)}</b><span>{e(alt)}</span></div></div>'
            '<div class="kpn-govde">'
            + (('<div class="kpn-etkler">' + "".join(f'<span class="kpn-etk">{e(x)}</span>' for x in etk) + "</div>") if etk else "")
            + f'<div class="kpn-alt"><span class="kpn-kod">{e(k["kod"])}</span></div>'
            + git
            + (f'<p class="kpn-not">{e(" · ".join(kontrol))}</p>' if kontrol else "")
            + "</div></li>")


KUPON_KURAL = ("Kodlar fırsat kanallarında ve forumlarda paylaşılan mağaza kodlarıdır. Kodun paylaşıldığı kampanya sayfası "
               "kontrol edilir; sayfa kaldırılmışsa ya da “kampanya sona erdi” yazıyorsa, kanal kodun bittiğini "
               "söylediyse veya ziyaretçiler “çalışmadı” diye bildirdiyse kod listeden çıkar. Bitiş tarihi yazılmayan "
               "kod en fazla 6 saat (kampanya sayfası hâlâ açık görünen kod en fazla 24 saat, forumda hâlâ etkin görünen kod "
               "en fazla 48 saat), tarihi yazılan kod son gününe "
               "kadar gösterilir. Kodun sepette uygulanıp uygulanmadığını biz denemiyoruz; mağaza kodu kaldırmış ya da "
               "kullanım limiti dolmuş olabilir.")


def kupon_sayfasi_html(s, kuponlar, tum_kat, tum_mag, magaza_sayfalari, guncelleme, v, tv, kampanyalar=()):
    url = SITE + s["yol"]
    kirinti = [("Ana sayfa", "/")] + s.get("ust", []) + [(s["kisa"], s["yol"])]
    if kuponlar:
        liste = '<ul class="kpn-liste seo-kpn">' + "".join(kupon_karti(k) for k in kuponlar) + "</ul>"
    else:
        hedef = s.get("magaza_sayfa")
        liste = ('<p class="kpn-bos">Şu an doğrulanmış kupon kodu yok. Mağazalar yeni bir kod paylaştığında burada '
                 'görünür.' + (f' Bu arada <a href="{hedef}">{e(s.get("magaza_ad"))} indirimlerine</a> bakabilirsiniz.'
                               if hedef else " Bu arada mağazalardaki gerçek fiyat düşüşlerine bakabilirsiniz.") + "</p>")
    mag_link = ""
    if magaza_sayfalari:
        mag_link = (f'<h2>Mağazaya göre indirim kodları</h2>{link_listesi(magaza_sayfalari, s["yol"])}')
    ld = [kirinti_ld(kirinti),
          {"@context": "https://schema.org", "@type": "CollectionPage", "name": s["h1"], "description": s["aciklama"],
           "url": url, "inLanguage": "tr-TR", "dateModified": iso(guncelleme),
           "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}}]
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html(kirinti, s["yol"])}</nav>
<h1>{e(s["h1"])}</h1>
<p class="seo-giris">{e(s["giris"])}</p>
<p class="seo-zaman">Son güncelleme: {tarih_yazi(guncelleme)} · {len(kuponlar)} kod{f" · {len(kampanyalar)} kampanya" if kampanyalar else ""} · liste saatte bir yenilenir; en güncel hâli ana sayfadaki “Güncel kuponlar” kutusundadır.</p>
{liste}
{kampanya_blogu(kampanyalar, guncelleme, s.get("magaza_ad"))}
<section class="seo-blok">
{mag_link}
<h2>Kupon kodları nasıl kontrol ediliyor?</h2>
<p>{e(KUPON_KURAL)}</p>
</section>
<p class="seo-tumu"><a class="dugme turuncu" href="/">Tüm fırsatları ve fiyat geçmişlerini gör</a></p>
{alt_bloklar(tum_kat, tum_mag, s["yol"])}"""
    return cerceve(s["title"], s["aciklama"], url, govde, ld, v, tv)


# ---------- hakkında ----------
def hakkinda_sss(magaza_adlari):
    """Görünen ve JSON-LD'ye giden soru-cevaplar (ikisi de buradan; birebir aynı)."""
    return [
        (f"{AD} nedir?",
         f"{AD} (Dusero), online mağazalarda fiyatı gerçekten düşen ürünleri gösteren bağımsız bir fiyat takip "
         f"sitesidir. Adı “düşer o” sözünden gelir; sloganımız da budur: {SLOGAN}."),
        (f"{AD} indirimin gerçek olup olmadığını nasıl anlıyor?", KURAL_KISA +
         " Mağazanın gösterdiği üstü çizili fiyat oran hesabında kullanılmaz; önce fiyatı artırılıp sonra “indirim” "
         "diye sunulan ürünler “Gerçek indirim” ya da “İyi fiyat” etiketi almaz."),
        (f"{AD} hangi mağazaları takip ediyor?",
         ("Şu anda listede ürünü olan mağazalar: " + ", ".join(magaza_adlari) + ".") if magaza_adlari
         else "Takip edilen mağazaların listesi her yayında verilerden güncellenir."),
        (f"{AD} satış yapıyor mu?", ORTAKLIK),
        ("Kupon kodları nereden geliyor?", KUPON_KURAL),
        ("Fiyat düşünce nasıl haber alırım?",
         f"Gerçek indirimler düştüğü anda {AD} Telegram kanalında (t.me/dusero_tr) paylaşılır; uygulama indirmek gerekmez."),
    ]


def hakkinda_html(magazalar, mag_sayfa_yol, guncelleme, v, tv, tum_kat, tum_mag, rapor_var=False):
    yol = "/hakkinda/"
    url = SITE + yol
    adlar = [ad for ad, _ in magazalar]
    sss = hakkinda_sss(adlar)
    baslik = f"{AD} Nedir, Nasıl Çalışır? Dusero Fiyat Takip | {AD}"
    aciklama = (f"{AD} (Dusero) bağımsız bir fiyat takip sitesi: indirimi ürünün fiyat geçmişine göre ölçer, "
                "mağazaları karşılaştırır, kuponları listeler. Acele etme, düşer o.")
    kirinti = [("Ana sayfa", "/"), (f"{AD} nedir?", yol)]
    mag_li = "".join(
        f'<li><a href="{mag_sayfa_yol[ad]}">{e(ad)}</a></li>' if ad in mag_sayfa_yol else f"<li><span>{e(ad)}</span></li>"
        for ad, _ in magazalar)
    ld = [
        kirinti_ld(kirinti),
        {"@context": "https://schema.org", "@type": "AboutPage", "name": f"{AD} nedir, nasıl çalışır?", "url": url,
         "description": aciklama, "inLanguage": "tr-TR",
         "about": {"@id": SITE + "/#org"}, "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}},
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": s, "acceptedAnswer": {"@type": "Answer", "text": c}} for s, c in sss]},
    ]
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html(kirinti, yol)}</nav>
<h1>{AD} nedir, nasıl çalışır?</h1>
<p class="seo-giris">{AD} (bazen “Dusero” ya da “düşer o” diye de yazılıyor), Türkiye'deki online mağazalarda fiyatı gerçekten düşen ürünleri takip eden bağımsız bir fiyat takip sitesidir. Adı “düşer o” sözünden gelir; sloganımız da oradan: <b>{SLOGAN}.</b> Aradığınız ürünün fiyatı bugün yüksekse acele etmeyin; düştüğünde burada ve Telegram kanalımızda görürsünüz.</p>
<section class="seo-blok">
<h2>Nasıl çalışır?</h2>
<ul class="seo-madde">
<li><b>Takip:</b> Fırsat kanallarında, mağazaların çok satanlar listelerinde ve ürün akışlarında görülen ürünlerin fiyatı ve stoğu mağaza sayfasından okunur; her okuma fiyat geçmişine kaydedilir.</li>
<li><b>Ölçüm:</b> {e(KURAL_KISA)} İlk ve son fiyat kaydı arasında en az 7 gün olmayan ya da kayıtları en az 3 farklı güne yayılmayan üründe oran ve olağan fiyat gösterilmez; ürün “Yeni takipte” görünür.</li>
<li><b>Etiketler:</b> Bu ölçüye göre %10 ve üzeri düşenler “Kaçırılmaz”, dönemin en düşük fiyatına inip daha az düşenler “Gerçek indirim”, %5–9 düşenler “İyi fiyat” olarak işaretlenir; fiyatı önce artırılıp “indirim” diye sunulan ürünler bu etiketleri almaz.</li>
<li><b>Karşılaştırma:</b> Aynı ürün başka mağazalarda da bulunduysa ürün sayfasında mağazalardaki fiyatlar yan yana gösterilir; mağazalar arasında fiyat farkı olan ürünler <a href="/fiyat-karsilastirma/">fiyat karşılaştırma</a> sayfasında toplanır.</li>
<li><b>Kuponlar ve kampanyalar:</b> Paylaşılan mağaza kupon kodları kontrol edilerek <a href="/kuponlar/">kupon sayfasında</a> listelenir; büyük indirim dönemlerinin tarihleri <a href="/kampanyalar/">kampanya takviminde</a>.</li>
{'<li><b>Raporlar:</b> Kendi fiyat kayıtlarımızdan hazırladığımız veri raporları <a href="/rapor/">raporlar</a> sayfasında; her raporda yöntem ve sınırlar yazılıdır.</li>' if rapor_var else ''}
</ul>
<h2>Takip edilen mağazalar</h2>
<p>Şu anda listede ürünü olan mağazalar ({len(magazalar)} mağaza; liste her yayında güncellenir):</p>
<ul class="seo-linkler">{mag_li}</ul>
<h2>Sık sorulan sorular</h2>
{"".join(f"<h3>{e(s)}</h3><p>{e(c)}</p>" for s, c in sss)}
<h2>İletişim</h2>
<p>Fiyat düştüğü anda haber almak için <a href="{TELEGRAM}" rel="noopener">{AD} Telegram kanalına</a> katılabilirsiniz. Soru, öneri ve düzeltme talepleri için <a href="/yasal.html#iletisim">iletişim bilgilerimiz</a>.</p>
</section>
<p class="seo-tumu"><a class="dugme turuncu" href="/">Tüm fırsatları ve fiyat geçmişlerini gör</a></p>
{alt_bloklar(tum_kat, tum_mag, yol)}"""
    return cerceve(baslik, aciklama, url, govde, ld, v, tv)


# ---------- index.html / yasal.html'e eklenecek bloklar ----------
BAS_ISARET, SON_ISARET = "<!--seo:bas-->", "<!--seo:son-->"
LBAS, LSON = "<!--seo-linkler:bas-->", "<!--seo-linkler:son-->"
ANA_TITLE = f"{AD} · Gerçek İndirim, Fırsat, Kupon ve Fiyat Karşılaştırma"
BUYUK_MAGAZALAR = ("Trendyol", "Hepsiburada", "Amazon", "n11")


def ana_aciklama(magaza_adlari):
    """Ana sayfa açıklaması: mağaza adları veriden (yalnızca listede olanlar)."""
    var = [m for m in BUYUK_MAGAZALAR if m in magaza_adlari] or list(magaza_adlari)[:4]
    if len(var) > 1:
        mag = ", ".join(var[:-1]) + " ve " + de_eki(var[-1])
    elif var:
        mag = de_eki(var[0])
    else:
        mag = "online mağazalarda"
    adaylar = [
        f"{AD}: {mag} fiyatı gerçekten düşen ürünler, indirim kuponları ve fiyat karşılaştırma. "
        "İndirim, ürünün kendi fiyat geçmişine göre ölçülür.",
        f"{AD}: {mag} fiyatı gerçekten düşen ürünler ve indirim kuponları. İndirim, fiyat geçmişine göre ölçülür.",
        f"{AD}: fiyatı gerçekten düşen ürünler, indirim kuponları ve fiyat karşılaştırma. İndirim fiyat geçmişine göre ölçülür.",
    ]
    return ilk_uygun(adaylar, 160)


def blok_degistir(metin, bas, son, yeni, once):
    """bas..son arası bloğu yeniler; yoksa `once` dizesinden hemen önce ekler."""
    desen = re.compile(re.escape(bas) + r".*?" + re.escape(son), re.S)
    parca = bas + yeni + son
    if desen.search(metin):
        return desen.sub(lambda _: parca, metin, count=1)
    i = metin.find(once)
    return metin if i < 0 else metin[:i] + parca + " " + metin[i:]


def ana_ld(arama_var):
    site = {"@context": "https://schema.org", "@type": "WebSite", "@id": SITE + "/#site", "name": AD,
            "alternateName": ["Dusero", "Düşer O", "Düşer o", "dusero.com", "Düşero Fırsat"], "url": SITE + "/",
            "inLanguage": "tr-TR", "publisher": {"@id": SITE + "/#org"}}
    if arama_var:
        site["potentialAction"] = {"@type": "SearchAction",
                                   "target": {"@type": "EntryPoint", "urlTemplate": SITE + "/?q={search_term_string}"},
                                   "query-input": "required name=search_term_string"}
    return [
        {"@context": "https://schema.org", "@type": "Organization", "@id": SITE + "/#org", "name": AD,
         "alternateName": ["Dusero", "Düşer O", "dusero.com"], "slogan": SLOGAN,
         "url": SITE + "/", "logo": SITE + "/ikon-512.png", "sameAs": [TELEGRAM]},
        site,
    ]


def dogrulama_etiketleri():
    """seo/ayar.json'da doldurulan arama motoru doğrulama kodları; boşsa hiçbir şey."""
    etk = []
    for alan, ad in (("google_dogrulama", "google-site-verification"), ("bing_dogrulama", "msvalidate.01"),
                     ("yandex_dogrulama", "yandex-verification")):
        deger = str(AYAR.get(alan) or "").strip()
        m = re.search(r'content="([^"]+)"', deger)       # yanlışlıkla bütün <meta> etiketi yapıştırıldıysa
        deger = m.group(1) if m else deger
        if deger and re.fullmatch(r"[\w\-.:=+/]{4,200}", deger):
            etk.append(f'<meta name="{ad}" content="{e(deger)}">')
    return " ".join(etk)


def arama_destekli():
    """app.js açılışta ?q= parametresini arama kutusuna alıyorsa SearchAction eklenebilir."""
    try:
        js = open(os.path.join(KOK, "app.js"), encoding="utf-8").read()
    except OSError:
        return False
    return "dusero-q-param" in js or bool(re.search(r"""URLSearchParams\(location\.search\)\.get\(["']q["']\)""", js))


ANA_STIL = ('<style>.seo-linkler{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 16px;padding:0;list-style:none}'
            '.seo-linkler a{display:inline-block;padding:7px 12px;border:1px solid var(--cizgi-koyu);border-radius:999px;'
            'background:var(--kart);color:var(--murekkep);text-decoration:none;font-size:14px;font-weight:600}'
            '.seo-blok h2{font-size:18px;margin:0 0 4px}'
            '.seo-blok p{color:var(--gri-yazi);line-height:1.55;max-width:760px;margin:6px 0 16px}'
            '.seo-urunler{list-style:none;margin:8px 0 18px;padding:0;display:grid;'
            'grid-template-columns:repeat(auto-fill,minmax(300px,1fr));column-gap:22px}'
            '.seo-urunler li{display:flex;align-items:baseline;gap:8px;min-width:0;padding:7px 0;'
            'border-bottom:1px solid var(--cizgi);font-size:14px}'
            '.seo-urunler a{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;'
            'color:var(--murekkep);text-decoration:none;font-weight:600}.seo-urunler a:hover{text-decoration:underline}'
            '.seo-urunler b{white-space:nowrap}.seo-urunler span{white-space:nowrap;color:var(--soluk);font-size:12.5px}'
            '.seo-urunler i{font-style:normal;font-weight:800;color:var(--vurgu-yazi);white-space:nowrap}</style>')


def one_cikanlar_html(one_cikan):
    li = []
    for u in one_cikan:
        i = indirim(u)
        li.append(f'<li><a href="{e(urun_yolu(u))}">{e(u["baslik"])}</a>'
                  + (f'<i>%{i["oran"]}</i>' if i and i["oran"] > 0 else "")
                  + f'<b>{tl(u["fiyat"])}</b><span>{e(u.get("magaza_ad"))}</span></li>')
    return '<ol class="seo-urunler">' + "".join(li) + "</ol>"


def ana_sayfa_isle(tum_kat, tum_mag, one_cikan, magaza_adlari, guncelleme):
    yol = os.path.join(KOK, "index.html")
    if not os.path.exists(yol):
        return
    m = open(yol, encoding="utf-8").read()
    ilk = m
    m = re.sub(r"<title>.*?</title>", lambda _: f"<title>{e(ANA_TITLE)}</title>", m, count=1, flags=re.S)
    aciklama = ana_aciklama(magaza_adlari)
    m = re.sub(r'<meta name="description" content="[^"]*">', lambda _: f'<meta name="description" content="{e(aciklama)}">',
               m, count=1)
    m = re.sub(r'<meta property="og:image" content="[^"]*">\s*', "", m)  # göreli og:image yerine mutlak olan eklenir
    dog = dogrulama_etiketleri()
    bas = (f'<link rel="canonical" href="{SITE}/"> <meta name="robots" content="index, follow, max-image-preview:large"> '
           + (dog + " " if dog else "") +
           f'<meta property="og:type" content="website"> <meta property="og:site_name" content="{AD}"> '
           f'<meta property="og:locale" content="tr_TR"> <meta property="og:url" content="{SITE}/"> '
           f'<meta property="og:image" content="{KAPAK}"> <meta property="og:image:width" content="1200"> '
           f'<meta property="og:image:height" content="630"> <meta name="twitter:card" content="summary_large_image"> '
           f'<script type="application/ld+json">{ld_json(ana_ld(arama_destekli()))}</script>')
    m = blok_degistir(m, BAS_ISARET, SON_ISARET, bas, "</head>")
    one = ""   # ana sayfadaki "Bugünün öne çıkan indirimleri" bölümü (başlık + ürün listesi) kullanıcı isteğiyle kaldırıldı
    nedir = (f'<h2>{AD} nedir?</h2>'
             f'<p>{AD}, online mağazalarda fiyatı gerçekten düşen ürünleri takip eden bağımsız bir fiyat takip sitesidir; '
             f'sloganımız da adımızdan geliyor: “{SLOGAN}.” İndirimi mağazanın üstü çizili fiyatına göre değil, '
             'ürünün kendi fiyat geçmişine göre ölçer, aynı ürünü başka mağazalarda bulduğunda fiyatları yan yana '
             'gösterir ve paylaşılan <a href="/kuponlar/">indirim kuponlarını</a> kontrol ederek listeler. '
             f'<a href="/hakkinda/">{AD} nasıl çalışır?</a></p>')
    linkler = (f'<section class="bolum seo-blok" aria-labelledby="seo-kat-baslik">'
               + ANA_STIL + one +
               '<h2 id="seo-kat-baslik">Kategoriye göre indirimler</h2>' + link_listesi(tum_kat) +
               '<h2>Mağazaya göre indirimler</h2>' + link_listesi(tum_mag) + nedir + "</section>")
    m = blok_degistir(m, LBAS, LSON, linkler, "</main>")
    if m != ilk:
        open(yol, "w", encoding="utf-8").write(m)


def yasal_isle():
    yol = os.path.join(KOK, "yasal.html")
    if not os.path.exists(yol):
        return
    m = open(yol, encoding="utf-8").read()
    bas = (f'<link rel="canonical" href="{SITE}/yasal.html"> '
           '<meta name="description" content="Düşero yasal bilgiler, kişisel verilerin korunması (KVKK), '
           'satış ortaklığı bağlantıları ve iletişim bilgileri.">')
    yeni = blok_degistir(m, BAS_ISARET, SON_ISARET, bas, "</head>")
    if yeni != m:
        open(yol, "w", encoding="utf-8").write(yeni)


# ---------- ana akış ----------
def surum(desen=r"stil\.css\?v=([\w.\-]+)", varsayilan="1"):
    try:
        m = open(os.path.join(KOK, "index.html"), encoding="utf-8").read()
        r = re.search(desen, m)
        return r.group(1) if r else varsayilan
    except OSError:
        return varsayilan


def yaz(yol, icerik):
    tam = os.path.join(KOK, yol.strip("/"), "index.html") if yol.endswith("/") else os.path.join(KOK, yol.strip("/"))
    os.makedirs(os.path.dirname(tam), exist_ok=True)
    if os.path.exists(tam):
        with open(tam, encoding="utf-8") as f:
            if f.read() == icerik:
                return
    with open(tam, "w", encoding="utf-8") as f:
        f.write(icerik)


def eskileri_temizle(yazilan):
    """YONETILEN klasörlerde artık üretilmeyen sayfaları (index.html) siler, boşalan klasörleri kaldırır.
    Alt klasörler (sayfa numaraları: /indirimler/kitap/7/) de dahil."""
    silinen = 0
    for kok_ad in YONETILEN:
        kok = os.path.join(KOK, kok_ad)
        if not os.path.isdir(kok):
            continue
        for dizin, _, dosyalar in os.walk(kok, topdown=False):
            goreli = os.path.relpath(dizin, KOK).replace(os.sep, "/")
            url = "/" + goreli.strip("/") + "/"
            for f in dosyalar:
                if f == "index.html" and url in yazilan:
                    continue
                if f == "index.html" or f.endswith(".gz"):
                    os.remove(os.path.join(dizin, f))
                    silinen += 1
            try:
                if not os.listdir(dizin):
                    os.rmdir(dizin)
            except OSError:
                pass
    return silinen


def veri_oku():
    """veri.json + parça dosyaları (veri-1.json, veri-2.json …) — app.js ile aynı düzen."""
    veri = json.load(open(os.path.join(KOK, "veri.json"), encoding="utf-8"))
    hepsi = list(veri.get("urunler") or [])
    parcalar = veri.get("parcalar")
    adet = len(parcalar) if isinstance(parcalar, list) else int(parcalar or 0)
    for i in range(1, adet + 1):
        yol = os.path.join(KOK, f"veri-{i}.json")
        if not os.path.exists(yol):
            continue
        p = json.load(open(yol, encoding="utf-8"))
        hepsi.extend(p if isinstance(p, list) else (p.get("urunler") or []))
    gor, tekil = set(), []
    for u in hepsi:
        if not isinstance(u, dict) or u.get("id") in gor:
            continue
        gor.add(u.get("id"))
        tekil.append(u)
    return veri, tekil


def _uretici_ozeti():
    h = hashlib.sha1(open(os.path.abspath(__file__), "rb").read())
    try:
        h.update(open(os.path.join(SEO_DIZIN, "ayar.json"), "rb").read())
    except OSError:
        pass
    return h.hexdigest()[:12]


URETICI = _uretici_ozeti()



# ---------- SEO ekleri: kategori rehberi + SSS, marka sayfaları, kampanya sayfaları ----------
# Kategori rehberi: (alırken dikkat edilecekler, fiyat ne zaman düşer). Genel alışveriş bilgisi; veri iddiası içermez.
KAT_REHBER = {
    "kitap": ("Aynı kitabın farklı yayınevi baskıları ve ciltli/karton kapak seçenekleri ayrı ürün sayılır; karşılaştırırken "
              "ISBN, baskı ve sayfa sayısına bakın. Soru bankası ve test kitaplarında basım yılı önemlidir: eski baskı ucuz "
              "olsa da güncel müfredata uymayabilir.",
              "Kitaplarda fiyatlar genelde yayınevi kampanyalarında, okul dönemi öncesinde ve Kasım indirimlerinde düşer; "
              "kitap kampanyaları sık olduğu için acil değilse birkaç gün beklemek çoğu zaman işe yarar."),
    "ayakkabi": ("Ayakkabıda fiyat çoğu zaman numaraya göre değişir; düşük fiyat yalnızca birkaç numarada geçerli olabilir. "
                 "Model kodunu (ör. renk/stil kodu) kullanarak aynı ürünü mağazalar arasında karşılaştırın, iade ve değişim "
                 "koşullarını kontrol edin.",
                 "Spor ve günlük ayakkabılarda büyük düşüşler genelde sezon sonu indirimlerinde, Kasım indirimlerinde ve yeni "
                 "renk/model çıktığında eski modellerde görülür."),
    "giyim": ("Giyimde aynı ürün beden ve renge göre farklı fiyatlanabilir; listedeki fiyat sizin bedeninizde geçerli olmayabilir. "
              "Kumaş içeriğini ve beden tablosunu kontrol edin; mağazalar arası farkı model kodu ile karşılaştırın.",
              "Giyimde fiyatlar en çok sezon sonu (Ocak ve Temmuz civarı) indirimlerinde ve Kasım indirimlerinde düşer."),
    "kozmetik": ("Kozmetikte aynı ürünün ml/gram farkı birim fiyatı değiştirir; karşılaştırırken hacme bakın. Parfüm ve cilt "
                 "bakımında orijinallik önemlidir: yetkili satıcı ya da mağazanın kendi satışını tercih edin, son kullanma "
                 "tarihini kontrol edin.",
                 "Kozmetik ve parfümde fiyatlar özellikle Kasım indirimlerinde, Sevgililer Günü, Anneler Günü ve yılbaşı "
                 "dönemlerinde düşer; set ürünler bu dönemlerde öne çıkar."),
    "bakim": ("Şampuan, tıraş ve kişisel bakım ürünlerinde çoklu paketler birim fiyatı düşürebilir; adet ve ml başına fiyatı "
              "karşılaştırın. Tıraş makinesi gibi cihazlarda garanti ve yedek başlık fiyatını da hesaba katın.",
              "Kişisel bakımda fiyatlar dönemsel kampanyalarda ve market/kozmetik mağazalarının indirim günlerinde düşer."),
    "elektronik": ("Telefon, televizyon ve kulaklıkta aynı adla satılan farklı sürümler (hafıza, renk, ithalatçı/distribütör "
                   "garantisi) fiyatı değiştirir; karşılaştırırken model numarasına ve garanti türüne bakın.",
                   "Elektronikte fiyatlar genelde yeni model tanıtımlarından sonra eski modelde, Kasım indirimlerinde ve "
                   "yılbaşı döneminde düşer."),
    "spor": ("Spor ekipmanında ve sporcu gıdasında (protein tozu, kreatin) gram başına fiyatı ve son kullanma tarihini "
             "karşılaştırın; sporcu gıdalarında ithalatçı/yetkili satıcı bilgisine bakın.",
             "Spor ürünlerinde fiyatlar Ocak (yeni yıl hedefleri), sezon geçişleri ve Kasım indirimlerinde düşer."),
    "aksesuar": ("Çanta, saat, gözlük ve takıda aynı model farklı renklerde farklı fiyatlanabilir; orijinallik ve garanti "
                 "belgesini kontrol edin.",
                 "Aksesuarlarda fiyatlar Sevgililer Günü, Anneler Günü, yılbaşı ve sezon sonu indirimlerinde düşer."),
    "beyaz": ("Beyaz eşya ve küçük ev aletlerinde enerji sınıfı, kapasite ve garanti süresi fiyat kadar önemlidir. Kurulum ve "
              "teslimat ücretini, eski cihaz değişim kampanyalarını da hesaba katın.",
              "Beyaz eşyada fiyatlar genelde Kasım indirimlerinde, yılbaşı öncesinde ve markaların dönemsel kampanyalarında düşer."),
    "bilgisayar": ("Dizüstü bilgisayar ve donanımda işlemci nesli, RAM, depolama ve ekran özellikleri aynı adlı modelleri "
                   "birbirinden ayırır; karşılaştırırken tam model koduna bakın.",
                   "Bilgisayar ve donanımda fiyatlar okul dönemi, Kasım indirimleri ve yeni nesil ürünlerin çıkışından sonra düşer."),
    "saglik": ("Sağlık ürünlerinde (vitamin, takviye, ölçüm cihazı) son kullanma tarihine ve ürünün yetkili satıcıdan "
               "gelip gelmediğine dikkat edin. Bu sayfa fiyat bilgisi verir; sağlıkla ilgili kararlar için hekiminize danışın.",
               "Sağlık ve takviye ürünlerinde fiyatlar dönemsel kampanyalarda ve çoklu paket indirimlerinde düşer."),
    "hobi": ("Hobi ürünlerinde set içeriği (parça sayısı, aksesuarlar) fiyatı değiştirir; karşılaştırırken paket içeriğine bakın.",
             "Hobi ürünlerinde fiyatlar yılbaşı, Kasım indirimleri ve yarıyıl tatili öncesinde düşer."),
    "kirtasiye": ("Kırtasiyede adet ve paket boyutu birim fiyatı belirler; aynı ürünün tekli ve çoklu paketlerini karşılaştırın.",
                  "Kırtasiyede fiyatlar okula dönüş (Ağustos–Eylül) ve yarıyıl dönemlerinde hareketlenir."),
    "bebek": ("Bebek bezi ve mamada beden/numara ve paket adedi birim fiyatı değiştirir; adet başına fiyatı karşılaştırın. "
              "Oyuncaklarda yaş uyarısına ve güvenlik işaretlerine dikkat edin.",
              "Bebek ürünlerinde fiyatlar dönemsel kampanyalarda ve çoklu paket indirimlerinde düşer; oyuncaklarda yılbaşı "
              "ve Kasım indirimleri öne çıkar."),
    "oyun": ("Konsol ve oyunlarda fiziksel/dijital sürüm, bölge ve Türkçe dil desteği fiyatı değiştirir; ürün açıklamasını "
             "kontrol edin.",
             "Oyun ve konsollarda fiyatlar Kasım indirimlerinde, yılbaşında ve yeni oyunların çıkışından birkaç ay sonra düşer."),
    "gida": ("Gıda ve içecekte gram/litre başına fiyatı ve son kullanma tarihini karşılaştırın; çoklu paketler her zaman "
             "daha ucuz değildir.",
             "Gıdada fiyatlar market kampanyalarında ve çoklu alım indirimlerinde düşer; genel enflasyon nedeniyle uzun "
             "süre beklemek her zaman avantajlı değildir."),
    "oto": ("Oto aksesuar, lastik ve scooterda uyumluluk (araç modeli, ebat) ve garanti en önemli kontrollerdir; lastikte "
            "üretim tarihine bakın.",
            "Lastik ve oto ürünlerinde fiyatlar mevsim geçişlerinden önce (yaz/kış lastiği) ve Kasım indirimlerinde hareketlenir."),
    "yapi": ("El aletleri ve bahçe ürünlerinde akü/şarj cihazının pakete dahil olup olmadığı fiyatı ciddi değiştirir; "
             "karşılaştırırken set içeriğine bakın.",
             "Yapı market ve bahçe ürünlerinde fiyatlar bahar ve sezon sonu kampanyalarında düşer."),
    "evcil": ("Mama ve kumda kilogram başına fiyatı karşılaştırın; büyük paketler genelde daha avantajlıdır ama son kullanma "
              "tarihine dikkat edin.",
              "Evcil hayvan ürünlerinde fiyatlar dönemsel kampanyalarda ve çoklu paket indirimlerinde düşer."),
    "temizlik": ("Deterjan ve kâğıt ürünlerinde yıkama/rulo/yaprak başına fiyatı karşılaştırın; büyük paketler her zaman "
                 "ucuz değildir.",
                 "Temizlik ve kâğıt ürünlerinde fiyatlar market kampanyalarında ve çoklu alım indirimlerinde düşer."),
    "ev": ("Mutfak gereçleri, ev tekstili ve mobilyada ölçü, malzeme ve set içeriği aynı adlı ürünleri ayırır; mobilyada "
           "kurulum ve teslimat koşullarını kontrol edin.",
           "Ev ve mutfak ürünlerinde fiyatlar Kasım indirimleri, yılbaşı, Anneler Günü ve sezon sonu kampanyalarında düşer."),
}

# Marka sayfaları: (görünen ad, başlığın başında aranacak yazımlar). Kitap kategorisi markaya bölünmez.
MARKALAR = [
    ("Adidas", ["adidas"]), ("Nike", ["nike"]), ("Puma", ["puma"]), ("Asics", ["asics"]), ("New Balance", ["new balance"]),
    ("Skechers", ["skechers"]), ("Converse", ["converse"]), ("Vans", ["vans"]), ("Reebok", ["reebok"]),
    ("Under Armour", ["under armour"]), ("Hummel", ["hummel"]), ("Kinetix", ["kinetix"]), ("Lumberjack", ["lumberjack"]),
    ("Salomon", ["salomon"]), ("Columbia", ["columbia"]), ("Crocs", ["crocs"]), ("Slazenger", ["slazenger"]),
    ("Mavi", ["mavi"]), ("Koton", ["koton"]), ("U.S. Polo Assn.", ["u.s. polo", "us polo"]), ("Lacoste", ["lacoste"]),
    ("Tommy Hilfiger", ["tommy hilfiger"]), ("Calvin Klein", ["calvin klein"]), ("Levi's", ["levi's", "levis"]),
    ("Penti", ["penti"]), ("DeFacto", ["defacto"]), ("Pierre Cardin", ["pierre cardin"]), ("Colin's", ["colin's"]),
    ("Samsung", ["samsung"]), ("Apple", ["apple", "iphone", "ipad", "airpods", "macbook"]), ("Xiaomi", ["xiaomi", "redmi"]),
    ("Huawei", ["huawei"]), ("Honor", ["honor"]), ("Sony", ["sony"]), ("Lenovo", ["lenovo"]), ("Asus", ["asus"]),
    ("HP", ["hp"]), ("MSI", ["msi"]), ("Logitech", ["logitech"]), ("JBL", ["jbl"]), ("TCL", ["tcl"]), ("LG", ["lg"]),
    ("Casper", ["casper"]), ("Nintendo", ["nintendo"]), ("Philips", ["philips"]), ("Braun", ["braun"]),
    ("Dyson", ["dyson"]), ("Roborock", ["roborock"]), ("Dreame", ["dreame"]), ("Bosch", ["bosch"]), ("Grundig", ["grundig"]),
    ("Tefal", ["tefal"]), ("Arzum", ["arzum"]), ("Karaca", ["karaca"]), ("English Home", ["english home"]),
    ("Madame Coco", ["madame coco"]), ("Yataş", ["yataş", "yatas"]), ("Avène", ["avene", "avène", "eau thermale avene"]),
    ("La Roche-Posay", ["la roche-posay", "la roche posay"]), ("Bioderma", ["bioderma"]), ("Vichy", ["vichy"]),
    ("CeraVe", ["cerave"]), ("Neutrogena", ["neutrogena"]), ("Garnier", ["garnier"]), ("Nivea", ["nivea"]),
    ("L'Oréal Paris", ["l'oreal", "l'oréal", "loreal"]), ("Maybelline", ["maybelline"]), ("Flormar", ["flormar"]),
    ("Kérastase", ["kerastase", "kérastase"]), ("Sebamed", ["sebamed"]), ("Eucerin", ["eucerin"]), ("Clinique", ["clinique"]),
    ("Estée Lauder", ["estee lauder", "estée lauder"]), ("Giorgio Armani", ["giorgio armani", "armani"]),
    ("Burberry", ["burberry"]), ("Givenchy", ["givenchy"]), ("Versace", ["versace"]), ("Yves Rocher", ["yves rocher"]),
    ("Gillette", ["gillette"]), ("Züber", ["züber", "zuber"]), ("Nutraxin", ["nutraxin"]), ("Molfix", ["molfix"]),
    ("Lego", ["lego"]), ("Stanley", ["stanley"]), ("Casio", ["casio"]),
]
MARKA_ESIK = 15          # bu kadar ürünü olmayan markaya sayfa açılmaz
MARKA_BLOK = 30          # sayfaların altındaki "Markalara göre indirimler" listesinde en fazla marka
MARKA_LINKLER = []       # main() doldurur; alt_bloklar() okur


def _marka_desenleri():
    d = []
    for ad, yazimlar in MARKALAR:
        for y in yazimlar:
            d.append((kucuk(y), ad))
    return sorted(d, key=lambda x: -len(x[0]))   # uzun yazım önce (new balance > ...)


_MARKA_DESEN = None


def marka_slug(ad):
    """Marka sayfası adresi: aksanlı harfler sadeleşir (Avène → avene, Kérastase → kerastase, L'Oréal → l-oreal)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", kucuk(ad).translate(_TR_HARF))
    return slug("".join(c for c in s if not unicodedata.combining(c)))


def marka_bul(u):
    """Ürün başlığının ilk kelimelerinden bilinen markayı bulur; bulamazsa None. Kitaplar markaya bağlanmaz."""
    global _MARKA_DESEN
    if (u.get("kategori") or "") == "kitap":
        return None
    if _MARKA_DESEN is None:
        _MARKA_DESEN = _marka_desenleri()
    b = " " + " ".join(kucuk(u.get("baslik")).split()) + " "
    bas = b[:60]
    for y, ad in _MARKA_DESEN:
        i = bas.find(" " + y)
        if 0 <= i <= 1 and bas[i + 1 + len(y):i + 2 + len(y)] in (" ", "-", ",", ""):
            return ad
    return None


def sss_html(sss, baslik="Sık sorulan sorular"):
    if not sss:
        return ""
    return ('<section class="seo-blok seo-sss"><h2>' + e(baslik) + "</h2>" + "".join(
        f"<h3>{e(s)}</h3><p>{e(c)}</p>" for s, c in sss) + "</section>")


def sss_ld(sss):
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": s, "acceptedAnswer": {"@type": "Answer", "text": c}}
                           for s, c in sss]}


def magaza_dagilimi(ls, en_fazla=3):
    say = {}
    for u in ls:
        ad = u.get("magaza_ad") or u.get("magaza")
        if ad:
            say[ad] = say.get(ad, 0) + 1
    return sorted(say.items(), key=lambda x: -x[1])[:en_fazla]


def sonraki_kampanya_metni(kmp):
    gelen = [k for k in kmp if not k["suruyor"]]
    suren = [k for k in kmp if k["suruyor"]]
    p = []
    if suren:
        p.append(f"Şu an {suren[0]['ad']} sürüyor (son gün {tarih_gun(suren[0]['bit'])}).")
    if gelen:
        p.append(f"Sıradaki dönem {gelen[0]['ad']}: {tarih_gun(gelen[0]['bas'])}.")
    return " ".join(p)


def kategori_sss(ad, k, ls, nd, ucuz_sayi, kmp):
    dag = magaza_dagilimi(ls)
    rehber = KAT_REHBER.get(k)
    sss = [(f"{ad} indirimleri gerçek mi?",
            f"{AD} bu kategoride {len(ls)} ürünün fiyatını takip ediyor; şu an "
            + (f"{nd} üründe ürünün kendi fiyat geçmişine göre gerçek fiyat düşüşü var. " if nd else
               "fiyat geçmişine göre ölçülmüş bir düşüş yok. ") + KURAL_KISA)]
    if dag:
        sss.append((f"{ad} ürünlerinde en çok fırsat hangi mağazada?",
                    "Takip edilen ürün sayısına göre: " + ", ".join(f"{m} ({n} ürün)" for m, n in dag) + ". "
                    + (f"{ucuz_sayi} ürün, karşılaştırılan mağazaların en ucuzunda satılıyor; ürün sayfasında mağazaların "
                       "fiyatları yan yana görünür." if ucuz_sayi else
                       "Aynı ürün başka mağazada da bulunduğunda ürün sayfasında fiyatlar yan yana gösterilir.")))
    if rehber:
        sss.append((f"{ad} fiyatları ne zaman düşer?", rehber[1] + (" " + sonraki_kampanya_metni(kmp) if kmp else "")))
    sss.append((f"{ad} fiyatı düşünce nasıl haber alırım?",
                f"Gerçek fiyat düşüşleri {AD} Telegram kanalında paylaşılır; ürünü favorilere ekleyerek {AD}'da da "
                "takip edebilirsiniz. Satın almadan önce mağazadaki son fiyatı kontrol edin."))
    return sss


def rehber_html(ad, k):
    r = KAT_REHBER.get(k)
    if not r:
        return ""
    return f'<section class="seo-blok"><h2>{e(ad)} alırken nelere dikkat etmeli?</h2><p>{e(r[0])}</p></section>'


# Kampanya sayfaları (/kampanyalar/<ad>-<yıl>/): süren ve yakında başlayacak dönemler
KMP_ON_GUN = 45          # başlangıcına bu kadar gün kalan kampanyaya sayfa açılır
KMP_IPUCU = {
    "yilbasi": "Yılbaşı döneminde hediye kategorileri (parfüm, kozmetik setleri, elektronik, oyuncak) öne çıkar. Kargo "
               "yoğunluğu nedeniyle yılbaşından önce teslim almak istediğiniz ürünleri erken sipariş edin.",
    "kasim": "Kasım indirimlerinde (Black Friday dahil) bazı ürünlerin fiyatı kampanyadan hemen önce yükseltilip “indirim” diye "
             "sunulabilir. Bu yüzden mağazanın üstü çizili fiyatına değil, ürünün fiyat geçmişine bakın.",
    "sevgililer": "Sevgililer Günü'nde parfüm, takı, saat ve kozmetik setlerinde kampanyalar yoğunlaşır; teslimat tarihini "
                  "14 Şubat'tan önceye göre seçin.",
    "anneler": "Anneler Günü öncesinde kozmetik, parfüm, küçük ev aletleri ve aksesuarlarda kampanyalar artar; set ürünlerde "
               "içerik ve birim fiyatı karşılaştırın.",
    "babalar": "Babalar Günü öncesinde tıraş makineleri, saat, elektronik ve giyimde kampanyalar artar.",
    "11-11": "11.11 tek günlük bir indirim günüdür; sepet kuponları ve saatli fırsatlar öne çıkar. Ürünün önceki fiyatını "
             "fiyat geçmişinden kontrol edin.",
}


def kampanya_yolu(k):
    return f"/kampanyalar/{slug(k['ad'])}-{k['bas'][:4]}/"


def kampanya_sayfasi_uygun(k, an):
    return k["suruyor"] or k["b"] - an <= KMP_ON_GUN * GUN


def kampanya_ipucu(k):
    s = slug(k["ad"])
    for on, metin in KMP_IPUCU.items():
        if s.startswith(on):
            return metin
    return ""


def kampanya_sayfasi_html(k, kac_urunler, kupon_magaza, kupon_yol, an, guncelleme, v, tv, tum_kat, tum_mag):
    yil = k["bas"][:4]
    ad = k["ad"]
    yol = kampanya_yolu(k)
    url = SITE + yol
    bas_y, bit_y = tarih_gun(k["bas"], True), tarih_gun(k["bit"], True)
    tarih = bas_y if k["bas"] == k["bit"] else f"{bas_y} – {bit_y}"
    if k["suruyor"]:
        durum = f"{ad} şu an sürüyor; son gün {bit_y}."
    else:
        kalan = max(1, math.ceil((k["b"] - an) / GUN))
        durum = f"{ad} {bas_y} tarihinde başlıyor ({kalan} gün kaldı)."
    h1 = f"{ad} {yil}: Tarihler, Kuponlar ve Gerçek İndirimler"
    baslik = ilk_uygun([f"{ad} {yil}: Ne Zaman, Hangi Ürünler Gerçekten İndirimde? | {AD}",
                        f"{ad} {yil}: Tarihler ve Gerçek İndirimler | {AD}", f"{ad} {yil} | {AD}"], 70)
    aciklama = ilk_uygun([f"{ad} {yil} tarihleri ({tarih}), mağazaların kupon kodları ve fiyatı gerçekten düşen ürünler. "
                          "İndirim, ürünün fiyat geçmişine göre ölçülür.",
                          f"{ad} {yil} tarihleri ({tarih}), kupon kodları ve gerçek indirimler."], 160)
    kirinti = [("Ana sayfa", "/"), ("Kampanyalar", "/kampanyalar/"), (f"{ad} {yil}", yol)]
    ipucu = kampanya_ipucu(k)
    urunler = kac_urunler[:24]
    liste = ""
    if urunler:
        liste = (f'<section class="seo-blok seo-ust"><h2>Şu an fiyatı gerçekten düşen ürünler</h2>'
                 f'<p>{AD}\'nun kendi fiyat kayıtlarına göre en çok düşen ürünler; liste her saat yenilenir.</p></section>'
                 f'<div class="izgara">{"".join(kart(u) for u in urunler)}</div>'
                 '<p class="seo-tumu"><a class="dugme turuncu" href="/kacirilmaz-firsatlar/">Tüm kaçırılmaz fırsatlar</a></p>')
    kpn = ""
    if kupon_magaza:
        kpn = ('<section class="seo-blok"><h2>Mağazaların güncel kupon kodları</h2><ul class="seo-linkler">' + "".join(
            f'<li><a href="{kupon_yol[m]}">{e(m)}: {len(l)} kod</a></li>'
            for m, l in sorted(kupon_magaza.items(), key=lambda x: -len(x[1])) if m in kupon_yol) + "</ul></section>")
    sss = [(f"{ad} {yil} ne zaman?", f"{ad} {yil}: {tarih}. " + durum),
           ((f"{ad} gerçek mi?" if kucuk(ad).endswith("indirimleri") else f"{ad} indirimleri gerçek mi?"),
            "Kampanya dönemlerinde mağazaların gösterdiği indirimin hepsi gerçek değildir. " + KURAL_KISA
            + f" {AD} yalnızca ürünün kendi fiyat geçmişine göre düşen fiyatları “gerçek indirim” olarak işaretler."),
           (f"{ad} döneminde en iyi fiyatı nasıl yakalarım?",
            (ipucu + " " if ipucu else "") + "Ürün sayfasında aynı ürünün diğer mağazalardaki fiyatlarına bakın ve "
            f"fiyat düştüğünde haber almak için {AD} Telegram kanalına katılın.")]
    ld = [kirinti_ld(kirinti),
          {"@context": "https://schema.org", "@type": "CollectionPage", "name": h1, "description": aciklama, "url": url,
           "inLanguage": "tr-TR", "dateModified": iso(guncelleme),
           "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}},
          sss_ld(sss)]
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html(kirinti, yol)}</nav>
<h1>{e(h1)}</h1>
<p class="seo-giris">{e(durum)} Bu sayfada {e(ad)} döneminin tarihleri, mağazaların şu an geçerli kupon kodları ve {AD}'nun fiyat geçmişine göre gerçekten ucuzlayan ürünler yer alır. {e(ipucu)}</p>
<p class="seo-zaman">Son güncelleme: {tarih_yazi(guncelleme)} · Tarihler: {e(tarih)}</p>
{liste}{kpn}{sss_html(sss)}
<p class="seo-tumu"><a class="dugme ikincil" href="/kampanyalar/">Tüm kampanya takvimi</a></p>
{alt_bloklar(tum_kat, tum_mag, yol)}"""
    return cerceve(baslik, aciklama, url, govde, ld, v, tv)


def marka_dizini_html(marka_sayfa, guncelleme, v, tv, tum_kat, tum_mag):
    yol = "/marka/"
    url = SITE + yol
    baslik = f"Markalara Göre İndirimler ve En Ucuz Fiyatlar | {AD}"
    aciklama = kisalt(f"Markalara göre indirimler: {len(marka_sayfa)} markanın tüm mağazalardaki ürünleri, gerçek fiyat "
                      "düşüşleri ve en ucuz mağaza. İndirim, ürünün fiyat geçmişine göre ölçülür.", 160)
    kirinti = [("Ana sayfa", "/"), ("Markalar", yol)]
    liste = '<ul class="seo-linkler">' + "".join(
        f'<li><a href="{x["yol"]}">{e(x["kisa"])} ({len(x["urunler"])})</a></li>' for x in marka_sayfa) + "</ul>"
    ld = [kirinti_ld(kirinti),
          {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Markalara Göre İndirimler",
           "description": aciklama, "url": url, "inLanguage": "tr-TR", "dateModified": iso(guncelleme),
           "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}}]
    govde = f"""<nav class="seo-yol" aria-label="Sayfa yolu">{kirinti_html(kirinti, yol)}</nav>
<h1>Markalara Göre İndirimler</h1>
<p class="seo-giris">Bir markanın Trendyol, Hepsiburada, Amazon, n11 ve diğer mağazalardaki ürünleri tek sayfada: fiyatı gerçekten düşenler önce, aynı ürün başka mağazada daha ucuzsa en ucuz mağaza. Parantez içindeki sayı, {AD}'nun o markada takip ettiği ürün sayısıdır.</p>
<p class="seo-zaman">Son güncelleme: {tarih_yazi(guncelleme)} · {len(marka_sayfa)} marka</p>
<section class="seo-blok seo-ust">{liste}</section>
{alt_bloklar(tum_kat, tum_mag, yol)}"""
    return cerceve(baslik, aciklama, url, govde, ld, v, tv)


def kars_tekillestir(ls):
    """Aynı ürünün farklı mağazalardaki kayıtları karşılaştırma listesinde bir kez görünsün
    (ilk görülen, yani sıralamada önde olan kalır)."""
    gor, sonuc = set(), []
    for u in ls:
        k = u.get("_k") or {}
        a1 = tuple(sorted((str(x.get("m") or x.get("mk") or "").lower(), round(x["f"])) for x in k.get("l") or []))
        a2 = urun_kisa_ad(u.get("baslik"))
        if (a1 and a1 in gor) or a2 in gor:
            continue
        if a1:
            gor.add(a1)
        gor.add(a2)
        sonuc.append(u)
    return sonuc


def gerek_yok():
    """Ana sayfada SEO bloğu duruyor ve sitemap son 55 dakikada yenilendiyse çalışmaya gerek yok."""
    try:
        ana = open(os.path.join(KOK, "index.html"), encoding="utf-8").read()
        sm = open(os.path.join(KOK, "sitemap.xml"), encoding="utf-8").read()
        if f"<!-- uretici:{URETICI} -->" not in sm:      # üretici kodu ya da ayarı değiştiyse her zaman yeniden üret
            return False
        r = re.search(r"<lastmod>([^<]+)</lastmod>", sm)
        son = datetime.fromisoformat(r.group(1)).timestamp() if r else 0
    except (OSError, ValueError):
        return False
    return BAS_ISARET in ana and LBAS in ana and time.time() - son < 55 * 60


def magaza_listesi_metni(adlar, en_fazla=4, ve_digerleri=False):
    """Veride bulunan büyük mağazalar: "Trendyol, Hepsiburada, Amazon ve n11" ya da (ve_digerleri)
    "Trendyol, Hepsiburada, Amazon, n11 ve diğer mağazalar"."""
    var = [m for m in BUYUK_MAGAZALAR if m in adlar] or list(adlar)[:en_fazla]
    if not var:
        return ""
    if ve_digerleri:
        return ", ".join(var) + " ve diğer mağazalar"
    return (", ".join(var[:-1]) + " ve " + var[-1]) if len(var) > 1 else var[0]


# ---------------------------------------------------------------------------------------------------------------
# Aktüel sayfaları (24.12.2026): /aktuel/ ve /aktuel/<market>/
#   Ana sayfadaki Aktüel penceresinin kendi adresi yoktu (dusero.com/#aktuel, içerik sonradan yükleniyor); Google
#   göremiyordu. Bu sayfalar ANA SAYFANIN KENDİSİDİR (index.html kopyası): adres açılınca Aktüel penceresi açık ve
#   market seçili gelir; ürün listesi ayrıca sayfanın kaynağında düz yazı olarak durur (market.json'dan).
#   Ayrı tasarım yoktur; ana sayfa değişince bu sayfalar da bir sonraki üretimde aynı olur.
AKTUEL_URUN_EN_AZ = 5        # bu kadar ürünü olmayan katalog sayfaya girmez
AKTUEL_KATALOG_URUN = 200    # bir katalogdan sayfaya yazılan en fazla ürün
AKTUEL_GUN = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AKTUEL_STIL = ('<style>.akt-seo h2{margin:18px 0 6px}.akt-seo h3{margin:16px 0 6px;font-size:1rem}'
               '.akt-seo ul.akt-urun{columns:260px;column-gap:24px;margin:0 0 8px;padding:0;list-style:none}'
               '.akt-seo ul.akt-urun li{break-inside:avoid;padding:5px 0;border-bottom:1px solid rgba(0,0,0,.08);'
               'display:flex;justify-content:space-between;gap:12px;font-size:.92rem}'
               '.akt-seo ul.akt-urun b{white-space:nowrap}.akt-seo .akt-not{font-size:.85rem;opacity:.8}</style>')


def aktuel_oku(an):
    """market.json → süren ya da yaklaşan, ürün listesi olan, ülke geneli zincir katalogları (başlangıç gününe göre)."""
    try:
        with open(os.path.join(KOK, "market.json"), encoding="utf-8") as f:
            veri = json.load(f)
    except (OSError, ValueError):
        return []
    bugun = datetime.fromtimestamp(an, TR).strftime("%Y-%m-%d")
    bolgesel = set((veri.get("bolgeler") or {}).keys())
    sonuc = []
    for k in veri.get("kampanyalar") or []:
        t = [x for x in (k.get("tarihler") or []) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x))]
        urun = [u for u in (k.get("urunler") or []) if isinstance(u, list) and len(u) >= 2 and u[0] and u[1]]
        if not t or not k.get("market") or k["market"] in bolgesel or len(urun) < AKTUEL_URUN_EN_AZ:
            continue
        # tek günlük katalog (BİM "22 Aralık Salı") o hafta boyunca rafta kalır: 6 gün sonrasına dek gösterilir
        son = t[-1] if len(t) > 1 else (datetime.fromisoformat(t[0]) + timedelta(days=6)).strftime("%Y-%m-%d")
        if son < bugun:
            continue
        sonuc.append(dict(k, tarihler=t, urunler=urun[:AKTUEL_KATALOG_URUN], _adet=len(urun)))
    # önce bugün ve sonrası başlayanlar (en yakın önce), sonra daha önce başlamış olanlar (en yeni önce)
    ileri = sorted((k for k in sonuc if k["tarihler"][0] >= bugun), key=lambda k: (k["tarihler"][0], k["market"]))
    geri = sorted((k for k in sonuc if k["tarihler"][0] < bugun), key=lambda k: k["tarihler"][0], reverse=True)
    return ileri + geri


def aktuel_tarih(t):
    """["2026-12-22"] → "22 Aralık Salı"; ["2026-12-19","2026-12-25"] → "19–25 Aralık"."""
    a, b = datetime.fromisoformat(t[0]), datetime.fromisoformat(t[-1])
    if a == b:
        return f"{a.day} {AYLAR[a.month - 1]} {AKTUEL_GUN[a.weekday()]}"
    if a.month == b.month:
        return f"{a.day}–{b.day} {AYLAR[a.month - 1]}"
    return f"{a.day} {AYLAR[a.month - 1]} – {b.day} {AYLAR[b.month - 1]}"


def aktuel_katalog_basligi(k):
    """Haber sitesinden gelen katalogda haber başlığı yerine sade başlık (site/market.js katBaslik ile aynı kural)."""
    b = str(k.get("baslik") or "")
    if k.get("tur") != "katalog":
        return b
    harf = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü]", b)
    buyuk = re.findall(r"[A-ZÇĞİÖŞÜ]", b)
    if re.search(r"[?!]", b) or (harf and len(buyuk) / len(harf) > 0.6):
        return f"{k['market']} {aktuel_tarih(k['tarihler'])} aktüel kataloğu"
    bas = b.split(":")[0].strip()
    b = bas if len(b) > 60 and 6 <= len(bas) <= 45 else b
    return b if kucuk(k["market"]) in kucuk(b) else f"{k['market']} · {b}"


def aktuel_marketleri(kataloglar):
    """[(ad, yol, katalog sayısı, ürün sayısı)] — sayfası açılacak marketler, ürün sayısına göre."""
    m = {}
    for k in kataloglar:
        a = m.setdefault(k["market"], [0, 0])
        a[0] += 1
        a[1] += k["_adet"]
    return sorted(((ad, f"/aktuel/{slug(ad)}/", n, u) for ad, (n, u) in m.items()), key=lambda x: -x[3])


def aktuel_bolum(market, kataloglar, marketler, guncelleme):
    """Sayfanın kaynağında duran düz liste (ana sayfanın altında, kategori bağlantılarının üstünde görünür)."""
    ad = f"{market} aktüel ürünler" if market else "Marketlerin aktüel ürünleri"
    p = [f'<section class="bolum seo-blok akt-seo" aria-labelledby="akt-seo-baslik">{AKTUEL_STIL}',
         f'<h2 id="akt-seo-baslik">{e(ad)} ve fiyatları</h2>',
         f'<p>{e(market or "BİM, A101, ŞOK, Migros ve diğer marketler")} için şu an rafta olan ve bu hafta satışa çıkacak '
         f'aktüel ürünler, katalog fiyatlarıyla. Liste gün içinde yenilenir. Son güncelleme: {e(tarih_yazi(guncelleme))}.</p>']
    for k in kataloglar:
        p.append(f'<h3>{e(aktuel_katalog_basligi(k))} <small>· {e(aktuel_tarih(k["tarihler"]))} · {k["_adet"]} ürün</small></h3>')
        p.append('<ul class="akt-urun">' + "".join(
            f'<li><span>{e(u[0])}</span><b>{e(u[1])}</b></li>' for u in k["urunler"]) + "</ul>")
    diger = [(a, y) for a, y, _n, _u in marketler if a != market]
    if diger or market:
        p.append("<h3>Diğer marketlerin aktüelleri</h3>" + link_listesi(
            ([{"kisa": "Tüm marketler", "yol": "/aktuel/"}] if market else [])
            + [{"kisa": f"{a} aktüel", "yol": y} for a, y in diger]))
    p.append('<p class="akt-not">Fiyatlar marketin kendi aktüel duyurusundaki ya da kataloğu yayımlayan haber '
             f'sitesindeki fiyatlardır; şubeye göre değişebilir, stoklarla sınırlıdır. {AD} satış yapmaz.</p></section>')
    return "".join(p)


def aktuel_sayfasi(ana, market, kataloglar, marketler, guncelleme):
    """index.html kopyası: kendi başlığı/adresi, kaynağında ürün listesi, açılışta Aktüel penceresi (market seçili)."""
    yol = f"/aktuel/{slug(market)}/" if market else "/aktuel/"
    ilk = kataloglar[0]
    urun = sum(k["_adet"] for k in kataloglar)
    if market:
        baslik = f"{market} Aktüel Ürünler: {aktuel_tarih(ilk['tarihler'])} Kataloğu ve Fiyatları | {AD}"
        aciklama = kisalt(f"{market} aktüel ürünler kataloğu: {len(kataloglar)} katalogda {urun} ürün, fiyatlarıyla. "
                          f"Bu hafta {market}'de hangi ürünler var, kaç TL? Liste her gün güncellenir.", 158)
        h1 = f"{market} aktüel ürünler ve bu haftanın kataloğu · "
    else:
        adlar = ", ".join(a for a, _y, _n, _u in marketler[:4])
        baslik = f"Aktüel Ürünler Bu Hafta: {adlar} Katalogları | {AD}"
        aciklama = kisalt(f"{adlar} aktüel katalogları tek sayfada: {urun} ürün, fiyatlarıyla. "
                          "Bugün rafta olanlar ve bu hafta satışa çıkacaklar; liste her gün güncellenir.", 158)
        h1 = "Marketlerin aktüel ürünleri ve bu haftanın katalogları · "
    m = ana
    m = re.sub(r"<head([^>]*)>", lambda x: f'<head{x.group(1)}><base href="/">', m, count=1)
    m = re.sub(r"<title>.*?</title>", lambda _: f"<title>{e(baslik)}</title>", m, count=1, flags=re.S)
    m = re.sub(r'<meta name="description" content="[^"]*">',
               lambda _: f'<meta name="description" content="{e(aciklama)}">', m, count=1)
    m = re.sub(r'<meta property="og:(title|description)" content="[^"]*">',
               lambda x: f'<meta property="og:{x.group(1)}" content="{e(baslik if x.group(1) == "title" else aciklama)}">', m)
    kirinti = [(AD, "/"), ("Aktüel", "/aktuel/")] + ([(market, yol)] if market else [])
    ld = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": i + 1, "name": a, "item": SITE + y} for i, (a, y) in enumerate(kirinti)]},
          {"@context": "https://schema.org", "@type": "ItemList", "name": baslik, "numberOfItems": urun,
           "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": f"{u[0]} · {u[1]}"}
                               for i, u in enumerate(ilk["urunler"][:30])]}]
    bas = (f'<link rel="canonical" href="{SITE}{yol}"> <meta name="robots" content="index, follow, max-image-preview:large"> '
           f'<meta property="og:type" content="website"> <meta property="og:site_name" content="{AD}"> '
           f'<meta property="og:locale" content="tr_TR"> <meta property="og:url" content="{SITE}{yol}"> '
           f'<meta property="og:image" content="{KAPAK}"> <meta name="twitter:card" content="summary_large_image"> '
           f'<script type="application/ld+json">{ld_json(ld)}</script>'
           # adres çubuğuna #aktuel eklenir: market.js pencereyi kendisi açar; sonra o marketin çipi seçilir
           '<script>(function(){if(location.hash)return;try{history.replaceState(history.state,"",location.pathname+'
           'location.search+"#aktuel")}catch(e){location.hash="aktuel"}var m=' + json.dumps(market or "", ensure_ascii=False)
           + ',n=0;if(!m)return;var t=setInterval(function(){var b=document.querySelector(\'#mk-katman [data-umarket="\'+m+\'"]\');'
           'if(b){clearInterval(t);if(b.getAttribute("aria-pressed")!=="true")b.click()}else if(++n>80)clearInterval(t)},150)})();'
           '</script>')
    m = blok_degistir(m, BAS_ISARET, SON_ISARET, bas, "</head>")
    m = m.replace('<span class="sr">Düşero: fiyatı gerçekten düşen ürünler · </span>', f'<span class="sr">{e(h1)}</span>', 1)
    bolum = aktuel_bolum(market, kataloglar, marketler, guncelleme)
    i = m.find(LBAS)
    i = i if i >= 0 else m.find("</main>")
    return yol, (m if i < 0 else m[:i] + bolum + " " + m[i:])


def aktuel_sayfalari(an, guncelleme, yaz_=True):
    """{yol: html} — ana sayfa işlendikten SONRA yazılır (kopyası olduğu için). yaz_=False: yalnız adresler."""
    kataloglar = aktuel_oku(an)
    if not kataloglar:
        return {}
    marketler = aktuel_marketleri(kataloglar)
    if not yaz_:
        return {y: None for y in ["/aktuel/"] + [m[1] for m in marketler]}
    try:
        with open(os.path.join(KOK, "index.html"), encoding="utf-8") as f:
            ana = f.read()
    except OSError:
        return {}
    sayfalar = dict([aktuel_sayfasi(ana, None, kataloglar, marketler, guncelleme)])
    for ad, _yol, _n, _u in marketler:
        sayfalar.update([aktuel_sayfasi(ana, ad, [k for k in kataloglar if k["market"] == ad], marketler, guncelleme)])
    return sayfalar


# İndirim kodu sayfaları (25.12.2026): /indirim-kodu/<mağaza>/
#   "trendyol indirim kodu" gibi aramalar için mağaza başına bir adres. Aktüel sayfaları gibi ANA SAYFANIN KENDİSİDİR
#   (index.html kopyası): adres açılınca "Tüm kupon ve kampanyalar" penceresi o mağaza seçili gelir (app.js → #kod-<mağaza>);
#   kodlar ve kampanyalar ayrıca sayfanın kaynağında düz yazı olarak durur. Hiçbir kod uydurulmaz: kodu olmayan mağazada
#   bu açıkça yazılır. Kodu/kampanyası olan her mağaza ile aşağıdaki büyük mağazalar (kod olmasa da) sayfa alır.
#   Eski /kuponlar/<mağaza>/ sayfalarının yerini alır (aynı konuda iki adres olmasın).
KOD_SABIT = (("trendyol", "Trendyol"), ("hepsiburada", "Hepsiburada"), ("amazon", "Amazon"), ("n11", "n11"))
KOD_STIL = ('<style>.kod-seo h2{margin:18px 0 6px}.kod-seo h3{margin:16px 0 6px;font-size:1rem}'
            '.kod-seo ul.kod-liste{margin:0 0 8px;padding:0;list-style:none}'
            '.kod-seo ul.kod-liste li{padding:8px 0;border-bottom:1px solid rgba(0,0,0,.08);font-size:.95rem}'
            '.kod-seo ul.kod-liste code{font-weight:700;letter-spacing:.06em}.kod-seo .kod-not{font-size:.85rem;opacity:.8}</style>')


def kod_magazalari(kupon_magaza, kampanya_magaza):
    """[(anahtar, ad, yol, kuponlar, kampanyalar)] — sayfası açılacak mağazalar: en çok teklifi olan önce."""
    m = {}
    for kaynak, sira in ((kupon_magaza, 0), (kampanya_magaza, 1)):
        for ad, ls in kaynak.items():
            anahtar = next((k.get("magaza") for k in ls if k.get("magaza")), None) or slug(ad)
            m.setdefault(anahtar, [ad, [], []])[1 + sira].extend(ls)
    for anahtar, ad in KOD_SABIT:
        m.setdefault(anahtar, [ad, [], []])
    sabit = {a for a, _ in KOD_SABIT}
    sirali = sorted(m.items(), key=lambda x: (-(len(x[1][1]) + len(x[1][2])), x[0] not in sabit, kucuk(x[1][0])))
    return [(a, d[0], f"/indirim-kodu/{slug(d[0])}/", d[1], d[2]) for a, d in sirali if slug(d[0])]


def kod_satiri(k, an):
    """Kaynakta duran düz satır: teklif, koşul, kod, son gün (ne varsa)."""
    if k.get("etiket"):
        bas, alt = k["etiket"], k.get("baslik") or ""
    else:
        bas, alt = kupon_metni(k)
    ek = [x for x in (k.get("ilk") and "ilk siparişe özel", k.get("uye") and "üyelere / ilk alışverişe",
                      k.get("uygulama") and "uygulamada geçerli", k.get("yer") == "magaza" and "yalnızca mağazada",
                      k.get("kosul"),
                      k.get("son") and ("bugün son gün" if k["son"] - an < 86400 else f"son gün {gun_yazi(k['son'])}")) if x]
    return ("<li><b>" + e(bas) + "</b>" + (f" · {e(alt)}" if alt else "")
            + (f" · Kod: <code>{e(k['kod'])}</code>" if k.get("kod") else "")
            + (f" <small>({e(', '.join(ek))})</small>" if ek else "") + "</li>")


def kod_bolum(ad, kuponlar, kampanyalar, digerleri, magaza_sayfa, an, guncelleme):
    p = [f'<section class="bolum seo-blok kod-seo" aria-labelledby="kod-seo-baslik">{KOD_STIL}',
         f'<h2 id="kod-seo-baslik">{e(ad)} indirim kodu ve kampanyaları</h2>']
    hepsi = list(kuponlar) + [k for k in kampanyalar if k.get("kod")] + [k for k in kampanyalar if not k.get("kod")]
    if hepsi:
        kodlu = sum(1 for k in hepsi if k.get("kod"))
        p.append(f'<p>{e(ad)} için şu an {len(hepsi)} geçerli teklif var'
                 + (f"; {kodlu} tanesi indirim kodlu" if kodlu else "; indirim kodu gerektirmeyen mağaza kampanyaları")
                 + f'. Liste saatte bir yenilenir, tarihi geçen kendiliğinden çıkar. Son güncelleme: {e(tarih_yazi(guncelleme))}.</p>')
        p.append('<ul class="kod-liste">' + "".join(kod_satiri(k, an) for k in hepsi) + "</ul>")
    else:
        p.append(f'<p>Şu an doğrulanmış {e(ad)} indirim kodu yok. Süresi dolmuş ya da uydurma kod göstermiyoruz; '
                 f'yeni bir kod paylaşıldığında bu sayfada görünür. Son kontrol: {e(tarih_yazi(guncelleme))}.</p>')
    if magaza_sayfa:
        p.append(f'<p>Kod olsa da olmasa da: <a href="{magaza_sayfa}">{e(ad)} mağazasında fiyatı gerçekten düşen ürünler</a> '
                 'fiyat geçmişine göre ölçülür.</p>')
    if digerleri:
        p.append("<h3>Diğer mağazaların indirim kodları</h3>" + link_listesi(
            [{"kisa": "Tüm kupon ve kampanyalar", "yol": "/kuponlar/"}]
            + [{"kisa": f"{a} indirim kodu", "yol": y} for a, y in digerleri]))
    p.append(f'<p class="kod-not">{e(KUPON_KURAL)} {AD} satış yapmaz.</p></section>')
    return "".join(p)


def kod_sayfasi(ana, anahtar, ad, yol, kuponlar, kampanyalar, digerleri, magaza_sayfa, an, guncelleme, ay):
    """index.html kopyası: kendi başlığı/adresi, kaynağında kod listesi, açılışta kupon penceresi (mağaza seçili)."""
    n = len(kuponlar) + len(kampanyalar)
    kodlu = len(kuponlar) + sum(1 for k in kampanyalar if k.get("kod"))
    baslik = ilk_uygun([f"{ad} İndirim Kodu ve Kampanyaları, {ay} | {AD}", f"{ad} İndirim Kodu ve Kampanyaları | {AD}",
                        f"{ad} İndirim Kodu | {AD}"], 70)
    if n:
        aciklama = kisalt(f"{ad} indirim kodu ve kampanyaları: şu an {n} geçerli teklif"
                          + (f", {kodlu} tanesi kodlu" if kodlu else "") + ". Kampanya sayfası kontrol edilir, biten "
                          f"listeden çıkar. {ad} mağazasında fiyatı gerçekten düşen ürünler de burada.", 158)
    else:
        aciklama = kisalt(f"{ad} indirim kodu: şu an doğrulanmış kod yok, uydurma kod göstermiyoruz. Yeni kod çıkınca bu "
                          f"sayfaya düşer. {ad} mağazasında fiyatı gerçekten düşen ürünler burada.", 158)
    m = ana
    m = re.sub(r"<head([^>]*)>", lambda x: f'<head{x.group(1)}><base href="/">', m, count=1)
    m = re.sub(r"<title>.*?</title>", lambda _: f"<title>{e(baslik)}</title>", m, count=1, flags=re.S)
    m = re.sub(r'<meta name="description" content="[^"]*">',
               lambda _: f'<meta name="description" content="{e(aciklama)}">', m, count=1)
    m = re.sub(r'<meta property="og:(title|description)" content="[^"]*">',
               lambda x: f'<meta property="og:{x.group(1)}" content="{e(baslik if x.group(1) == "title" else aciklama)}">', m)
    kirinti = [(AD, "/"), ("İndirim kuponları", "/kuponlar/"), (f"{ad} indirim kodu", yol)]
    ld = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
              {"@type": "ListItem", "position": i + 1, "name": a, "item": SITE + y} for i, (a, y) in enumerate(kirinti)]},
          {"@context": "https://schema.org", "@type": "CollectionPage", "name": baslik, "description": aciklama,
           "url": SITE + yol, "inLanguage": "tr-TR", "dateModified": iso(guncelleme),
           "isPartOf": {"@type": "WebSite", "name": AD, "url": SITE + "/"}}]
    bas = (f'<link rel="canonical" href="{SITE}{yol}"> <meta name="robots" content="index, follow, max-image-preview:large"> '
           f'<meta property="og:type" content="website"> <meta property="og:site_name" content="{AD}"> '
           f'<meta property="og:locale" content="tr_TR"> <meta property="og:url" content="{SITE}{yol}"> '
           f'<meta property="og:image" content="{KAPAK}"> <meta name="twitter:card" content="summary_large_image"> '
           f'<script type="application/ld+json">{ld_json(ld)}</script>'
           # adres çubuğuna #kod-<mağaza> eklenir: app.js (hashAc) kupon penceresini o mağaza seçili açar
           '<script>(function(){if(location.hash)return;var h="#kod-"+' + json.dumps(anahtar, ensure_ascii=False)
           + ';try{history.replaceState(history.state,"",location.pathname+location.search+h)}catch(e){location.hash=h}})();'
           '</script>')
    m = blok_degistir(m, BAS_ISARET, SON_ISARET, bas, "</head>")
    m = m.replace('<span class="sr">Düşero: fiyatı gerçekten düşen ürünler · </span>',
                  f'<span class="sr">{e(ad)} indirim kodu ve kampanyaları · </span>', 1)
    bolum = kod_bolum(ad, kuponlar, kampanyalar, digerleri, magaza_sayfa, an, guncelleme)
    i = m.find(LBAS)
    i = i if i >= 0 else m.find("</main>")
    return yol, (m if i < 0 else m[:i] + bolum + " " + m[i:])


def kod_sayfalari(magazalar, mag_yol, an, guncelleme, ay):
    """{yol: html} — ana sayfa işlendikten SONRA yazılır (kopyası olduğu için)."""
    try:
        with open(os.path.join(KOK, "index.html"), encoding="utf-8") as f:
            ana = f.read()
    except OSError:
        return {}
    sayfalar = {}
    for anahtar, ad, yol, kup, kmp in magazalar:
        digerleri = [(a, y) for _k, a, y, _c, _m in magazalar if y != yol][:24]
        sayfalar.update([kod_sayfasi(ana, anahtar, ad, yol, kup, kmp, digerleri, mag_yol.get(ad), an, guncelleme, ay)])
    return sayfalar


def main():
    if "--gerekirse" in sys.argv and gerek_yok():
        print("SEO · güncel, atlandı")
        return
    bas_zaman = time.time()
    veri, ham = veri_oku()
    guncelleme = int(veri.get("guncelleme") or time.time())
    # 12.12.2026: genel markalı ürünler ("gm": 1, fırsat programı yazar) sitede olduğu gibi liste sayfalarında da gösterilmez
    urunler = [u for u in ham if isinstance(u.get("fiyat"), (int, float)) and u["fiyat"] > 0 and u.get("id") and u.get("baslik")
               and not u.get("gm")]
    for u in urunler:
        normallestir(u, guncelleme)
        u["_k"] = karsilastirma(u)
    an = time.time()
    v = surum()
    tv = surum(r"tema\.css\?v=([\w.\-]+)", "")
    d_ = datetime.fromtimestamp(guncelleme, TR)
    ay = f"{AYLAR[d_.month - 1]} {d_.year}"
    kmp = kampanyalari_oku(an)

    def en_buyuk(ls):
        o = max((oran(u) for u in ls), default=0)
        en = next((u for u in ls if oran(u) == o), None) if o > 0 else None
        return en, o

    def dusen_sayisi(ls):
        return sum(1 for u in ls if oran(u) > 0)

    # mağazalar (kategori metinleri için önce sayılır)
    magazalar = {}
    for u in urunler:
        ad = u.get("magaza_ad") or u.get("magaza")
        if ad:
            magazalar.setdefault(ad, []).append(u)
    magaza_sirali = sorted(magazalar.items(), key=lambda x: -len(x[1]))
    magaza_adlari = [ad for ad, _ in magaza_sirali]
    buyukler = magaza_listesi_metni(magaza_adlari, ve_digerleri=True)

    # kuponlar (mağaza sayfalarında da kullanılır)
    kuponlar = kuponlari_ayikla(veri, guncelleme)
    kupon_magaza = {}
    for k in kuponlar:
        kupon_magaza.setdefault(k.get("magaza_ad") or k.get("magaza"), []).append(k)
    kampanyalar = kampanyalari_ayikla(veri, guncelleme)
    kampanya_magaza = {}
    for k in kampanyalar:
        kampanya_magaza.setdefault(k.get("magaza_ad") or k.get("magaza"), []).append(k)
    # mağaza başına indirim kodu sayfaları (/indirim-kodu/<mağaza>/); kupon bağlantıları artık buraya gider
    kod_magaza = kod_magazalari(kupon_magaza, kampanya_magaza)
    kupon_yol = {ad: yol for _a, ad, yol, _k, _m in kod_magaza if ad in kupon_magaza}

    # kategoriler
    katlar = {}
    for u in urunler:
        k = u.get("kategori") or "diger"
        if k in ATLANAN_KATEGORI:
            continue
        katlar.setdefault(k, {"ad": u.get("kategori_ad") or k, "ls": []})["ls"].append(u)
    kat_sayfa = []
    for k, d in sorted(katlar.items(), key=lambda x: -len(x[1]["ls"])):
        ad = baslik_hali(d["ad"])
        ls = sirala(d["ls"])
        en, o = en_buyuk(ls)
        nd = dusen_sayisi(ls)
        # "En ucuz mağazada" şeridi: sitedeki "✓ En ucuz mağaza" etiketli ürünler (en az EN_UCUZ_EN_AZ varsa)
        ucuzlar = sorted((u for u in ls if en_ucuz_magazada(u)),
                         key=lambda u: (-int((u.get("gercek") or {}).get("o") or 0), -(u.get("ilk") or 0)))
        serit = ""
        if len(ucuzlar) >= EN_UCUZ_EN_AZ:
            serit = (f'<section class="seo-blok seo-ust"><h2>{e(ad)}: en ucuz mağazada olanlar</h2>'
                     '<p>Aynı ürün başka mağazalarda da bulundu ve bu mağazadaki fiyat diğerlerinin hepsinden ucuz '
                     '(sitedeki “En ucuz mağaza” etiketi). Oran, en yakın mağazanın fiyatına göredir.</p>'
                     + mini_liste(ucuzlar[:EN_UCUZ_SERIT], lambda u: f"%{int((u.get('gercek') or {}).get('o') or 0)} ucuz")
                     + "</section>")
        ucuz_var = bool(serit)
        h1 = f"{ad} İndirimleri ve En Ucuz Fiyatlar" if ucuz_var else f"{ad} İndirimleri ve Fiyat Düşüşleri"
        giris = (KAT_METIN.get(k, f"{ad} kategorisinde fiyatı gerçekten düşen ürünler.")
                 + f" Şu anda {len(ls)} ürün takipte" + (f", {nd} üründe fiyat düşüşü ölçüldü" if nd else "")
                 + (f"; en büyük düşüş %{o} ile {kisalt(en['baslik'], 70)}." if en else ".")
                 + (f" {len(ucuzlar)} ürün, karşılaştırılan mağazaların en ucuzunda satılıyor." if ucuz_var else "")
                 + " Başka mağazada da bulunan ürünlerde mağazalardaki fiyatlar ürün sayfasında yan yana gösterilir. "
                 + KURAL_KISA)
        kat_sayfa.append({
            "yol": f"/indirimler/{slug(d['ad'])}/", "kisa": ad, "h1": h1, "ust_blok": serit, "kategori": k,
            "title": (lambda ek, h1=h1, ad=ad: ilk_uygun([f"{h1}{ek} | {AD}", f"{ad} İndirimleri – {ay}{ek} | {AD}",
                                                          f"{ad} İndirimleri{ek} | {AD}"], 70)),
            "aciklama": aciklama_sec(f"{ad} indirimleri ve en ucuz fiyatlar" if ucuz_var
                                     else f"{ad} indirimleri ve fiyat düşüşleri", len(ls), nd, o),
            "giris": giris, "urunler": ls, "ust": [("İndirimler", "/indirimler/")],
            "rehber": rehber_html(ad, k), "sss": kategori_sss(ad, k, ls, nd, len(ucuzlar), kmp),
        })

    mag_sayfa = []
    for ad, ls in magaza_sirali:
        if len(ls) < MAGAZA_ESIK:
            continue
        ls = sirala(ls)
        en, o = en_buyuk(ls)
        nd = dusen_sayisi(ls)
        kpn = kupon_magaza.get(ad) or []
        ust = kupon_mini(kpn, kupon_yol[ad], ad) if kpn else ""
        dusenler = sorted((u for u in ls if indirim(u)), key=lambda u: (-indirim(u)["oran"], -indirim(u)["tl"]))
        if len(dusenler) >= DUSUS_SERIT_EN_AZ:
            ust += (f'<section class="seo-blok seo-ust"><h2>Bugünün en büyük gerçek düşüşleri</h2>'
                    f'<p>{de_eki(ad)} fiyatı, ürünün kendi fiyat geçmişine göre en çok düşen {min(DUSUS_SERIT, len(dusenler))} ürün.</p>'
                    + mini_liste(dusenler[:DUSUS_SERIT], lambda u: f"%{indirim(u)['oran']}") + "</section>")
        tur = "İndirimleri ve Kuponları" if kpn else "İndirimleri ve Fırsatları"
        mag_sayfa.append({
            "yol": f"/indirimler/{slug(ad)}/", "kisa": ad, "magaza_ad": ad, "ust_blok": ust,
            "h1": f"{ad} İndirimleri, Kuponları ve Fırsatları" if kpn else f"{ad} İndirimleri, Fırsatları ve Kampanyaları",
            "title": (lambda ek, ad=ad, tur=tur: ilk_uygun([f"{ad} {tur} – {ay}{ek} | {AD}",
                                                            f"{ad} İndirimleri – {ay}{ek} | {AD}",
                                                            f"{ad} İndirimleri{ek} | {AD}"], 65 if not ek else 70)),
            "aciklama": aciklama_sec(f"{ad} indirimleri" + (f" ve {len(kpn)} kupon kodu" if kpn else ", fırsatları ve kampanyaları"),
                                     len(ls), nd, o),
            "giris": (f"{ad} indirimleri ve fırsatları: {de_eki(ad)} satılan ve {AD} tarafından takip edilen {len(ls)} ürün"
                      + (f"; bunların {nd} tanesinde fiyat düşüşü ölçüldü" if nd else "")
                      + (f", en büyük düşüş %{o}." if o > 0 else ".")
                      + f" Kampanya dönemlerinde fiyatı düşen ürünler de burada görünür. {KURAL_KISA}"
                      + " Fiyat ve stok mağaza sayfasında kontrol edilir."),
            "urunler": ls, "ust": [("İndirimler", "/indirimler/")],
        })

    # özel sayfalar
    kac = kac_sirala([u for u in urunler if u.get("_kac")])
    cok = sorted([u for u in urunler if u.get("cok")], key=lambda u: ((u["cok"].get("s") or 999), -oran(u)))
    ozel = [
        {"yol": "/kacirilmaz-firsatlar/", "kisa": "Kaçırılmaz fırsatlar", "h1": "Kaçırılmaz Fırsatlar: Fiyatı Gerçekten Düşenler",
         "title": f"Kaçırılmaz Fırsatlar – Fiyatı Gerçekten Düşenler | {AD}",
         "aciklama": (f"Kaçırılmaz fırsatlar: {AD}'nun kendi fiyat kayıtlarına göre en az %10 gerçekten düşen "
                      f"{len(kac)} ürün. Üstü çizili fiyat kullanılmaz; en büyük düşüş önce."),
         "giris": ("Fiyatı, indirimden önceki 30 günde kaydettiğimiz en düşük fiyatının ve olağan fiyatının en az %10 "
                   "altına inen ürünler. Mağazanın üstü çizili fiyatı kullanılmaz. Liste en büyük indirimden küçüğe sıralanır."),
         "urunler": kac},
        {"yol": "/cok-satanlar/", "kisa": "Çok satanlar", "h1": "En Çok Satanlar ve Güncel Fiyatları",
         "title": f"En Çok Satan Ürünler ve Fiyatları, {ay} | {AD}",
         "aciklama": kisalt(f"{buyukler or 'Mağazalar'}: kategori bazlı en çok satan {len(cok)} ürün ve güncel "
                            "fiyatları; fiyat geçmişi ve mağaza karşılaştırmasıyla birlikte.", 160),
         "giris": "Büyük mağazaların kategori bazlı en çok satan ürünleri. Fiyatlar mağaza sayfasından okunur ve ürünün fiyat geçmişiyle karşılaştırılır.",
         "urunler": cok},
    ]
    tum = sirala(list(urunler))
    en, o = en_buyuk(tum)
    nd = dusen_sayisi(tum)
    merkez = {"yol": "/indirimler/", "kisa": "Tüm indirimler", "h1": "Güncel İndirimler ve Fiyatı Düşen Ürünler",
              "title": (lambda ek: ilk_uygun([f"Güncel İndirimler, {ay} – Fiyatı Düşen Ürünler{ek} | {AD}",
                                              f"Güncel İndirimler{ek} | {AD}"], 70)),
              "aciklama": aciklama_sec("Güncel indirimler, kategori ve mağazaya göre", len(tum), nd, o),
              "giris": ((f"{buyukler}da " if buyukler else "") + f"{AD} tarafından takip edilen {len(tum)} ürün"
                        + (f"; {nd} üründe fiyat düşüşü ölçüldü" if nd else "")
                        + (f", en büyük düşüş şu anda %{o}." if o > 0 else ".")
                        + " Aşağıdan kategori ya da mağaza seçerek o bölümün gerçek indirimlerini görebilirsiniz."),
              "urunler": tum}

    mag_yol = {s["magaza_ad"]: s["yol"] for s in mag_sayfa}

    # marka sayfaları (/marka/<marka>/): bilinen markaların tüm mağazalardaki ürünleri
    marka_urun = {}
    for u in urunler:
        m = marka_bul(u)
        if m:
            marka_urun.setdefault(m, []).append(u)
    marka_sayfa = []
    for m, ls in sorted(marka_urun.items(), key=lambda x: -len(x[1])):
        if len(ls) < MARKA_ESIK:
            continue
        ls = sirala(ls)
        en, o = en_buyuk(ls)
        nd = dusen_sayisi(ls)
        dag = magaza_dagilimi(ls, 5)
        kars_n = sum(1 for u in ls if u.get("_k") and u["_k"]["tutarli"] and u["_k"]["anlamli"])
        kats = magaza_dagilimi([{"magaza_ad": baslik_hali(u.get("kategori_ad") or "")} for u in ls], 3)
        sss = [(f"{m} indirimleri gerçek mi?",
                f"{AD} {m} markasının {len(ls)} ürününü takip ediyor; şu an "
                + (f"{nd} üründe ürünün kendi fiyat geçmişine göre gerçek fiyat düşüşü var. " if nd else
                   "fiyat geçmişine göre ölçülmüş bir düşüş yok. ") + KURAL_KISA),
               (f"{m} ürünleri en ucuz hangi mağazada?",
                ("Takip edilen ürün sayısına göre: " + ", ".join(f"{a} ({n} ürün)" for a, n in dag) + ". " if dag else "")
                + (f"{kars_n} {m} ürününde mağazalar arasında fiyat farkı bulundu; ürün sayfasında en ucuz mağaza "
                   "ve diğer mağazaların fiyatı yan yana görünür." if kars_n else
                   "Aynı ürün başka mağazada da bulunduğunda ürün sayfasında fiyatlar yan yana gösterilir.")),
               (f"{m} fiyatı düşünce nasıl haber alırım?",
                f"Gerçek fiyat düşüşleri {AD} Telegram kanalında paylaşılır; ürünü favorilere ekleyerek {AD}'da da "
                "takip edebilirsiniz.")]
        marka_sayfa.append({
            "yol": f"/marka/{marka_slug(m)}/", "kisa": m, "h1": f"{m} İndirimleri ve En Ucuz Fiyatlar",
            "title": (lambda ek, m=m: ilk_uygun([f"{m} İndirimleri ve En Ucuz Fiyatlar – {ay}{ek} | {AD}",
                                                 f"{m} İndirimleri ve En Ucuz Fiyatlar{ek} | {AD}",
                                                 f"{m} İndirimleri{ek} | {AD}"], 70)),
            "aciklama": aciklama_sec(f"{m} indirimleri ve en ucuz fiyatlar", len(ls), nd, o),
            "giris": (f"{m} ürünlerinde fiyatı gerçekten düşenler ve en ucuz mağaza. {AD} şu anda "
                      + (", ".join(a for a, _ in dag[:4]) + " dahil " if dag else "")
                      + f"{len(dag) if len(dag) < 5 else 'birçok'} mağazada {len(ls)} {m} ürününü takip ediyor"
                      + (f"; {nd} üründe fiyat düşüşü ölçüldü" if nd else "")
                      + (f", en büyük düşüş %{o} ile {kisalt(en['baslik'], 70)}." if en else ".")
                      + (" En çok ürün olan kategoriler: " + ", ".join(a for a, _ in kats) + "." if kats else "")
                      + " " + KURAL_KISA),
            "urunler": ls, "ust": [("Markalar", "/marka/")], "sss": sss})
    MARKA_LINKLER[:] = [{"yol": x["yol"], "kisa": x["kisa"]} for x in marka_sayfa[:MARKA_BLOK]]
    if len(marka_sayfa) > MARKA_BLOK:
        MARKA_LINKLER.append({"yol": "/marka/", "kisa": "Tüm markalar"})
    kupon_alt = [{"yol": kupon_yol[ad], "kisa": f"{ad} kuponları", "ad": ad} for ad in
                 sorted(kupon_magaza, key=lambda a: -len(kupon_magaza[a]))]
    kupon_ana = {"yol": "/kuponlar/", "kisa": "İndirim kuponları", "h1": "İndirim Kuponları ve Kupon Kodları",
                 "title": f"İndirim Kuponları ve Kupon Kodları, {ay} | {AD}",
                 "aciklama": kisalt(("Güncel indirim kuponları ve kupon kodları: " +
                                     (", ".join(f"{a} ({len(kupon_magaza[a])})" for a in list(kupon_magaza)[:4])
                                      if kuponlar else "şu an doğrulanmış kod yok")
                                     + ". Kodlar paylaşıldığı kampanya sayfasında kontrol edilir, biten kod listeden çıkar."), 160),
                 "giris": (f"{AD}'nun fırsat kanallarından ve forumlardan topladığı, süresi dolmamış mağaza kupon kodları. "
                           "Her kodun yanında paylaşıldığı saat, varsa alt limit, son gün ve kontrol durumu yazar."),
                 "ust": []}

    # bağlantı listeleri
    linkler_kat = [{"yol": s["yol"], "kisa": s["kisa"]} for s in kat_sayfa] + \
                  [{"yol": s["yol"], "kisa": s["kisa"]} for s in ozel]
    linkler_mag = [{"yol": s["yol"], "kisa": s["kisa"]} for s in mag_sayfa] + \
                  [{"yol": "/indirimler/", "kisa": "Tüm indirimler"}, {"yol": "/kuponlar/", "kisa": "İndirim kuponları"},
                   {"yol": "/fiyat-karsilastirma/", "kisa": "Fiyat karşılaştırma"},
                   {"yol": "/kampanyalar/", "kisa": "Kampanya takvimi"}] + \
                  ([{"yol": "/marka/", "kisa": "Markalar"}] if marka_sayfa else [])
    raporlar = raporlari_oku()
    if raporlar:
        linkler_mag.append({"yol": "/rapor/", "kisa": "Raporlar"})

    # fiyat karşılaştırma: gerçekten başka mağazada bulunan, fiyatı farklı ve tutarlı karşılaştırmalar
    kars_var = [u for u in urunler if u.get("_k")]
    kars_tutarsiz = [u for u in kars_var if not u["_k"]["tutarli"]]
    kars_ayni = [u for u in kars_var if u["_k"]["tutarli"] and not u["_k"]["anlamli"]]
    kars_uygun = kars_tekillestir(sorted((u for u in kars_var if u["_k"]["tutarli"] and u["_k"]["anlamli"]),
                                         key=lambda u: (-u["_k"]["fark"], -u["_k"]["yuzde"], u["id"])))
    kars_kat = {}
    for u in kars_uygun:
        k = u.get("kategori") or "diger"
        if k not in ATLANAN_KATEGORI:
            kars_kat.setdefault(k, {"ad": u.get("kategori_ad") or k, "ls": []})["ls"].append(u)
    kars_kat_linkler = [{"yol": f"/fiyat-karsilastirma/{slug(d['ad'])}/", "kisa": baslik_hali(d["ad"]), "k": k, "ls": d["ls"]}
                        for k, d in sorted(kars_kat.items(), key=lambda x: -len(x[1]["ls"])) if len(d["ls"]) >= KARS_KAT_ESIK]
    kl = [{"yol": x["yol"], "kisa": x["kisa"]} for x in kars_kat_linkler]
    en_fark = kars_uygun[0] if kars_uygun else None
    kars_ana = {
        "yol": "/fiyat-karsilastirma/", "kisa": "Fiyat karşılaştırma",
        "h1": "Fiyat Karşılaştırma: Aynı Ürün Hangi Mağazada Daha Ucuz?",
        "title": (lambda ek: ilk_uygun([f"Fiyat Karşılaştırma: Hangi Mağazada Daha Ucuz?{ek} | {AD}",
                                        f"Fiyat Karşılaştırma{ek} | {AD}"], 70)),
        "aciklama": (ilk_uygun([f"Fiyat karşılaştırma: {len(kars_uygun)} üründe mağazalar arasında fiyat farkı var. "
                                "Aynı ürünün en ucuz ve en pahalı mağazası, fark büyükten küçüğe.",
                                f"Fiyat karşılaştırma: {len(kars_uygun)} üründe mağazalar arasında fiyat farkı var."], 160)
                     if kars_uygun else "Fiyat karşılaştırma: aynı ürünün farklı mağazalardaki fiyatları. Şu an fiyatı "
                                        "farklı karşılaştırma yok; liste gün içinde güncellenir."),
        "giris": (f"Aynı ürünün farklı mağazalardaki fiyatları: {len(kars_var)} üründe başka mağazada da fiyat bulundu, "
                  f"bunların {len(kars_uygun)} tanesinde mağazalar arasında fark var. Liste en büyük TL farkından küçüğe "
                  "sıralanır; ürüne tıklayınca tüm mağazaların fiyatı ve fiyat geçmişi görünür."
                  + (f" Şu an en büyük fark {tl(round(en_fark['_k']['fark']))}: {kisalt(en_fark['baslik'], 60)}."
                     if en_fark else "")),
        "urunler": kars_uygun, "kart": kart_kars, "ust_blok": kars_ust_blok(kl, "/fiyat-karsilastirma/"),
        "alt_ek": kars_alt_ek(), "bos": "Şu an mağazalar arasında fiyatı farklı karşılaştırma yok; liste gün içinde güncellenir.",
        "ust": []}
    kars_alt = []
    for x in kars_kat_linkler:
        ad, ls = x["kisa"], x["ls"]
        kars_alt.append({
            "yol": x["yol"], "kisa": ad, "h1": f"{ad} Fiyat Karşılaştırma: En Ucuz Mağaza Hangisi?",
            "title": (lambda ek, ad=ad: ilk_uygun([f"{ad} Fiyat Karşılaştırma – En Ucuz Mağaza{ek} | {AD}",
                                                   f"{ad} Fiyat Karşılaştırma{ek} | {AD}"], 70)),
            "aciklama": ilk_uygun([f"{ad} fiyat karşılaştırma: {len(ls)} üründe mağazalar arasında fiyat farkı var; "
                                   f"en büyük fark {tl(round(ls[0]['_k']['fark']))}. En ucuz mağaza ve fiyatı.",
                                   f"{ad} fiyat karşılaştırma: {len(ls)} üründe mağazalar arasında fiyat farkı var."], 160),
            "giris": (f"{ad} kategorisinde başka mağazada da bulunan ve fiyatı mağazaya göre değişen {len(ls)} ürün. "
                      f"En büyük fark {tl(round(ls[0]['_k']['fark']))} ({kisalt(ls[0]['baslik'], 60)}). "
                      "Her kartta en ucuz mağaza, fiyatı ve karşılaştırılan en yüksek fiyat yazar."),
            "urunler": ls, "kart": kart_kars, "ust_blok": kars_ust_blok(kl, x["yol"]), "alt_ek": kars_alt_ek(),
            "ust": [("Fiyat karşılaştırma", "/fiyat-karsilastirma/")]})

    sayfalar = [merkez] + ozel + kat_sayfa + mag_sayfa + marka_sayfa + [kars_ana] + kars_alt
    yollar = set()        # liste sayfalarının ilk sayfası
    yazilan = {}          # url → (öncelik)
    for s in sayfalar:
        if s["yol"] in yollar:      # kategori ve mağaza aynı adı taşırsa ikincisi atlanır
            continue
        yollar.add(s["yol"])
        for n in range(1, sayfa_sayisi(s) + 1):
            y = sayfa_yolu(s["yol"], n)
            yaz(y, sayfa_html(s, n, linkler_kat, linkler_mag, guncelleme, v, tv))
            yazilan[y] = ("0.7" if s["yol"] == "/fiyat-karsilastirma/" else "0.8") if n == 1 else "0.4"

    # kampanya takvimi
    dusus_magaza = {ad: dusen_sayisi(ls) for ad, ls in magazalar.items()}
    kmp_html, kmp_suren, kmp_gelen = kampanyalar_html(kmp, kupon_magaza, kupon_yol, dusus_magaza, mag_yol, an, guncelleme,
                                                      v, tv, linkler_kat, linkler_mag, ay)
    yaz("/kampanyalar/", kmp_html)
    yazilan["/kampanyalar/"] = "0.7"
    for k in kmp:
        if kampanya_sayfasi_uygun(k, an):
            yaz(kampanya_yolu(k), kampanya_sayfasi_html(k, kac, kupon_magaza, kupon_yol, an, guncelleme, v, tv,
                                                         linkler_kat, linkler_mag))
            yazilan[kampanya_yolu(k)] = "0.7"

    # marka dizini
    if marka_sayfa:
        yaz("/marka/", marka_dizini_html(marka_sayfa, guncelleme, v, tv, linkler_kat, linkler_mag))
        yazilan["/marka/"] = "0.6"

    kupon_mag_link = [{"yol": yol, "kisa": f"{ad} indirim kodu"} for _a, ad, yol, _k, _m in kod_magaza]
    yaz("/kuponlar/", kupon_sayfasi_html(kupon_ana, kuponlar, linkler_kat, linkler_mag, kupon_mag_link, guncelleme, v, tv,
                                         kampanyalar))
    yazilan["/kuponlar/"] = "0.7"
    for _a, _ad, yol, _k, _m in kod_magaza:                    # dosyalar ana sayfa işlendikten sonra yazılır (aşağıda)
        yazilan[yol] = "0.6"

    yaz("/hakkinda/", hakkinda_html([(ad, len(ls)) for ad, ls in magaza_sirali], mag_yol, guncelleme, v, tv,
                                    linkler_kat, linkler_mag, rapor_var=bool(raporlar)))
    # raporlar: liste ve kategori sayfalarına yalnızca gerçekten yazılan sayfa için bağlanılır
    if raporlar:
        baglam = {"magaza": {s["magaza_ad"]: s["yol"] for s in mag_sayfa if s["yol"] in yollar},
                  "kategori": {s["kategori"]: s["yol"] for s in kat_sayfa if s["yol"] in yollar},
                  "urun": {u["id"]: urun_yolu(u) for u in urunler}}
        yaz("/rapor/", rapor_dizini_html(raporlar, guncelleme, v, tv, linkler_kat, linkler_mag))
        yazilan["/rapor/"] = "0.6"
        for k, r in raporlar.items():
            yaz(f"/rapor/{k}/", RAPOR_YAZICI[k][0](r, baglam, v, tv, linkler_kat, linkler_mag))
            yazilan[f"/rapor/{k}/"] = "0.7"
    yazilan["/hakkinda/"] = "0.6"
    for y in aktuel_sayfalari(an, guncelleme, yaz_=False):     # dosyalar ana sayfa işlendikten sonra yazılır (aşağıda)
        yazilan[y] = "0.8"

    silinen = eskileri_temizle(set(yazilan))

    # sitemap.xml
    lm = iso(guncelleme)
    rapor_lm = {f"/rapor/{k}/": iso(r["olusturma"]) for k, r in raporlar.items()}
    girdiler = [(SITE + "/", lm, "1.0")] + [(SITE + y, None if y == "/hakkinda/" else rapor_lm.get(y, lm), pr)
                                            for y, pr in sorted(yazilan.items())] + [(SITE + "/yasal.html", None, "0.2")]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, mod, pr in girdiler:
        sm.append(f"<url><loc>{e(loc)}</loc>" + (f"<lastmod>{mod}</lastmod>" if mod else "") + f"<priority>{pr}</priority></url>")
    sm.append("</urlset>")
    sm.append(f"<!-- uretici:{URETICI} -->")
    yaz("sitemap.xml", "\n".join(sm) + "\n")

    # robots.txt: yayin.py'nin sunucudaki ürün klasörüne yazdığıyla aynı (nginx robots.txt'yi oradan sunar)
    yaz("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\nSitemap: {SITE}/u/sitemap.xml\n")

    # IndexNow anahtar dosyası (anahtar herkese açıktır; Bing/Yandex sahipliği bununla doğrular)
    anahtar = str(AYAR.get("indexnow_anahtar") or "").strip().lower()
    if re.fullmatch(r"[a-f0-9]{8,128}", anahtar):
        yaz(f"{anahtar}.txt", anahtar)

    # ana sayfa: öne çıkanlar (sitedeki "Önerilen" sırası; ölçülen düşüşü olanlar önce)
    one_cikan = [u for u in tum if oran(u) > 0][:ONE_CIKAN]
    if len(one_cikan) < ONE_CIKAN:
        secili = {u["id"] for u in one_cikan}
        one_cikan += [u for u in tum if u["id"] not in secili][:ONE_CIKAN - len(one_cikan)]
    ana_sayfa_isle(linkler_kat, linkler_mag, one_cikan, set(magaza_adlari), guncelleme)
    for y, h in aktuel_sayfalari(an, guncelleme).items():
        yaz(y, h)
    for y, h in kod_sayfalari(kod_magaza, mag_yol, an, guncelleme, ay).items():
        yaz(y, h)
    yasal_isle()
    print(f"SEO · karşılaştırma: {len(kars_var)} ürün, {len(kars_uygun)} listede, {len(kars_tutarsiz)} tutarsız, "
          f"{len(kars_ayni)} aynı fiyat, {len(kars_alt)} kategori · kampanya: {len(kmp_suren)} süren, {len(kmp_gelen)} yaklaşan")
    print(f"SEO · {len(yazilan)} sayfa ({len(yollar)} liste) · {len(kuponlar)} kupon · {silinen} eski sayfa silindi · "
          f"{len(urunler)} ürün · güncelleme {tarih_yazi(guncelleme)} · {time.time() - bas_zaman:.1f} sn")


if __name__ == "__main__":
    main()
