#!/usr/bin/env python3
"""Black Friday 2026 veri raporu — bir kez çalıştırılan (yeniden çalıştırılabilir) analiz.

veri.json + veri-N.json'daki yayınlanmış ürünlerin fiyat geçmişinden (gecmis) Düşero'nun Black Friday'den önce zaten
izlediği ürünleri (kohort) çıkarır ve makalede kullanılan TÜM sayıları seo/raporlar/black-friday-2026.json'a dondurur.
Makale (seo/uret.py → /rapor/black-friday-2026/) yalnızca bu dosyadan üretilir; fiyatlar sonradan değişse de sayılar
değişmez. Dosya varsa üzerine yazmak için --yenile gerekir.

Kullanım: python3 seo/rapor_bf2026.py [site_dizini] [--yenile] [--goster]

Veri hakkında (yayin.py): gecmis = [[unix_saniye, fiyat], ...], şimdiki fiyat hariç, son 90 gün, en fazla 30 nokta.
Seyreltme ilk/son kaydı, en düşük/en yüksek fiyatı ve fiyatın değiştiği her noktanın öncesini ve kendisini korur;
yalnızca fiyatın sabit kaldığı aralıklar seyreltilir. Bu yüzden fiyat, kayıtlardan basamak fonksiyonu olarak
(bir kayıttan sonrakine kadar aynı fiyat) yeniden kurulur ve ortanca, kayıt sayısına göre değil SÜREYE göre alınır
(seyreltilen sabit aralıklar ortancayı kaydırmasın). Şimdiki fiyat (fiyat, teyit anı) son kayıt olarak eklenir.
"""
import json
import os
import statistics
import sys
from datetime import datetime, timedelta, timezone

TR = timezone(timedelta(hours=3))
_ARG = [a for a in sys.argv[1:] if not a.startswith("--")]
KOK = os.path.abspath(_ARG[0] if _ARG else os.path.join(os.path.dirname(__file__), ".."))
CIKTI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raporlar", "black-friday-2026.json")


def an(y, a, g, s=0, d=0, sn=0):
    return int(datetime(y, a, g, s, d, sn, tzinfo=TR).timestamp())


# ---- yöntem parametreleri (makalenin "Yöntem" bölümü bunlardan yazılır) ----
P = {
    "baz_bas": an(2026, 11, 1),                 # önceki dönem en erken 1 Kasım 00:00
    "baz_son": an(2026, 11, 23, 23, 59, 59),    # önceki dönem 23 Kasım sonu
    "pencere_bas": an(2026, 11, 24),            # Black Friday haftası 24–28 Kasım
    "pencere_son": an(2026, 11, 28, 23, 59, 59),
    "bf_gunu": an(2026, 11, 27, 12),            # Black Friday (27 Kasım) öğle saatindeki fiyat
    "bf_gunu_son": an(2026, 11, 27, 23, 59, 59),
    "pencere_en_az_okuma": 2,                   # haftada en az 2 okuma, en az biri 27 Kasım sonuna kadar (tek bir
                                                # 28 Kasım akşamı okuması Black Friday fiyatını göstermez)
    "baz_en_az_saat": 72,                       # önceki dönemde en az 3 gün izlenmiş olmalı
    "en_az_kayit": 3,                           # ürünün en az 3 fiyat kaydı (şimdiki fiyat hariç)
    "baz_en_az_okuma": 2,                       # önceki dönemin İÇİNDE en az 2 okuma (eski bir kaydın taşınması yetmez)
    "esik_yuzde": 5,                            # ±%5: gerçek düşüş / değişmedi / arttı
    "zam_gun": 14,                              # "önce zam" araması: pencereden önceki 14 gün ...
    "zam_once_gun": 7,                          # ... ve ondan önceki 7 günün seviyesiyle karşılaştırılır
    "zam_yuzde": 5,
    "grup_en_az": 30,                           # mağaza/kategori kırılımı en az bu kadar üründe
    "celiski_saat": 1, "celiski_yuzde": 20,     # 1 saat içinde %20'den fazla farklı iki okuma: çelişkili (varyant/satıcı) ürün ayıklanır
    "suphe_kat": 2.0,                           # kohort döneminde en yüksek / en düşük > 2 ise ürün ayıklanır (KARS_ORAN)
    "denetim_alt": 0.15, "denetim_ust": 8.0,    # programın ürün denetimi sıçrama eşikleri (kasim_firsat DENETIM_SICRAMA_*)
}


# En büyük düşüşler tek tek incelendi (veri 28.11.2026 20:20); hatalı okuma / farklı ürün şüphesi olanlar kohorttan
# çıkarılır. Neden makalenin Yöntem bölümünde sayıyla yazılır.
ELLE_AYIKLANAN = {
    "d619f477137d": "ilk okuma Black Friday fiyatıyla aynı (284,57 TL), aynı gün 549 TL okundu: farklı satıcı/varyant şüphesi",
}


def veri_oku():
    with open(os.path.join(KOK, "veri.json"), encoding="utf-8") as f:
        v = json.load(f)
    hep = list(v.get("urunler") or [])
    for i in range(1, len(v.get("parcalar") or []) + 1):
        y = os.path.join(KOK, f"veri-{i}.json")
        if os.path.exists(y):
            with open(y, encoding="utf-8") as f:
                hep += json.load(f)
    gor, tek = set(), []
    for u in hep:
        if isinstance(u, dict) and u.get("id") and u["id"] not in gor:
            gor.add(u["id"])
            tek.append(u)
    return v, tek


def noktalar(u):
    """[(ts, fiyat)] zamana göre; şimdiki fiyat (teyit anında) en sona eklenir."""
    n = sorted((int(t), float(p)) for t, p, *_ in (u.get("gecmis") or []) if p and p > 0)
    if u.get("fiyat") and u.get("teyit") and (not n or int(u["teyit"]) > n[-1][0]):
        n.append((int(u["teyit"]), float(u["fiyat"])))
    return n


def fiyat_anda(n, t):
    """Basamak fonksiyonu: t anındaki son bilinen fiyat (t ilk kayıttan önceyse None)."""
    p = None
    for ts, f in n:
        if ts > t:
            break
        p = f
    return p


def aralik(n, bas, son):
    """[bas, son] aralığında geçerli fiyat parçaları: [(süre_sn, fiyat)]."""
    parcalar = []
    for i, (ts, f) in enumerate(n):
        b = max(ts, bas)
        s = min(n[i + 1][0] if i + 1 < len(n) else son, son)
        if s > b:
            parcalar.append((s - b, f))
    return parcalar


def sure_ortancasi(parcalar):
    toplam = sum(s for s, _ in parcalar)
    yarim, birikim = toplam / 2, 0
    for s, f in sorted(parcalar, key=lambda x: x[1]):
        birikim += s
        if birikim >= yarim:
            return f
    return None


def kova(dusus):
    for alt, ust, ad in ((5, 10, "%5–10"), (10, 20, "%10–20"), (20, 30, "%20–30"), (30, 1000, "%30 ve üzeri")):
        if alt <= dusus < ust:
            return ad
    return None


def yuzde(a, b):
    return round(a / b * 100, 1) if b else None


def analiz(urunler, guncelleme):
    son_veri = min(P["pencere_son"], guncelleme)
    dislanan = {"az_kayit": 0, "gec_baslayan": 0, "onceki_donemde_az_okuma": 0, "pencerede_okuma_yok": 0,
                "supheli_sicrama": 0, "celiskili_okuma": 0, "denetim_esigi": 0, "elle_ayiklanan": 0}
    gecmisli = [u for u in urunler if u.get("gecmis")]
    kohort = []
    for u in gecmisli:
        n = noktalar(u)
        kayit = len(u.get("gecmis") or [])
        if kayit < P["en_az_kayit"]:
            dislanan["az_kayit"] += 1
            continue
        ilk = n[0][0]
        baz_bas = max(ilk, P["baz_bas"])
        if P["baz_son"] - baz_bas < P["baz_en_az_saat"] * 3600:
            dislanan["gec_baslayan"] += 1
            continue
        if sum(1 for t, _ in n if baz_bas <= t <= P["baz_son"]) < P["baz_en_az_okuma"]:
            dislanan["onceki_donemde_az_okuma"] += 1
            continue
        pencere_okuma = [t for t, _ in n if P["pencere_bas"] <= t <= son_veri]
        if len(pencere_okuma) < P["pencere_en_az_okuma"] or min(pencere_okuma) > P["bf_gunu_son"]:
            dislanan["pencerede_okuma_yok"] += 1
            continue
        donem = aralik(n, baz_bas, son_veri)
        fl = [f for _, f in donem]
        if max(fl) > min(fl) * P["suphe_kat"]:
            dislanan["supheli_sicrama"] += 1
            continue
        donem_okuma = [(t, f) for t, f in n if baz_bas <= t <= son_veri]
        if any(abs(f2 - f1) > min(f1, f2) * P["celiski_yuzde"] / 100 and t2 - t1 <= P["celiski_saat"] * 3600
               for (t1, f1), (t2, f2) in zip(donem_okuma, donem_okuma[1:])):
            dislanan["celiskili_okuma"] += 1
            continue
        baz = sure_ortancasi(aralik(n, baz_bas, P["baz_son"]))
        bf = min(f for t, f in n if P["pencere_bas"] <= t <= son_veri)     # pencere İÇİNDEKİ okumaların en düşüğü
        if not (P["denetim_alt"] * baz <= bf <= P["denetim_ust"] * baz):
            dislanan["denetim_esigi"] += 1
            continue
        if u["id"] in ELLE_AYIKLANAN:
            dislanan["elle_ayiklanan"] += 1
            continue
        degisim = (bf - baz) / baz * 100
        once = [f for t, f in n if t < P["pencere_bas"]]
        r = {"id": u["id"], "baslik": u["baslik"], "magaza": u.get("magaza_ad") or u.get("magaza"),
             "kategori": u.get("kategori"), "kategori_ad": u.get("kategori_ad"), "baz": baz, "bf": bf,
             "bf27": fiyat_anda(n, P["bf_gunu"]), "degisim": degisim, "ilk": ilk, "n": n,
             "once_en_dusuk": min(once) if once else None, "eski_fiyat": u.get("eski_fiyat"), "yuzde": u.get("yuzde"),
             "kanal_yuzde": u.get("kanal_yuzde"), "fiyat": u.get("fiyat"), "seyrek": kayit >= 30}
        r["sinif"] = ("dusus" if degisim <= -P["esik_yuzde"] else "artis" if degisim >= P["esik_yuzde"] else "ayni")
        kohort.append(r)
    return kohort, dislanan, len(gecmisli)


def dagilim(ls):
    d = {"dusus": 0, "ayni": 0, "artis": 0}
    for r in ls:
        d[r["sinif"]] += 1
    return d


def grup(kohort, anahtar, ad_anahtar):
    g = {}
    for r in kohort:
        g.setdefault(r[anahtar], {"ad": r[ad_anahtar] or r[anahtar], "ls": []})["ls"].append(r)
    satirlar, diger = [], []
    for k, d in sorted(g.items(), key=lambda x: -len(x[1]["ls"])):
        if len(d["ls"]) >= P["grup_en_az"]:
            dd = dagilim(d["ls"])
            dus = [-r["degisim"] for r in d["ls"] if r["sinif"] == "dusus"]
            satirlar.append({"anahtar": k, "ad": d["ad"], "adet": len(d["ls"]), **dd,
                             "dusus_orani": yuzde(dd["dusus"], len(d["ls"])),
                             "ortanca_dusus": round(statistics.median(dus), 1) if dus else None})
        else:
            diger += d["ls"]
    if diger:
        dd = dagilim(diger)
        kucuk = len(diger) < P["grup_en_az"]          # küçük gruba oran yazılmaz, yalnız sayılar
        satirlar.append({"anahtar": "diger", "ad": "Diğer (her biri 30 üründen az)", "adet": len(diger), **dd,
                         "grup_sayisi": len({r[anahtar] for r in diger}),
                         "dusus_orani": None if kucuk else yuzde(dd["dusus"], len(diger)), "ortanca_dusus": None})
    return satirlar


def main():
    if os.path.exists(CIKTI) and "--yenile" not in sys.argv and "--goster" not in sys.argv:
        print("Rapor dosyası zaten var (dondurulmuş). Yeniden hesaplamak için --yenile.")
        return
    v, urunler = veri_oku()
    guncelleme = int(v.get("guncelleme") or 0)
    kohort, dislanan, gecmisli = analiz(urunler, guncelleme)
    N = len(kohort)
    dd = dagilim(kohort)
    dus = sorted(-r["degisim"] for r in kohort if r["sinif"] == "dusus")
    kovalar = {}
    for x in dus:
        k = kova(x)
        kovalar[k] = kovalar.get(k, 0) + 1
    # Black Friday haftası tüm geçmişin en düşüğü mü?
    bf_dip = sum(1 for r in kohort if r["once_en_dusuk"] is not None and r["bf"] <= r["once_en_dusuk"] * 1.0005)
    bf_yeni_dip = sum(1 for r in kohort if r["once_en_dusuk"] is not None and r["bf"] < r["once_en_dusuk"] * 0.995)
    # "Önce zam sonra indirim": tek bir yüksek okuma (pazar yerinde başka satıcı) zam sayılmasın diye seviyeler
    # SÜRE ortancasıyla ölçülür. Önce = pencereden önceki 21.–14. günlerin ortancası; zam dönemi = son 14 günün
    # ortancası. Desen: zam dönemi önceki seviyenin en az %5 üstünde, haftanın en düşüğü zam döneminin en az %5 altında
    # ama önceki seviyenin altında değil. Bu, en az 21 günlük geçmişi olan ürünlerde bakılabilir.
    z_bas = P["pencere_bas"] - P["zam_gun"] * 86400
    z_once = z_bas - P["zam_once_gun"] * 86400
    zam_aday = [r for r in kohort if r["ilk"] <= z_once]
    zam_olan, zam = [], []
    for r in zam_aday:
        once_sev = sure_ortancasi(aralik(r["n"], z_once, z_bas))
        zam_sev = sure_ortancasi(aralik(r["n"], z_bas, P["pencere_bas"]))
        if once_sev and zam_sev and zam_sev >= once_sev * (1 + P["zam_yuzde"] / 100):
            zam_olan.append(r)
            if r["bf"] <= zam_sev * (1 - P["esik_yuzde"] / 100) and r["bf"] >= once_sev * 0.995:
                zam.append(r)
    # mağazanın üstü çizili fiyatı (iddia) ile ölçülen değişim: yalnız şimdiki fiyatı hâlâ BF fiyatı olan ürünlerde
    iddia = [r for r in kohort if r["yuzde"] and r["fiyat"] and abs(r["fiyat"] - r["bf"]) <= r["bf"] * 0.005]
    iddia_ozet = None
    if iddia:
        fark = [r["yuzde"] - max(0.0, -r["degisim"]) for r in iddia]
        iddia_ozet = {"adet": len(iddia), "iddia_ortanca": statistics.median(r["yuzde"] for r in iddia),
                      "olculen_ortanca": round(statistics.median(max(0.0, -r["degisim"]) for r in iddia), 1),
                      "olculen_5_alti": sum(1 for r in iddia if -r["degisim"] < P["esik_yuzde"]),
                      "iddia_olcumu_10_puan_asan": sum(1 for x in fark if x > 10)}
    ilk10 = sorted((r for r in kohort if r["sinif"] == "dusus"), key=lambda r: r["degisim"])[:10]
    magaza_pay = sorted(((m, sum(1 for r in kohort if r["magaza"] == m)) for m in {r["magaza"] for r in kohort}),
                        key=lambda x: -x[1])
    kat_pay = sorted(((k, sum(1 for r in kohort if r["kategori"] == k)) for k in {r["kategori"] for r in kohort}),
                     key=lambda x: -x[1])
    kohort_bas = min(r["ilk"] for r in kohort) if kohort else None
    snap = {
        "kimlik": "black-friday-2026", "surum": 1,
        "baslik": None,                       # başlık uret.py'de bu dosyadaki sayılardan kurulur
        "olusturma": int(datetime.now(TR).timestamp()), "veri_zamani": guncelleme,
        "parametreler": P,
        "evren": {"yayindaki_urun": len(urunler), "gecmisli_urun": gecmisli, "dislanan": dislanan, "kohort": N,
                  "kohort_ilk_kayit": kohort_bas},
        "siniflar": dd, "siniflar_yuzde": {k: yuzde(x, N) for k, x in dd.items()},
        "dusus_kovalari": [{"ad": k, "adet": kovalar.get(k, 0)} for k in ("%5–10", "%10–20", "%20–30", "%30 ve üzeri")],
        "ortanca_dusus": round(statistics.median(dus), 1) if dus else None,
        "bf_en_dusuk": {"adet": bf_dip, "yuzde": yuzde(bf_dip, N), "yeni_dip": bf_yeni_dip, "yeni_dip_yuzde": yuzde(bf_yeni_dip, N)},
        "zam_sonra_indirim": {"aday": len(zam_aday), "zam_olan": len(zam_olan), "adet": len(zam)},
        "iddia_olcum": iddia_ozet, "iddia_kapsam": {"ust_cizili_olan_tum_urun": sum(1 for u in urunler if u.get("yuzde")),
                                                     "kohortta": len(iddia)},
        "elle_ayiklanan_neden": list(ELLE_AYIKLANAN.values()),
        "bilesim": {"en_buyuk_magaza": magaza_pay[0][0] if magaza_pay else None,
                    "en_buyuk_magaza_adet": magaza_pay[0][1] if magaza_pay else 0,
                    "en_buyuk_magaza_yuzde": yuzde(magaza_pay[0][1], N) if magaza_pay else None,
                    "ilk_iki_magaza_yuzde": yuzde(sum(x for _, x in magaza_pay[:2]), N) if magaza_pay else None,
                    "en_buyuk_kategori_yuzde": yuzde(kat_pay[0][1], N) if kat_pay else None,
                    "magaza_sayisi": len(magaza_pay), "kategori_sayisi": len(kat_pay)},
        "magazalar": grup(kohort, "magaza", "magaza"), "kategoriler": grup(kohort, "kategori", "kategori_ad"),
        "en_buyuk_dususler": [{"id": r["id"], "baslik": r["baslik"], "magaza": r["magaza"], "baz": round(r["baz"], 2),
                               "bf": round(r["bf"], 2), "degisim": round(r["degisim"], 1)} for r in ilk10],
    }
    if "--goster" in sys.argv:
        print(json.dumps({k: v_ for k, v_ in snap.items() if k != "en_buyuk_dususler"}, ensure_ascii=False, indent=1))
        for r in snap["en_buyuk_dususler"]:
            print(r["degisim"], r["magaza"], r["baz"], "→", r["bf"], r["baslik"][:80], r["id"])
        return snap, kohort
    os.makedirs(os.path.dirname(CIKTI), exist_ok=True)
    with open(CIKTI, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    print("yazıldı:", CIKTI, "· kohort", N)


if __name__ == "__main__":
    main()
