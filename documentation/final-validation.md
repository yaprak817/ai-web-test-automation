# Nihai doğrulama ve optimizasyon raporu

**Tarih:** 11 Aralık 2026
**Kapsam:** Var olan keşif verileri, Docker/Compose kurulumu, yerel AI ölçümleri, testler ve paylaşım öncesi statik güvenlik kontrolü. Yeni site taraması yapılmadı; dış sistemlerde değişiklik yapılmadı.

## AI önerilerinin bağımsız doğrulaması

Karşılaştırma raporundaki beş etiketsiz AI modül önerisi, 10 Aralık 2026 tarihli aynı taramaların saklanmış DOM ve erişilebilirlik gözlemleriyle tekrar incelendi. Toplam 5 site ve 81 sayfa kullanıldı. Modül varlığına dair kanıt, davranışın başarıyla çalıştığını veya iş kuralının doğrulandığını göstermez.

| Site ve öneri | Sonuç | Gözlem ve değerlendirme |
| --- | --- | --- |
| SauceDemo — `form` | **Doğru** | OBS-002 formu, OBS-003 Username alanını ve OBS-004 Login düğmesini gösteriyor. Form gönderilmedi; kimlik doğrulama davranışı denenmedi. |
| SauceDemo — `accessibility` | **Doğrulanamadı** | OBS-002 rol ve semantik düğümlerin bulunduğunu gösteriyor. Bu tek başına ayrı bir erişilebilirlik modülünü veya WCAG uygunluğunu doğrulamaz. |
| The Internet — `search` | **Yanlış sınıflandırma** | OBS-003/004, `#example-filter` alanını ve “Filter examples” adını gösteriyor. Bu örnek listesini filtreler; site araması olduğuna kanıt değil. Doğru genel sınıf `filter` olurdu. |
| DemoQA — `navigation` | **Doğru** | OBS-010 aynı origin içindeki ana sayfa → `/elements` gezinme bağlantısını gösteriyor. Daha ileri gezinme davranışları sınanmadı. |
| DemoQA — `search` | **Varlık doğru, atıf yetersiz** | Saklı `/books` ve `/webtables` gözlemlerinde `#searchBox` ve “Type to search” alanı var. AI'nin verdiği OBS-011 ise ana sayfadan `/forms` bağlantısını gösteriyor; bu arama iddiasını desteklemiyor. Kayıtlı gözlemden bağımsız doğrulanabilse de modelin kanıt atfı hatalı. |

Önerilerin **3'ü bağımsız gözlemle doğru**, **1'i yanlış**, **1'i mevcut kanıtla doğrulanamadı**. Yalnızca sonucu çözülebilen dört öneri için 3/4 = **%75 sınırlı doğrulanmış oran** hesaplanabilir; bu, bütün tahminler için Precision değildir. Beşinci öneride sınıflandırma doğru olsa da verilen kanıt kimliği iddiayı taşımıyor. Bu nedenle yalnızca gözlem kimliğinin varlığını doğrulamak, kanıtın iddiayı desteklediğini doğrulamıyor.

Etiketli karşılaştırmada kural sistemi ve AI, beklenen modül etiketlerinden **8'erini eşleştirdi** ve ikisi de aynı `authentication_entry` etiketini kaçırdı. Bu sınırlı pozitif etiket kümesinde her biri için 8/(8+1) = **%88,9 koşullu recall** bulunur; eksik ve çözümlenmemiş kapsam nedeniyle bu genel recall değildir. Tüm modül/site çiftleri için bağımsız negatif etiketler bulunmadığından genel Precision, Recall ve F1-score hesaplanamaz. Etiketsiz beş önerinin denetimi de yalnızca bu beş öneri için sınırlı bir denetimdir; genel bir model skoru olarak kullanılamaz.

AI'nin ölçülen net katkısı küçük kaldı: kuralların önermediği `form` bulgusu gözlemle doğrulandı ve yararlı ek bir yapısal bulgu sağladı. Ancak bu, beklenen `authentication_entry` etiketini yakalamadı; `accessibility` doğrulanmadı ve The Internet araması yanlış sınıflandırıldı. AI, tam etiket eşleşmesinde kural sistemini geçmedi. Aynı veri üzerinde kural tabanlı sonuçlar temel referans olmaya devam etmeli; AI önerileri bağımsız doğrulanmadan doğrulanmış modül gibi sunulmamalı.

## Model karşılaştırması ve varsayılan

| Model | Gözlenen sonuç | Kaynak ve kalite sınırı |
| --- | --- | --- |
| `qwen3:1.7b` | 5 kayıtlı site isteğinin 5'inde şema/Pydantic doğrulamasından geçen yanıt. Ortalama süre **15.591 ms**; ortalama 1.632 prompt ve 1.059 tamamlanma tokenı. | Tepe model VRAM'i **1,71 GB**, Ollama RAM'i **1,09 GB**, GPU kullanımı **%93**, 4 CPU sınırına göre tepe CPU **%57**. |
| `qwen3:4b` | Tek örnek, 90 saniyelik istek zaman aşımına uğradı; geçerli yanıt elde edilmedi. | Bu örnekten doğruluk, ortalama süre veya tepe RAM/VRAM karşılaştırması çıkarılamaz. Model dosyası disk ölçümünde mevcut olsa da başarılı bir çıkarım ölçümü değildir. |

Varsayılan `qwen3:1.7b` olarak ayarlandı: gözlenen beş istekte yanıt verdi ve yaklaşık 1,4 GB model alanı kullandı; `qwen3:4b` yaklaşık 2,5 GB olmasına rağmen tek denemede zaman aşımına uğradı. Bu, 1.7B'nin genel olarak daha doğru olduğunu kanıtlamaz; 4B için karşılaştırılabilir başarılı örnek yoktur. Deney uzatılmadı ve yeni model indirilmedi. Ollama aynı anda en fazla bir modeli yükleyecek şekilde ayarlandı; `keep_alive=0` her istekten sonra modeli boşaltır. `/api/ps` isteklerden sonra boş doğrulandı.

Ollama artık isteğe bağlı `local-ai` Compose profilindedir; normal `docker compose up` yalnızca uygulamayı başlatır. Profil kapalıyken uygulama kural tabanlı moda döner. Fallback model varsayılan olarak boş, Ollama entrypoint'i yalnızca seçili ana modeli indiriyor; ikinci model otomatik çekilmiyor. Yerel API Compose iç ağı dışına yayınlanmıyor ve `OLLAMA_NO_CLOUD=1` olarak kalıyor.

Ollama durdurulduktan sonraki son `nvidia-smi` ölçümü **126 MiB toplam GPU belleği, %0 kullanım** gösterdi. Ollama container'ı durmuştu ve süreç listesinde Ollama adına rastlanmadı; bazı PID ayrıntıları Windows izinleri nedeniyle görünmedi. Windows/WDDM süreç başına bellek atfını sınırladığı için kalan 126 MiB'nin kaynağı kesin belirlenemiyor; GPU toplam kullanımının sıfırlandığı iddia edilmiyor.

## Docker disk kullanımı

| Kaynak | Ölçülen kullanım |
| --- | ---: |
| `web-discovery:local` uygulama imajı | 390.269.884 bayt (yaklaşık 390 MB) |
| `ollama/ollama:0.40.21` imajı | 3.473.186.827 bayt (yaklaşık 3,47 GB) |
| `web-discovery_ollama_models` volume'u | 3,6 GB; içinde iki model bildirimi (`1.7b`, `4b`) |
| `web-discovery_app_data` volume'u | 26 MB; uygulamanın `/data` alanı |
| `web-discovery_ollama_telemetry` volume'u | 8 KB |

Docker Engine toplamındaki diğer imaj ve volume'lar başka kaynakları/projeleri de içerdiğinden bu çalışma onları değiştirmedi. Genel `prune`, volume silme veya başka projeleri etkileyen temizleme komutu çalıştırılmadı.

`ops/remove-local-ai.ps1` yalnızca bu çalışma alanının Compose etiketleriyle eşleşen Ollama container'ını, doğrulanmış `ollama_models` volume'unu ve başka container kullanmıyorsa sabitlenmiş Ollama imajını hedefler. Silmeden önce tam olarak `REMOVE LOCAL AI` yazılı onay ister. Çalışma dizini, Compose dosyası, container mount'u ve volume etiketleri eşleşmezse durur; volume veya imaj başka bir container tarafından kullanılıyorsa onu korur. Uygulama container'ı, `app_data`/SQLite, raporlar, ekran görüntüleri, telemetri ve diğer servisler hedef değildir. Betik yalnızca PowerShell parser'ı ile sözdizimi açısından doğrulandı; silme yapması için **çalıştırılmadı**.

## Güvenlik ve proje tutarlılığı

- URL doğrulama HTTP(S) dışı şemaları, URL kimlik bilgilerini ve özel/loopback/link-local/rezerve IP hedeflerini reddediyor. Tarayıcı yönlendirmesinde aynı origin korunuyor; GET/HEAD dışındaki yöntemler ve WebSocket engelleniyor. Form gönderimi veya oturum açma otomasyonu yok.
- Sayfa metni güvenilmeyen girdi kabul ediliyor. AI'ye yalnızca sınırlı özet ve gözlem kimlikleri gidiyor; model tarayıcı veya komut çalıştırmıyor. Çıktı şema ve Pydantic doğrulamasından geçiyor; arayüz AI önerisini doğrulanmamış olarak işaretliyor.
- Uygulama container'ı non-root, salt okunur kök dosya sistemi, düşürülmüş yetenekler ve `no-new-privileges` ile çalışıyor. Kalıcı uygulama verisi `/data` volume'unda. Ollama host portu yayınlamıyor.
- `requirements.txt` bağımlılıkları sabit sürümlü; Playwright Python `1.64.1`. Dockerfile Python 3.12 taban imajını digest ile sabitliyor ve aynı Playwright sürümünün headless Chromium shell'ini kuruyor. E2E testi bu container içindeki tarayıcıyı başarıyla açtı.
- Secret taraması bilinen API anahtarı/özel anahtar kalıplarında gerçek kimlik bilgisi bulmadı; tek eşleşme `tests/test_ai_analyzer.py` içindeki sahte `test-key`. `.env` yok, `.env.example` içindeki `OPENAI_API_KEY` boş. `.git` dizini başlangıçta mevcut değildi ve GitHub'a henüz yükleme yapılmadı. Ham raporlar, çalışma verisi, yerel ekran görüntüleri ve model dosyaları `.gitignore`/`.dockerignore` dışında tutuluyor; yalnızca dokümantasyon için seçilen yeni ekran görüntüleri yayımlanacak.
- Bulut AI varsayılan model kimliği `gpt-6.2-astra`, resmi API model kataloğundaki model kimliğiyle eşleşiyor ([resmi model sayfası](https://developers.openai.com/api/docs/models/gpt-6.2-astra)). Bu kontrol yerel bir API isteği veya anahtar doğrulaması değildir.
- Lisans incelemesinde doğrudan bağımlılıklar MIT, BSD-3-Clause ve Apache-2.0 lisansları altında. Docker runtime metadata'sında 30 Python dağıtımının tamamında lisans bilgisi bulundu; geçişli `certifi==2026.11.20` MPL-2.0 bildirimi taşıyor. MIT seçimi proje kaynaklarına uygulanıyor, bu bağımlılığı yeniden lisanslamıyor; bildirim ve kapsam notu [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) içinde.

Bu statik güvenlik incelemesi bir penetrasyon testi değildir. Kayıtlı gözlemlerden yalnızca güvenli, salt-okunur keşif kapsamı doğrulandı; bilinmeyen iş kuralları ve gönderim gerektiren davranışlar test edilmedi.

## Son test sonuçları

Testler uygulama Docker container'ında çalıştırıldı; host Python/Anaconda ortamı kullanılmadı.

| Komut / koşu | Sonuç |
| --- | --- |
| Güncel `.dockerignore` ile `docker compose up --build --detach --wait app` | Başarılı; 52 KB build context, app `healthy`. Rapor, veri ve ekran görüntüsü klasörleri build context'e girmedi. |
| `docker compose exec -T app python -m pytest -q` | **36 passed, 1 skipped** (2,12 sn); opt-in Compose E2E ayrı koşuda çalıştırıldı. |
| `docker compose exec -T -e RUN_COMPOSE_E2E=1 app python -m pytest -q tests/test_compose_e2e.py` | **1 passed** (43,66 sn); kontrollü demo ve yerel HTTP 202/redirect fixture'larıyla, Ollama kapalıyken. |
| Önceki Ollama açık model smoke/E2E koşusu | **1 passed** (29,58 sn); önceki doğrulama kaydıdır, bu çalışmada modeli yeniden başlatmadım veya indirmedim. |
| Cleanup PowerShell script parser kontrolü | Sözdizimi hatası yok; betik çalıştırılmadı. |

Son durumda uygulama `healthy`, Ollama durmuş; `/api/capabilities` kural modunun kullanılabildiğini, Ollama'nın `unavailable` olduğunu ve eski telemetri göstermediğini doğruladı. README/Compose varsayılan servis davranışı ve Docker ayarları birbiriyle uyumlu. E2E koşusu `/data` içindeki geçmişe kontrollü demo kayıtları ekledi; mevcut kayıtlar veya volume'lar silinmedi.
