import os
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from google import genai

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

client = genai.Client(api_key=GEMINI_API_KEY)


def resmi_gazete_cek():
    """Resmi Gazete ana sayfasından günün ilanlarını çeker."""
    try:
        url = "https://www.resmigazete.gov.tr/"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        ilanlar = []
        for a in soup.find_all("a", href=True):
            metin = a.get_text(strip=True)
            link = a["href"]
            if len(metin) > 15:
                tam_link = link if link.startswith("http") else f"https://www.resmigazete.gov.tr/{link.lstrip('/')}"
                ilanlar.append(f"- {metin} ({tam_link})")
        return "=== RESMİ GAZETE ===\n" + "\n".join(ilanlar[:60])
    except Exception as e:
        return f"=== RESMİ GAZETE ===\nVeri çekilemedi: {e}"


def dinamik_siteleri_cek():
    """Kariyer Kapısı, Kamu İlan (SBB) ve İŞKUR duyurularını sanal tarayıcı ile çeker."""
    hedefler = [
        ("KAMU İLAN (SBB)", "https://kamuilan.sbb.gov.tr/"),
        ("KARİYER KAPISI", "https://isealimkariyerkapisi.cbiko.gov.tr/"),
        ("İŞKUR DUYURULAR", "https://www.iskur.gov.tr/duyurular/"),
    ]
    sonuclar = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        for ad, url in hedefler:
            try:
                page.goto(url, timeout=25000, wait_until="domcontentloaded")
                page.wait_for_timeout(4000)  # JavaScript'in yüklenmesi için bekle
                metin = page.inner_text("body")
                # Gereksiz boşlukları temizle ve ilk 4000 karakteri al
                temiz_metin = "\n".join([s.strip() for s in metin.splitlines() if len(s.strip()) > 10])
                sonuclar.append(f"=== {ad} ({url}) ===\n{temiz_metin[:4000]}")
            except Exception as e:
                sonuclar.append(f"=== {ad} ===\nErişim hatası (IP engeli veya zaman aşımı): {e}")

        browser.close()

    return "\n\n".join(sonuclar)


def yapay_zeka_ile_filtrele(tum_veriler):
    """Tüm kaynakları Gemini'ye okutup sadece ilgili ilanları ayıklar."""
    prompt = f"""
Sen bir kamu personeli ilan takip ajanısın.
Kullanıcı Profili: Elektrik-Elektronik Mühendisi. KPSS (P3 / Lisans) ve E-KPSS ile kamu kurumlarına veya İŞKUR üzerinden mühendis/engelli kamu kadrolarına başvurmak istiyor.

Görevlerin:
1. Aşağıdaki verilerden SADECE Elektrik-Elektronik Mühendisliği, Mühendis alımı, KPSS, E-KPSS, ÖSYM veya kamu personel/işçi alımı ile ilgili olanları seç.
2. Aynı ilan birden fazla kaynakta geçiyorsa tek seferde yaz.
3. Alakasız yönetmelikleri, ihale ilanlarını, doktor/hemşire/akademisyen gibi ilgisiz kadroları tamamen ele.
4. Eğer kullanıcıya uygun HİÇBİR ilan yoksa sadece "YOK" yaz.
5. Uygun ilan varsa her biri için şu net formatı kullan:
   • Kurum / Başlık
   • Tür: (KPSS / E-KPSS / İŞKUR / Belirsiz)
   • Kısa Özet (Son tarih veya şart görünüyorsa ekle)
   • Kaynak Linki

Ham Veriler:
{tum_veriler}
"""
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    return response.text.strip()


def telegrama_gonder(mesaj):
    """Sonucu Telegram'a gönderir (4096 karakter sınırını korur)."""
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    tam_mesaj = f"🚨 Günün KPSS / E-KPSS İlan Özeti\n\n{mesaj}"

    # Uzun mesajları bölerek gönder
    for i in range(0, len(tam_mesaj), 4000):
        parca = tam_mesaj[i : i + 4000]
        requests.post(
            url,
            json={"chat_id": TELEGRAM_CHAT_ID, "text": parca},
            timeout=15,
        )


if __name__ == "__main__":
    print("Veriler çekiliyor...")
    rg = resmi_gazete_cek()
    dinamik = dinamik_siteleri_cek()
    tum_veriler = f"{rg}\n\n{dinamik}"

    print("Yapay zeka analiz ediyor...")
    sonuc = yapay_zeka_ile_filtrele(tum_veriler)

    if sonuc.upper() != "YOK":
        telegrama_gonder(sonuc)
        print("Uygun ilanlar Telegram'a gönderildi.")
    else:
        print("Bugün uygun ilan bulunamadı.")
