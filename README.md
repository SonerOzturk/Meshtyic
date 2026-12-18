# Meshtyic · Forma 3D Studio

Yerel 3D üretim arayüzü. Tek görsel Hunyuan3D 2.0’a, ek profil veya arka görünüm Hunyuan3D-2mv’ye gider. Karakter paftası içe aktarımı sohbetteki 1536 × 1024 pafta düzeni için hazırlanmıştır. Uygulama yalnızca geometri üretir ve GLB indirir.

## Çift tıklamayla aç

İşletim sistemine uygun ZIP’i indir ve yazılabilir bir klasöre çıkar. [macOS paketi](https://github.com/SonerOzturk/Meshtyic/raw/main/downloads/Meshtyic-macOS.zip) · [Windows x64 paketi](https://github.com/SonerOzturk/Meshtyic/raw/main/downloads/Meshtyic-Windows-x64.zip)

- macOS (Intel ve Apple Silicon, macOS 12+): **Meshtyic.app** dosyasına Finder’da çift tıkla. İstersen Uygulamalar klasörüne taşı.
- Windows 10/11 x64: **Meshtyic.cmd** dosyasına çift tıkla.

Başlatıcı ilk açılışta Python 3.11’i, bağımlılıkları ve motor kaynaklarını hazırlar. macOS arayüzü Meshtyic.app penceresinde, Windows arayüzü varsayılan tarayıcıda açılır. İlk kurulum ve ağırlık indirmeleri internet gerektirir. Mac uygulama verileri `~/Library/Application Support/Meshtyic` altında saklanır. macOS güvenlik onayı isterse **Sistem Ayarları → Gizlilik ve Güvenlik** bölümündeki açma seçeneğini kullan.

**Yapay zekâ modeli** listesinden seçip **3D modelini indir** düğmesine bas. TripoSR tek görselden renkli GLB üretir ve yaklaşık 1,7 GB ağırlık kullanır. 2mv ve 2mv Turbo ön ve ek açıları kullanır. Ağırlıklar yerel Hugging Face önbelleğinde tutulur.

İlerleme kartı, macOS’te Meshtyic.app penceresinde geçen süreyi gösterir. Hunyuan3D geometri ve Stable Diffusion görsel adımlarında tamamlanan adım, yüzde ve o aşamanın tahmini kalan süresi görünür. İndirme, belleğe yükleme ve yüzey çıkarma sırasında çubuk süre tahmini oluşana kadar belirsiz ilerlemeyi gösterir.

## 2017 Intel Mac kurulumu

Python 3.11 ve Git gerekir. Hazırlanan paket macOS 12 veya üzerindeki Intel Python paketlerini hedefler. ZIP’i aç ve Terminal’de Forma3D klasöründe şu komutları çalıştır:

```bash
bash kur-mac.sh
```

Tarayıcıda http://127.0.0.1:3000 adresini aç. İlk kullanım Hugging Face’ten ağırlık indirir. Hunyuan3D-2mv ağırlığı yaklaşık 4,9 GB. Ağırlık önbelleği, modeller ve bağımlılıklar için ek disk alanı gerekir. Bu Mac’te CPU üretiminin tamamlanması, RAM kullanımı ve süresi doğrulanmadı. Dengeli ayar 30 adım ve 192 geometri çözünürlüğü kullanır. Pafta yükle ile orijinal karakter görselini seçip üretimi başlat. Sonuçta toplam süre, model dosyalarını hazırlama süresi (ilk çalıştırmada indirme dahil) ve geometri süresi ayrı gösterilir.

## Metinden 3D üretim

**Metin** sekmesinde bir karakter veya oyuncak tarifi yaz. **Metin modelini indir** ile yerel Stable Diffusion 1.5 ağırlıklarını, **3D modelini indir** ile TripoSR veya tek görselli bir Hunyuan modelini hazırla. Sonra **3D model üret** düğmesine bas. Uygulama referans görseli ve 3D geometriyi bilgisayarda üretir. Referans görseli GLB’nin yanına `reference.png` olarak kaydedilir. CPU süresi bilgisayara ve seçilen modele bağlıdır.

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

Eski TripoSR modelleri önizlemede yatay görünürse **TripoSR’ı dikleştir** ile yeni bir `karakter-dik.glb` oluşturabilirsin. Yeni TripoSR çıktıları dik yönde ve yüzey normalleriyle kaydedilir.

## Tek görselden otomatik pafta

**Görsel** sekmesinde tek bir ön görünüm yükle ve model listesinden **Otomatik pafta → 2mv Turbo** seç. Ön görünüm yüklediğin fotoğraftan, profil ve arka görünümler Wonder3D’den gelir. Ardından Meshtyic bu üç görseli Hunyuan3D-2mv Turbo’ya verir. Üretim yerel CPU’da çalışır. İlk kullanımda yaklaşık 2,6 GB Wonder3D ağırlığı gerekir. 2mv Turbo daha önce kurulmadıysa kendi ağırlıkları da indirilir.

Pafta aşaması Taslak, Dengeli ve Detaylı ayarlarında sırasıyla 6, 12 ve 20 adım kullanır. Grafik arayüzü üretimin adımlarını ve süreyi gösterir. Sonuç ekranında kullanılan üç görünümü inceleyip paftayı PNG olarak indirebilirsin. Tek fotoğrafta görünmeyen yüzeyler model tarafından tahmin edilir.

## Süre ve model yönetimi

İlerleme kartı, tamamlanan ilk adımdan sonra o aşamanın kalan süresini tahmin eder. Adım sayısı olmayan üretim aşamalarında aynı model ve ayarla daha önce tamamlanan işlerin süreleri kullanılır. İndirme gibi süresi henüz ölçülemeyen aşamalarda geçen süre gösterilir.

**Kayıtlı model** listesinden seçilen 3D çıktı, önizlemedeki **Modeli sil** düğmesiyle onay alınarak kaldırılır. **Metin** sekmesindeki **Metinden görsel modeli** listesinden Stable Diffusion 1.5 veya DreamShaper 8 seçilebilir. Panel indirme durumunu ve Hugging Face önbellek konumunu gösterir. Seçili metin modeli **Modeli indir** ile eklenir ve **Ağırlıkları sil** ile önbellekten kaldırılır.

### Yerel Safetensors ve bağımsız imaj üretimi

**Metin → Safetensors modeli seç** ile CyberRealistic gibi bir SD 1.5 tam checkpoint dosyasını ekleyebilirsin. Dosya seçicisi macOS uygulamasındadır. Tarayıcıda dosyanın mutlak yolunu **Safetensors dosya yolu ekle** bölümüne yaz. Kayıt dosyanın konumunu saklar. **Listeden kaldır** seçeneği bu kaydı kaldırır.

**İmaj üret** seçili modelle yalnızca PNG oluşturur. Genişlik ve yükseklik 256–768 piksel arasında 64’ün katı, adım sayısı 1–50 arasında seçilebilir. Rehberlik ve tohum da ayarlanabilir. Aynı ayarlar **3D model üret** ile oluşturulan referans görseli için kullanılır. SD 1.5 tam checkpoint uyumluluğu dosya kaydedilmeden kontrol edilir.
