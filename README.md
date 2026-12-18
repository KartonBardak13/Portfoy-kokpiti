Portföy Kokpiti

TEFAS yatırım/katılım fonları, altın (ons + gram), kripto varlıklar ve TCMB spot döviz kurları için gizlilik odaklı, tek sayfalık canlı portföy takip uygulaması.

Öne Çıkan Özellikler

%100 Gizlilik & Public-Safe: Bu depoda hiçbir gerçek kişiye ait portföy verisi bulunmaz. Eklediğiniz varlıklar yalnızca kendi cihazınızın tarayıcı hafızasında (localStorage) tutulur.

Şifreli Yedek (AES-GCM 256): Portföyünüzü parola korumalı .json dosyası olarak dışa/içe aktarabilir, telefon ve bilgisayar arasında güvenle taşıyabilirsiniz.

Tüm TEFAS YAT Fonları: pytefas aracılığıyla yeni resmi TEFAS JSON API'sinden tüm YAT fonlarının güncel fiyatları data.json içine çekilir. funds.json listesindeki fonların ise günlük kapanış geçmişi history.json içinde biriktirilir.

Gerçek Spot Kurlar: USD/TRY ve EUR/TRY doğrudan TCMB today.xml bülteninden alınır (USDT/TRY'den ayrı tutulur).

Altın Ons + Gram Çift Gösterim: PAXG / altın geçen her yerde ons ve gram karşılıkları birlikte hesaplanır.

Küresel Odaklı Hibrit Özet & AI: CNBC, GoldSeek/World Gold Council, CoinDesk, Cointelegraph, Bloomberg HT haber başlıkları ve Forex Factory haftalık yüksek etkili ekonomik takvim toplanır. İsteğe bağlı GEMINI_API_KEY eklendiğinde gemini-3.8-flash (yedek: gemini-3.5-flash-lite) ile 4–5 maddelik Türkçe özet üretilir; anahtar yoksa otomatik kural tabanlı özet çalışır.

İsteğe Bağlı Vadeli Hesap Modülü: Varsayılan olarak tamamen gizlidir. Sadece Ayarlar → Vadeli Hesap / Mevduat özelliğini göster anahtarı açıldığında aktif olur; basit/bileşik getiri, gün sayısı ve stopaj hesaplarını içerir.

Sıfır Tahmini Geçmiş: Geçmiş grafikler yalnızca gerçek günlük kayıtlardan (history.json, localStorage anlık görüntüleri, isteğe bağlı CoinGecko veya CSV) çizilir.

GitHub'a Adım Adım Yükleme ve Kurulum

Dosyaları depoya yükleyin (KartonBardak13/Portfoy-kokpiti):

Kök dizin: index.html, fetch_data.py, funds.json, requirements.txt, manifest.json, icon.svg, sw.js, .gitignore, LICENSE, README.md

Alt klasör: .github/workflows/update.yml

Not: GitHub web arayüzünde .github/workflows/update.yml oluştururken "Add file → Create new file" deyip dosya adı kutusuna doğrudan .github/workflows/update.yml yazmanız yeterlidir; klasörler otomatik açılır.

GitHub Actions yazma iznini açın:

Repo → Settings → Actions → General → Workflow permissions

"Read and write permissions" seçeneğini işaretleyip Save deyin.

Ücretsiz Gemini API Anahtarını ekleyin (Opsiyonel ama önerilir):

Google AI Studio üzerinden ücretsiz bir API anahtarı oluşturun.

Repo → Settings → Secrets and variables → Actions → New repository secret

Name: GEMINI_API_KEY

Secret: aldığınız anahtar → Add secret.
(Bu anahtar GitHub'da şifreli saklanır, hiçbir zaman index.html veya tarayıcıya gitmez.)

İlk veri çekimini manuel başlatın:

Repo → Actions → Gunluk Piyasa Verilerini Guncelle → Run workflow

mode: full seçip başlatın. Tamamlandığında repoda data.json ve history.json dosyaları otomatik oluşur.

GitHub Pages'i açın:

Repo → Settings → Pages

Source: Deploy from a branch, Branch: main / / (root) → Save.

Birkaç dakika içinde siteniz https://kartonbardak13.github.io/Portfoy-kokpiti/ adresinde açılır.

Önemli Notlar

60 Günlük Cron Kuralı: GitHub, herkese açık depolarda 60 gün boyunca manuel commit yapılmazsa zamanlanmış Action görevlerini uyutabilir (bot commitleri sayacı sıfırlamaz). Durursa Actions sekmesinden "Enable workflow" ile tekrar açabilirsiniz.

iOS Safari Uyarısı: iPhone/iPad kullanıcılarının siteyi "Ana Ekrana Ekle" ile kurması ve düzenli şifreli yedek alması önerilir; aksi halde Safari 7 gün etkileşim yoksa localStorage'ı silebilir.

Geçmiş Grafiği Eklemek İstediğiniz Yeni Fon: funds.json içindeki funds listesine 3 harfli fon kodunu ekleyin. Günlük fiyat araması/güncellemesi zaten tüm YAT fonları için otomatik çalışır.

Yasal Uyarı: Bu araç yalnızca kişisel takip ve bilgilendirme amaçlıdır; yatırım tavsiyesi değildir.
