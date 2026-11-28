#!/usr/bin/env python3
"""seo/uret.py rapor sayfaları (/rapor/) için kendi başına çalışan testler (yalnızca standart kütüphane).

Çalıştırma: python3 seo/test_rapor.py
  - dondurulmuş anlık görüntüden (seo/raporlar/*.json) makale ve dizin sayfası üretilir
  - makaledeki her sayı anlık görüntüden gelir (uydurma sayı yok)
  - 30 üründen küçük gruplarda oran yazılmaz
  - raporlar klasörü boşsa /rapor/ sayfası da, ona giden bağlantı da olmaz
"""
import html
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import datetime

SEO = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def uret_yukle():
    spec = importlib.util.spec_from_file_location("dusero_seo_uret_rapor_test", os.path.join(SEO, "uret.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


URET = uret_yukle()
SNAP_YOLU = os.path.join(SEO, "raporlar", "black-friday-2026.json")
AN = 1795886422


def urun(i, **ek):
    o = {"id": f"t{i:011d}", "baslik": f"Deneme Ürünü {i}", "magaza": "trendyol", "magaza_ad": "Trendyol",
         "fiyat": 100.0 + i, "teyit": AN, "ilk": AN - 86400, "kategori": "ev", "kategori_ad": "Ev, mutfak & mobilya",
         "karar": None, "gercek_yuzde": None, "normal": None, "gecmis": []}
    o.update(ek)
    return o


def sayilar(metin):
    """Metindeki sayılar (Türkçe biçim: 1.806 / 39,7 / %11,8 / 20:20) → float kümesi."""
    sonuc = set()
    for t in re.findall(r"\d[\d.,]*", metin):
        t = t.rstrip(".,")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", t):        # binlik ayraçlı
            t = t.replace(".", "")
        if re.fullmatch(r"\d+\.\d+", t):                       # 11.11 gibi tarih: iki sayı
            sonuc.update(float(x) for x in t.split("."))
            continue
        sonuc.add(round(float(t.replace(",", ".")), 2))
    return sonuc


def izinli(snap):
    """Anlık görüntüdeki tüm sayılar + yöntem parametrelerinden türeyen tarih/gün sayıları."""
    s = set()

    def gez(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            s.update({round(float(x), 2), round(abs(float(x)), 2), round(abs(float(x)), 1)})
        elif isinstance(x, dict):
            for v in x.values():
                gez(v)
        elif isinstance(x, list):
            for v in x:
                gez(v)
        elif isinstance(x, str):
            s.update(sayilar(x))
    gez(snap)
    P = snap["parametreler"]
    for ts in [v for v in P.values() if isinstance(v, int) and v > 10 ** 9] + [snap["olusturma"], snap["veri_zamani"]]:
        d = datetime.fromtimestamp(ts, URET.TR)
        s.update({float(d.day), float(d.year), float(d.hour), float(d.minute), float(d.month)})
    s.update({float(P["baz_en_az_saat"] // 24), float(P["zam_gun"] + P["zam_once_gun"]), 11.0,   # 11.11 kampanyası
              float(len(snap["en_buyuk_dususler"]))})
    for k in snap["dusus_kovalari"]:
        s.update(sayilar(k["ad"]))
    return s


class RaporTesti(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.rapor_d = os.path.join(self.d, "_raporlar")
        os.makedirs(self.rapor_d)
        self.eski = (URET.KOK, URET.RAPOR_DIZIN)
        URET.KOK, URET.RAPOR_DIZIN = self.d, self.rapor_d
        with open(os.path.join(self.d, "index.html"), "w", encoding="utf-8") as f:
            f.write('<!doctype html><html><head><title>x</title><meta name="description" content="y">'
                    '<link rel="stylesheet" href="stil.css?v=1"></head><body><main><h1>x</h1></main></body></html>')

    def tearDown(self):
        URET.KOK, URET.RAPOR_DIZIN = self.eski
        shutil.rmtree(self.d, ignore_errors=True)

    def kur(self, urunler, snap=True):
        if snap:
            shutil.copy(SNAP_YOLU, self.rapor_d)
        with open(os.path.join(self.d, "veri.json"), "w", encoding="utf-8") as f:
            json.dump({"guncelleme": AN, "urunler": urunler, "kuponlar": []}, f, ensure_ascii=False)
        eski = sys.argv
        sys.argv = ["uret.py", self.d]
        try:
            URET.main()
        finally:
            sys.argv = eski

    def oku(self, yol):
        with open(os.path.join(self.d, yol, "index.html"), encoding="utf-8") as f:
            return f.read()

    def test_makale_ve_dizin(self):
        snap = json.load(open(SNAP_YOLU, encoding="utf-8"))
        self.kur([urun(i) for i in range(12)])
        h = self.oku("rapor/black-friday-2026")
        self.assertEqual(h.count("<h1"), 1)
        self.assertIn(html.escape(URET.bf2026_baslik(snap)), h)
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', h, re.S).group(1))
        tipler = {x["@type"] for x in ld}
        self.assertEqual(tipler, {"BreadcrumbList", "Article"})
        art = next(x for x in ld if x["@type"] == "Article")
        self.assertEqual(art["datePublished"], URET.iso(snap["olusturma"]))
        self.assertEqual(art["publisher"]["@id"], "https://dusero.com/#org")
        self.assertIn("<table>", h)
        self.assertIn('role="img" aria-label=', h)
        self.assertIn("/rapor/black-friday-2026/", self.oku("rapor"))
        sm = open(os.path.join(self.d, "sitemap.xml"), encoding="utf-8").read()
        self.assertIn("https://dusero.com/rapor/black-friday-2026/", sm)
        self.assertIn('href="/rapor/"', self.oku("hakkinda"))
        self.assertIn('href="/rapor/"', open(os.path.join(self.d, "index.html"), encoding="utf-8").read())
        # hukuki dil: değer yargısı yok
        dusuk = h.lower()
        for kelime in ("hile", "kandır", "aldat", "sahte", "dolandır", "yanılt"):
            self.assertNotIn(kelime, dusuk)

    def test_her_sayi_anlik_goruntuden(self):
        snap = json.load(open(SNAP_YOLU, encoding="utf-8"))
        self.kur([urun(i) for i in range(12)])
        h = self.oku("rapor/black-friday-2026")
        makale = re.search(r"<article.*?</article>", h, re.S).group(0)
        makale = re.sub(r'href="[^"]*"', "", makale)                       # bağlantı adresleri sayı değildir
        makale = re.sub(r"<svg.*?</svg>", lambda m: re.sub(r'(?:x|y|width|height|rx|viewBox)="[^"]*"', "", m.group(0)),
                        makale, flags=re.S)                               # grafik çizim ölçüleri
        metin = html.unescape(re.sub(r"<[^>]+>", " ", makale))
        izin = izinli(snap)
        yabanci = sorted(x for x in sayilar(metin) if x not in izin and round(x, 1) not in izin)
        self.assertEqual(yabanci, [], "anlık görüntüde olmayan sayı")

    def test_kucuk_grupta_oran_yok(self):
        snap = json.load(open(SNAP_YOLU, encoding="utf-8"))
        kucuk = [g for g in snap["magazalar"] + snap["kategoriler"] if g["adet"] < snap["parametreler"]["grup_en_az"]]
        self.kur([urun(i) for i in range(12)])
        h = self.oku("rapor/black-friday-2026")
        for g in kucuk:
            satir = re.search(r"<tr><th scope=\"row\">Diğer \(\d+ (?:mağaza|kategori)[^<]*</th>((?:<td>[^<]*</td>)+)</tr>",
                              h)
            self.assertIsNotNone(satir)
        for t in re.findall(r"<tr><th scope=\"row\">Diğer[^<]*</th>((?:<td>[^<]*</td>)+)</tr>", h):
            hucreler = re.findall(r"<td>([^<]*)</td>", t)
            adet = int(hucreler[0].replace(".", ""))
            if adet < snap["parametreler"]["grup_en_az"]:
                self.assertNotIn("%", "".join(hucreler))
        # yapay küçük grup: oran hesaplanmaz
        s2 = dict(snap, magazalar=[dict(snap["magazalar"][0], adet=5, dusus_orani=None, ortanca_dusus=None,
                                        anahtar="diger", grup_sayisi=1)])
        h2 = URET.bf2026_html(s2, {"magaza": {}, "kategori": {}, "urun": {}}, "1", "", [], [])
        satir = re.search(r"Diğer \(1 mağaza[^<]*</th>((?:<td>[^<]*</td>)+)", h2).group(1)
        self.assertNotIn("%", satir)

    def test_rapor_yoksa_sayfa_ve_baglanti_yok(self):
        self.kur([urun(i) for i in range(12)], snap=False)
        self.assertFalse(os.path.exists(os.path.join(self.d, "rapor")))
        for kok, _, dosyalar in os.walk(self.d):
            for f in dosyalar:
                if f.endswith(".html"):
                    self.assertNotIn('href="/rapor/', open(os.path.join(kok, f), encoding="utf-8").read(), f)
        self.assertNotIn("/rapor/", open(os.path.join(self.d, "sitemap.xml"), encoding="utf-8").read())
        # önceden üretilmiş rapor sayfası, anlık görüntü kaldırılınca silinir
        self.kur([urun(1)])
        self.assertTrue(os.path.exists(os.path.join(self.d, "rapor", "index.html")))
        os.remove(os.path.join(self.rapor_d, "black-friday-2026.json"))
        self.kur([urun(1)], snap=False)
        self.assertFalse(os.path.exists(os.path.join(self.d, "rapor")))

    def test_anlik_goruntu_tutarli(self):
        snap = json.load(open(SNAP_YOLU, encoding="utf-8"))
        s, N = snap["siniflar"], snap["evren"]["kohort"]
        self.assertEqual(s["dusus"] + s["ayni"] + s["artis"], N)
        self.assertEqual(sum(k["adet"] for k in snap["dusus_kovalari"]), s["dusus"])
        self.assertEqual(sum(g["adet"] for g in snap["magazalar"]), N)
        self.assertEqual(sum(g["adet"] for g in snap["kategoriler"]), N)
        self.assertGreaterEqual(N, 500)
        self.assertLess(snap["bilesim"]["en_buyuk_magaza_yuzde"], 70)


if __name__ == "__main__":
    unittest.main()
