# SiteScope — AI destekli web keşif ve test otomasyonu

**Dil:** [English](README.md) | Türkçe

SiteScope, izinli hedeflerin görünür sayfalarını Docker içindeki Playwright Chromium ile keşfeder; DOM ve erişilebilirlik ağacını birlikte inceleyerek sayfa haritası, modül envanteri ve kanıta bağlı test senaryoları üretir. Sonuçlar dashboard ve HTML/JSON/CSV raporlarında sunulur.

## Başlatma

Docker Desktop'ı Linux container ve WSL 2 backend ile çalıştırın. Windows'ta NVIDIA GPU geçişi WSL 2 backend gerektirir; güncel NVIDIA WSL sürücüsü ve WSL kernel'i kullanılmalıdır ([Docker GPU yönergesi](https://docs.docker.com/desktop/features/gpu)). Proje klasöründe:

```powershell
docker compose up --build -d
```

Dashboard: <http://localhost:8001> · Kontrollü demo: <http://localhost:8001/demo>

`docker compose ps` çıktısında `healthy` durumunu kontrol edin. Windows `start.bat` dosyası aynı Compose komutunu çalıştırır. Uygulama, bağımlılıkları imaj içinde tutar; host Python, Anaconda veya `.venv` kullanmaz.

Varsayılan başlatma yalnızca uygulamayı açar; Ollama isteğe bağlıdır. Yerel AI kullanmak için:

```powershell
docker compose --profile local-ai up --build -d
docker compose --profile local-ai ps
docker compose --profile local-ai logs -f ollama
```

`local-ai` profili ilk etkinleştirildiğinde Ollama imajı ve varsayılan `qwen3:1.7b` modeli indirilir. Model dosyaları `ollama_models` named volume'unda kalır. `qwen3:4b` denemek için `.env` içinde `OLLAMA_MODEL=qwen3:4b` ayarlayıp profili başlatın; ikinci bir model otomatik indirilmez. Ollama API'si yalnızca Compose iç ağına bağlıdır; host portu yayınlanmaz ve `OLLAMA_NO_CLOUD=1` bulut özelliklerini kapatır. İmaj etiketi Ollama `0.40.21` olarak sabitlenmiştir.

Dashboard'daki analiz modu seçicisinden **Kural tabanlı**, **Yerel AI · Ollama** veya anahtar yapılandırılmışsa **Bulut AI · OpenAI** seçilebilir. Local AI çağrısı testler tamamlandıktan sonra çalışır; deterministik test durumlarını değiştiremez. İlk ölçüm 2048 tokenla yapıldı; şemalı yanıt bu pencereyi aştığı için context 4096 tokene çıkarıldı. Aynı anda tek model ve tek üretim isteği çalışır. Thinking kapalıdır, sayfaların HTML'i gönderilmez; en fazla dört sayfanın başlık/rol/kontrol özeti ve gözlem kimlikleri gönderilir. `keep_alive=0` her istek sonunda modeli bellekten çıkarır. Model yanıtı Pydantic şemasından ve gerçek gözlem kimliklerinden geçmezse öneri reddedilir ve kural bulguları kullanılır.

Kaydedilmiş beş-site taramasını yeniden kullanarak önce tek gerçek model çağrısını çalıştırın. Örnek raporu geçerli değilse kapsamlı deney başlamaz:

```powershell
docker compose --profile local-ai exec app python -m experiments.compare_modes --sample
docker compose --profile local-ai exec app python -m experiments.compare_modes --all
docker compose cp app:/data/reports/local-ai-comparison-20261210 ./reports/
```

Bu deney yeni sayfa isteği yapmaz. Bağımsız referans etiketleri önceki `site-comparison-final-20261210` raporundan alınır. Negatif etiket kapsamı tam olmadığı için Precision/Recall/F1 bilerek hesaplanamaz olarak raporlanır. HTML, JSON ve CSV karşılaştırma çıktıları Docker içindeki `/data/reports` dizinine yazılır.

2026-12-10 ölçümünde beş kayıtlı site ve 81 sayfa kullanıldı. `qwen3:4b` tek örnekte 90 saniyelik sınırı aştı ve doğrulanabilir yanıt vermedi; `qwen3:1.7b` beş çağrının tamamında geçerli çıktı üretti. Bu nedenle varsayılan 1.7B olarak seçildi. Kural ve AI analizlerinin her biri bağımsız etiketlerle eşleşen 8 modül buldu ve 1 etiketli modülü kaçırdı. Başarılı 1.7B yanıtları ortalama 15,6 saniye sürdü; model VRAM'i 1,71 GB, Ollama RAM'i 1,09 GB, tepe GPU kullanımı %93 ve 4 CPU sınırına göre tepe CPU kullanımı %57 oldu. 4B için doğruluk ve tepe RAM/VRAM karşılaştırması tamamlanmış ölçüm olmadığından raporlanmadı. Beş AI yanıtının tamamı JSON/Pydantic doğrulamasından geçti. Etiket kapsamı tam negatif küme içermediği için genel Precision/Recall/F1 hesaplanamaz. Bulgular ve bağımsız öneri denetimi [nihai doğrulama raporundadır](documentation/final-validation.md).

## Kontrollü demo ve doğrulama

Dashboard'daki **Demo analizini çalıştır** eylemi paketle gelen yerel katalogda arama, kategori filtresi, sıralama, dinamik sonuç, modal ve form doğrulamasını sınar. Bilinçli erişilebilir ad kusuru FAIL ve ekran görüntüsü üretir; eski locator örneği self-healing kaydını gösterir. Dış siteye veya Amazon'a istek göndermez.

Testleri Docker içinden çalıştırın:

```powershell
docker compose exec app python -m pytest -q
docker compose exec -e RUN_COMPOSE_E2E=1 app python -m pytest -q tests/test_compose_e2e.py
```

Ollama isteğe bağlıdır; profil kapalıyken yerel AI seçimi güvenli biçimde kural analizine döner.

İlk komut birim ve sözleşme testlerini çalıştırır; Compose E2E testi ortam değişkeni yoksa atlanır. İkinci komut çalışan container'a bağlanır, kontrollü demo taramasını tamamlar, dışa aktarımları ve ekran görüntüsünü kontrol eder, ayrıca 202 durum kodlu doğrulama, sağlıklı içerik, boş içerik ve yönlendirme fixture'larını tarayıcıda sınar.

## Sayfa doğrulama

`POST /api/scans` yanıtındaki HTTP 202 yalnızca tarama işinin kuyruğa alındığını belirtir; hedef sayfanın başarısı değildir. Sayfa denetimi HTTP koduna ek olarak son URL ve yönlendirmeleri, başlığı, görünür metni, yapısal işaretleri, DOM öğelerini ve güvenlik göstergelerini değerlendirir.

| Durum | Kullanım |
| --- | --- |
| `ready` | Anlamlı başlık, görünür içerik ve sayfa yapısı doğrulandı. |
| `blocked` | CAPTCHA, erişim engeli, ara doğrulama veya güvenlik sınırı tespit edildi; etkileşim durduruldu. |
| `site_error` | Hedef HTTP/ağ hatası verdi veya gözlenen sayfa kusuru testi başarısız kıldı. |
| `insufficient_evidence` | Sayfanın gerçek hedef içeriği doğrulanamadı; PASS üretilmez. |

Bu araç erişim kontrollerini aşmaya çalışmaz. Form göndermez, oturum açmaz, satın alma veya başka uzaktaki durum değişikliğini tetiklemez. Sadece yetkili olduğunuz hedeflerde, düşük istek sıklığıyla kullanın.

## Keşif ve dinamik testler

DOM snapshot'ları erişilebilirlik ağacındaki roller ve adlarla birleştirilir. Arama, kategori, filtre, sıralama, tekrarlanan liste/kartlar, ürün detayına benzeyen sayfalar ve gezinme kontrolleri genel sinyallerle bulunur. Sistem haritası sayfa, modül, öğe ve ilişkileri gösterir. Doğrudan gözlenenler `observed`, sinyallerden çıkarılanlar `inferred` olarak ve kanıt/güven bilgisiyle ayrılır.

Testler keşfedilen modüllere göre oluşturulur. Rapor her test için üretim nedenini ve dayandığı keşif kanıtını; ayrıca çalıştırılan, engellenen, atlanan ve test üretilemeyen modülleri gösterir. Arama/filtre/sıralama gibi kontrollerin görünürlüğü doğrulanabilir; doğru iş sonucu için kabul ölçütü verilmediyse davranış testi `BLOCKED` kalır. Hata kök nedenleri site, otomasyon, locator, erişim engeli ve yetersiz kanıt olarak ayrılır.

## Yapay zekâ modları

Kural tabanlı keşif her zaman kullanılabilir ve API anahtarı gerektirmez. Dashboard üç modu sunar: kural tabanlı, Docker içindeki yerel Ollama ve isteğe bağlı OpenAI Responses API. Local AI erişilemiyorsa, model henüz inmemişse, kaynak hatası veya geçersiz JSON oluşursa rapor kural tabanlı biçimde tamamlanır.

Yerel ve bulut LLM'ler yalnızca uygulamanın verdiği gözlem kimliklerini kaynak gösteren ek yorum/öneri üretebilir. Sayfa içeriği güvenilmeyen veridir; prompt injection talimatları izlenmez. Model terminal komutu veya tarayıcı kontrolü alamaz. Çıktı JSON Schema ve Pydantic ile doğrulanır. LLM modül envanterini, test senaryosu yürütmesini, beklenen iş kurallarını, deterministik test durumlarını veya kök neden etiketlerini değiştiremez. Bulut modu seçilirse kısa görünür sayfa özetleri OpenAI API'ye gönderilir; `OPENAI_API_KEY` imaja eklenmez. Ollama servisinde uzak çıkarım ve web araması `OLLAMA_NO_CLOUD=1` ile kapalıdır.

Varsayılan yerel model `qwen3:1.7b` (yaklaşık 1.4 GB); `qwen3:4b` (yaklaşık 2.5 GB) `.env` ile ayrıca seçilebilir. İki model kartı da Apache-2.0 lisansını belirtir ([Qwen3-4B](https://huggingface.co/Qwen/Qwen3-4B), [Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B); Ollama boyutları için [Qwen3 model etiketleri](https://ollama.com/library/qwen3/tags)). `keep_alive=0` model belleğini her çağrıdan sonra boşaltır; test sonrası `/api/ps` boştu. Ollama durdurulduğunda GPU belleğinin toplam kullanımı 252 MiB kaldı; WDDM altında `nvidia-smi` Brave süreçlerini gösterdi, süreç başına VRAM miktarını göstermedi.

`.env.example` dosyasını `.env` olarak kopyalayıp anahtarı girin. Anahtarı paylaşmayın veya kaynak koda yazmayın.

## Kalıcı veriler ve raporlar

Compose `app_data` adlı Docker volume'u `/data` altına bağlar. SQLite geçmişi, JSON raporları, dönen loglar ve ekran görüntüleri container yeniden oluşturulsa da kalır. `ollama_models` yalnız model dosyalarını saklar; `ollama_telemetry` son CPU/RAM/GPU ölçümünü paylaşır. Dashboard HTML, JSON ve CSV indirmeyi destekler. Normal kapatma için `docker compose down` kullanın; volume'ları ayrıca silmek kalıcı veriyi/modeli kaldırır.

Ollama imajı ve model volume'unu kaldırmak için `ops/remove-local-ai.ps1` PowerShell betiğini proje kökünden çalıştırın. Betik yalnızca bu projenin Ollama container'ını, `ollama_models` volume'unu ve başka container kullanmıyorsa Ollama imajını hedefler; devam etmeden önce `REMOVE LOCAL AI` yazmanızı ister. Uygulama verisi, raporlar, telemetri ve diğer Docker projeleri korunur.

## Mimari ve sınırlar

Uygulama FastAPI, SQLite, Playwright Python `1.64.1` ve onunla eşleşen Chromium shell tarayıcısını Docker imajında çalıştırır. Container non-root kullanıcı, salt okunur root filesystem, sınırlı Linux yetkileri, kaynak limitleri, healthcheck ve localhost'a bağlı port kullanır. Resmî Playwright imajı değerlendirilmiştir; uygulama Chromium'a özel ve daha küçük bir imajı tercih eder. Ayrıntılar [sistem mimarisi](documentation/architecture.md) ve [English README](README_EN.md) içindedir.

```powershell
docker compose ps
docker compose logs -f app
docker compose down
```
