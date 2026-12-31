# Multi Git Repo Downloader

Tarayıcı yer imlerinizden GitHub repo linklerini otomatik keşfedip toplu olarak klonlayan Python aracı.

## Özellikler

- **Çoklu tarayıcı desteği:** Chrome, Chrome Beta, Chrome Canary, Chromium, Brave, Edge (macOS, Windows, Linux)
- **Profil seçimi:** Birden fazla tarayıcı profili arasından seçim yapma
- **Akıllı keşif:**
    - Doğrudan repo linkleri (`github.com/owner/repo`)
    - Organizasyon sayfaları (`github.com/orgs/<org>/repositories`)
    - Organizasyon ana sayfaları (`github.com/<org>`) → API ile doğrulama
- **Etkileşimli seçim:** İndirilecek repoları numara veya aralık ile seçme
- **Çakışma koruması:** Mevcut repo atlanır, aynı isimdeki diğer klasörler korunur
- **Raporlama:** CSV formatında indirme raporu (`~/Downloads/git-repos/download-report-*.csv`)
- **Shallow clone:** `--depth 1` ile hızlı indirme

## Gereksinimler

- Python 3.8+
- `git` (PATH içinde)
- İsteğe bağlı: `GITHUB_TOKEN` ortam değişkeni (GitHub API rate limit sınırını artırmak ve yetkili private repository bilgilerini listelemek için)

## Kurulum

```
# Dosyayı indirin
git clone <this-repo>
cd multi-git-repo-download

# Çalıştırılabilir yapın (opsiyonel)
chmod +x multi-repo-downloader.py

# Doğrudan çalıştırın
python3 multi-repo-downloader.py
```

## Kullanım

```
python3 multi-repo-downloader.py
```

Program şu adımları izler:

1. **Tarayıcı profillerini tarar** – Desteklenen tarayıcılardaki `Bookmarks` ve `AccountBookmarks` dosyalarını bulur.
2. **Profil seçimi** – Birden fazla profil varsa kullanıcıdan seçim ister.
3. **Yer imlerini okur** – Tüm URL'leri çıkarır ve GitHub bağlantılarını filtreler.
4. **Repo keşfi:**
    - Doğrudan repo bağlantılarını ekler.
    - Organizasyon bağlantılarını tespit eder.
    - GitHub API üzerinden organizasyonun erişilebilir repolarını listeler.
5. **Repo listesi gösterir** – Numaralı liste ile seçim yapmanızı sağlar.
6. **İndirme öncesi rapor** – Yeni, mevcut ve çakışan klasörlerin özetini gösterir.
7. **Onay sonrası indirir** – Seçilen repoları `~/Downloads/git-repos/` altına klonlar.
8. **Tekrar seçim** – Başka repo indirmek isterseniz seçim ekranına döner.

## Çıktı Yapısı

```
~/Downloads/git-repos/
├── owner1/
│   └── repo1/
├── owner2/
│   └── repo2/
└── download-report-20261231-120000.csv
```

CSV raporu:

```
Repository,Status
owner/repo1,BAŞARILI
owner/repo2,MEVCUT
owner/repo3,BAŞARISIZ
```

## Ortam Değişkenleri

| Değişken | Açıklama |
| --- | --- |
| `GITHUB_TOKEN` | GitHub Personal Access Token. API rate limit sınırını artırır ve gerekli izinlere sahipse private repository bilgilerine erişim sağlar. |


## Desteklenen URL Formatları

| Format | Açıklama |
| --- | --- |
| `https://github.com/owner/repo` | Doğrudan repo |
| `https://github.com/owner/repo.git` | `.git` uzantılı repo |
| `https://github.com/orgs/<org>/repositories` | Organizasyon repo listesi |
| `https://github.com/<org>` | Organizasyon ana sayfası (API ile doğrulanır) |

Şu yollar hariç tutulur:

`features`, `topics`, `collections`, `settings`, `marketplace`, `login`, `signup`, `sponsors`, `explore`, `notifications`, `new`, `orgs`, `organizations`, `apps`, `about`, `site`, `security`, `enterprise`, `pricing`

## Sürüm Geçmişi

- **v0.1 – Mevcut sürüm**
    - Çoklu profil desteği ve seçim menüsü
    - `AccountBookmarks` desteği (Chrome Sync)

## Lisans

MIT License
