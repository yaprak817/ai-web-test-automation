# Sistem mimarisi

## Çalışma zamanı

Docker Compose uygulama ve yerel Ollama servislerini çalıştırır. FastAPI dashboard/API'si, kontrollü demo sayfaları ve bounded iş kuyruğu uygulama container'ındadır. Tarama işleri aynı origin içinde düşük sıklıkta Playwright Chromium ile gezinir. SQLite çalışma durumu ve raporları saklar; `/data` named volume'u rapor, ekran görüntüsü ve logları kalıcı tutar.

```text
Dashboard / API
      │
      ├── FastAPI iş kuyruğu ── Playwright Chromium ── same-origin crawler
      │                                  │
      │                                  ├── DOM + ARIA snapshot
      │                                  ├── page validation / challenge stop
      │                                  └── evidence-led module discovery
      │                                              │
      │                         rule analysis ── dynamic test generation
      │                                │                     │
      │                       test runner ── Local Ollama / optional OpenAI commentary
      │                                                      │
      └── dashboard / exports ◀── report + root cause ◀─────┘
                              │
                 SQLite + JSON + screenshots + logs (/data)
```

## Bileşen sınırları

- `browser/`: URL ve ağ güvenliği, bounded DOM snapshot, erişilebilirlik ağacı, sayfa doğrulama ve ortak navigasyon sınıflandırması.
- `discovery/`: sayfa sınırı/derinlik sınırı olan same-origin crawler; DOM ve ARIA sinyalleriyle sayfa/modül/öğe ilişkileri.
- `ai_engine/`: deterministik kurallar ile seçilebilir Local Ollama veya isteğe bağlı OpenAI yorumu. Yerel ve bulut LLM çağrıları test yürütmesinden sonra yapılır; test üretimini ya da sonucunu değiştiremez.
- `test_generator/`: keşfedilen modül ve kanıtlara göre test üretir; kabul ölçütü olmayan iş davranışını BLOCKED yapar.
- `test_runner/`: her testi izole browser context'te çalıştırır; geçmeden önce render edilmiş sayfa sınıflandırması yapar.
- `self_healing/`: kayıtlı locator başarısızsa tekil role/placeholder/label/text alternatifini dener; belirsiz eşleşme manuel incelemede kalır.
- `reporting/`: sistem haritası, modül/test kapsamı, kök nedenler ve HTML/JSON/CSV ihracı.
- `database/`: SQLite durum, ilerleme ve kalıcı çalışma geçmişi.
- `frontend/`: sistem haritası, modül ve öğe envanteri, test kapsamı, kök neden, AI modu ve dışa aktarım dashboard'u.

## Sayfa doğrulama durumu

`POST /api/scans` üzerindeki HTTP 202, yalnızca işin kuyruğa alındığını söyler. Hedef sayfa durumu ayrı hesaplanır. `assess_page()` durum, final URL/yönlendirme zinciri, başlık, görünür metin, başlık/landmark sinyalleri, görünür öğeler ve güvenlik göstergelerini bir arada kullanır.

- `ready`: anlamlı title, yeterli görünür içerik ve yapısal sayfa sinyali var.
- `blocked`: CAPTCHA, access challenge, engel status/path'i veya origin dışına yönlendirme saptandı. Sayfa genişletilmez ve test etkileşimi yapılmaz.
- `site_error`: HTTP 4xx/5xx veya açık hedef ağ hatası.
- `insufficient_evidence`: render alınsa da hedef içeriği doğrulanamadı veya navigasyon zaman aşımına uğradı.
- `automation_error`: browser/Playwright altyapı hatası.

Yalnızca `ready` sayfalar için testler yürütülür. CAPTCHA ve engelleri aşmak için bekleme, tıklama veya form doldurma yoktur. HTTP 202 tek başına PASS değildir.

## Keşif ve test üretimi

Snapshot DOM'dan görünür öğe, rol/ad, başlık, landmark, form, tekrarlanan grup ve ürün işaretleyicisi toplar; Playwright `aria_snapshot()` içindeki rolleri de kaydeder. Arama/kategori/filtre/sıralama/listing/detay tanımları siteye özgü sabit locator'lara bağlı değildir. Locator ipuçları, gözlemden üretilir ve gerektiğinde alternatif stratejiyle onarılır.

Modül nesnesindeki `source=observed` doğrudan yapısal kanıtı; `source=inferred` tekrarlı öğe/metin sinyallerinden çıkarımı belirtir. Bu sinyaller iş kuralı olarak yorumlanmaz. Üretilen her senaryo `generation_reason` ve `generation_evidence` taşır. Kontrol görünürlüğü doğrulanabilir; arama sonucu doğruluğu, kategori kabulü, sıralama iş kuralı, auth ve sunucu tarafı form kuralı açıklanmadıysa BLOCKED kalır. Form gönderimi uzakta veri değiştirebileceğinden yapılmaz.

## Yerel LLM servisi

`ollama` servisi `ollama/ollama:0.40.21` container'ında `local-ai` Compose profili ile isteğe bağlı çalışır. Yalnızca Compose ağına katılır; host portu yayınlamaz. `OLLAMA_NO_CLOUD=1` uzak çıkarım ve web aramasını kapatır. Ölçülen varsayılan `qwen3:1.7b` modelidir; `qwen3:4b` `.env` ile seçilebilir. Varsayılan kurulum yalnızca seçili primary modeli indirir. Eşzamanlı yüklenmiş model ve üretim isteği sayısı birdir. İlk 2048 token ölçümünde şemalı yanıtın kesilmesi üzerine context 4096 tokena çıkarılmıştır. Thinking kapalıdır ve her istek `keep_alive=0` ile tamamlanır.

Tam HTML gönderilmez. En fazla dört sayfadan başlık, rol, grup sayısı ve az sayıda kontrol özeti çıkarılır; test hataları kısa biçimde gözlem kimliklerine bağlanır. Kaynak gözlemler untrusted data olarak taşınır. Yerel sonuçlar Pydantic şemasından, izinli modül kimliklerinden ve gerçek gözlem referanslarından geçer; geçmeyen öğeler reddedilmiş çıkarım olarak raporlanır. Modelin terminal veya tarayıcı aracı yoktur. Kaynak ölçüm döngüsü Ollama container'ının cgroup CPU/RAM değerlerini ve erişilebiliyorsa `nvidia-smi` GPU/VRAM değerlerini `ollama_telemetry` volume'undaki son örneğe yazar; uygulama bunu salt okunur bağlar.

Windows NVIDIA GPU geçişi Docker Desktop WSL 2 backend gerektirir. Gerçek model isteği `api/ps` içindeki Ollama VRAM tahsisiyle; GPU/CPU kullanımı container telemetrisiyle ayrıca doğrulanır. API telemetrisi yoksa dashboard değeri doğrulanamadı olarak gösterir.

## AI kısıtları

Kural modu API anahtarı olmadan çalışır. Dashboard kural, yerel ve bulut modlarını sunar. `/api/capabilities` yalnızca OpenAI anahtarının yapılandırılıp yapılandırılmadığını ve model/servis durumunu döndürür; anahtarın kendisini açığa çıkarmaz. İstek AI modunu seçse de servis veya model yoksa ya da çağrı başarısızsa tarama kural sonucuyla devam eder.

LLM'ye sınırlı ve hassas veriden arındırılmış sayfa özetleri, açıkça güvenilmeyen girdi olarak ve uygulamanın ürettiği gözlem kimlikleriyle verilir. Çıktı JSON Schema ve Pydantic ile doğrulanır; sadece izin verilen observation ID'lere atıf yapan yorum gösterilir. LLM önerileri deterministik test durumunu ya da root-cause etiketini değiştirmez. Öneri, varsayım ve doğrulanmış gözlem raporda ayrı gösterilir.

## Güvenlik sınırları

Kullanıcı hedefi HTTP(S) olmalı, URL kimlik bilgisi içermemeli ve yalnızca global IP'lere çözülmelidir. Kullanıcı taraması private/loopback/link-local IP'leri reddeder. Loopback sadece sabit kontrollü demo akışıyla açılır. Browser route original origin dışı ana sayfa gezinmesini, GET/HEAD dışı HTTP metodlarını ve güvensiz alt kaynakları engeller. Service worker kapalı, WebSocket kapalıdır. Oturum açma, satın alma, veri gönderme, hesap oluşturma/silme ve benzeri durum değişiklikleri yapılmaz.

Resmî Playwright Python imajı değerlendirildi. Uygulama Python 3.12 slim, Playwright `1.64.1` ve ona eşleşen Chromium shell tarayıcısını Docker build içinde kullanır. Container root olmayan kullanıcıyla çalışır; Compose read-only root filesystem, capability drop, `no-new-privileges`, CPU/RAM/PID sınırları, tmpfs ve healthcheck uygular. Port host'ta localhost'a bağlanır. Bu sınırlar yetkili hedef kullanımı ve ağ politikası gereksinimini ortadan kaldırmaz.

## Kalıcılık ve test

`app_data` named volume'u `/data` altına SQLite, JSON rapor, dönen uygulama logu ve ekran görüntülerini yazar. `.env` image içine kopyalanmaz; OpenAI API anahtarı yalnızca container runtime environment'ında bulunur.

Proje ve tarayıcı testleri Docker içinden çalıştırılır:

```powershell
docker compose exec app python -m pytest -q
docker compose exec -e RUN_COMPOSE_E2E=1 app python -m pytest -q tests/test_compose_e2e.py
```

E2E suite kontrollü yerel demo ile e-ticaret etkileşimlerini sınar ve ayrıca 202 challenge, anlamlı içerikli 202, kanıtsız 202 ve redirect zinciri fixture'larını kullanır. Gerçek üretim sitesi bu fixture testlerinin parçası değildir.
