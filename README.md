# Meshtyic · Forma 3D Studio

Yerel 3D üretim arayüzü. Tek görsel Hunyuan3D 2.0’a, ek profil veya arka görünüm Hunyuan3D-2mv’ye gider. Karakter paftası içe aktarımı sohbetteki 1536 × 1024 pafta düzeni için hazırlanmıştır. Uygulama yalnızca geometri üretir ve GLB indirir.

## 2017 Intel Mac kurulumu

Python 3.11 ve Git gerekir. Hazırlanan paket macOS 12 veya üzerindeki Intel Python paketlerini hedefler. ZIP’i aç ve Terminal’de Forma3D klasöründe şu komutları çalıştır:

```bash
bash kur-mac.sh
```

Tarayıcıda http://127.0.0.1:3000 adresini aç. İlk kullanım Hugging Face’ten ağırlık indirir. Hunyuan3D-2mv ağırlığı yaklaşık 4,9 GB. Ağırlık önbelleği, modeller ve bağımlılıklar için ek disk alanı gerekir. Bu Mac’te CPU üretiminin tamamlanması, RAM kullanımı ve süresi doğrulanmadı. Dengeli ayar 30 adım ve 192 geometri çözünürlüğü kullanır. Pafta yükle ile orijinal karakter görselini seçip üretimi başlat. Sonuçta toplam süre, model dosyalarını hazırlama süresi (ilk çalıştırmada indirme dahil) ve geometri süresi ayrı gösterilir.

## Metinden üretim

Aynı Mac’te AUTOMATIC1111 veya Forge’un Stable Diffusion API’si 127.0.0.1:7860 adresinde çalışıyorsa sunucuyu `python server.py --local-text` ile başlat. Bu modda uygulama önce yerel API’ye metni verip bir referans üretir, ardından Hunyuan3D 2.0 ile geometriyi çıkarır. Stable Diffusion kurulumu ve ağırlıkları pakete dahil değildir. 16 GB Mac’te iki yerel modelin bellek tüketimi ve süreleri doğrulanmadı.

## Arayüz önizlemesi

`python server.py --preview` model kurmadan tarayıcı arayüzünü ve örnek robotu gösterir. Bu modda üretim kapalıdır. Arayüz pakete derlenmiş olarak dahildir. Geliştirenler `npm ci` ve `npm run build` ile istemciyi yeniden derleyebilir.

Hunyuan3D ağırlıkları ayrı indirilir ve Tencent’in model deposundaki lisans koşullarına tabidir.

## Paftadan renklendirme

Kaydedilmiş model önizlemede açıldığında karakter paftasını yeniden yükle ve **Paftadan renklendir** düğmesine bas. Uygulama mevcut geometriyi ve referans görsellerini kullanarak CPU’da yüzey renkleri hesaplar ve yeni bir `karakter-renkli.glb` dosyasına kaydeder. GLB, köşe renkleri içerir. Referans açılarında görünmeyen yerler yakın yüzey renkleriyle doldurulur. Sonuç, görsellerle modelin silueti ne kadar uyuşuyorsa o kadar iyi hizalanır. İlk arka plan ayıklamasında küçük U²-Net modeli eksikse indirilir.

## Kaydedilmiş GLB ve yapay zekâ modeli seçimi

**Kayıtlı model** menüsünden bir model seç veya **GLB aç** ile Mac’teki dosyayı içe aktar. Yerel kütüphane `modeller` klasöründedir. Seçili modeli paftadan renklendirmek için yeniden geometri üretmek gerekmez.

**Yapay zekâ modeli** menüsü yeni üretimler için 2.0, 2mv, 2mv Turbo, 2mini ve 2mini Turbo seçeneklerini sunar. 2mv modelleri ön görünüme ek olarak en az bir açı ister. 2mini modelleri ön görünümü kullanır. Turbo seçenekleri beş denoising adımı kullanır. İlk kez seçilen varyantın ağırlıkları ayrı indirilir.

## 2mv Standart ve Turbo karşılaştırması

Kurulu Forma3D klasöründe aşağıdaki komutla karakter paftasını ver. Dosyanın ön, profil ve arka açılarının bulunduğu orijinal pafta düzeni kullanılmalıdır.

```bash
.venv/bin/python karsilastir.py "/paftanın/dosya/yolu.png"
```

Her iki varyant da aynı kırpılmış görselleri, tohum değerini ve geometri çözünürlüğünü kullanır. Dengeli ayarda Standart 30, Turbo 5 örnekleme adımı çalıştırır. Modeller belleğe sırayla yüklenir. Geometri süresi ağırlıkların indirilmesini ve modelin belleğe yüklenmesini dışarıda bırakır. Çıktı GLB’leri uygulamadaki **Kayıtlı model** listesinde karşılaştırma adlarıyla, zamanlama raporu ise `karsilastirmalar` klasöründe görünür.
