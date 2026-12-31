import os
import re
import csv
import json
import shutil
import subprocess
import urllib.request
import urllib.error
import sys
import platform
import base64

from pathlib import Path
from urllib.parse import urlparse, unquote
from datetime import datetime

VERSION = "4.1"

DEST = Path.home() / "Downloads" / "git-repos"

# OS-agnostic Chrome/Chromium profile root paths
def get_browser_roots():
    """Return a list of browser profile root directories for the current OS."""
    system = platform.system().lower()
    home = Path.home()
    roots = []

    if system == "darwin":  # macOS
        roots = [
            home / "Library/Application Support/Google/Chrome",
            home / "Library/Application Support/Google/Chrome Beta",
            home / "Library/Application Support/Google/Chrome Canary",
            home / "Library/Application Support/Chromium",
            home / "Library/Application Support/BraveSoftware/Brave-Browser",
            home / "Library/Application Support/Microsoft Edge",
        ]
    elif system == "windows":
        local_appdata = Path(os.environ.get("LOCALAPPDATA", ""))
        if local_appdata:
            roots = [
                local_appdata / "Google/Chrome/User Data",
                local_appdata / "Google/Chrome Beta/User Data",
                local_appdata / "Google/Chrome Canary/User Data",
                local_appdata / "Chromium/User Data",
                local_appdata / "BraveSoftware/Brave-Browser/User Data",
                local_appdata / "Microsoft/Edge/User Data",
            ]
    elif system == "linux":
        roots = [
            home / ".config/google-chrome",
            home / ".config/google-chrome-beta",
            home / ".config/google-chrome-canary",
            home / ".config/chromium",
            home / ".config/BraveSoftware/Brave-Browser",
            home / ".config/microsoft-edge",
        ]
        # Also check flatpak locations
        flatpak_base = home / ".var/app"
        if flatpak_base.exists():
            for app in flatpak_base.iterdir():
                if app.is_dir():
                    config = app / "config"
                    for browser in ["google-chrome", "google-chrome-beta", "chromium", "BraveSoftware/Brave-Browser", "com.microsoft.Edge"]:
                        path = config / browser
                        if path.exists():
                            roots.append(path)

    return [r for r in roots if r.exists()]

BROWSER_ROOTS = get_browser_roots()

EXCLUDED = {
    "features", "topics", "collections", "settings",
    "marketplace", "login", "signup", "sponsors",
    "explore", "notifications", "new", "orgs",
    "organizations", "apps", "about", "site",
    "security", "enterprise", "pricing"
}

GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

def is_valid_github_owner(owner):
    return bool(owner and GITHUB_OWNER_RE.fullmatch(owner))

def is_valid_github_repo(repo):
    return bool(
        repo
        and repo not in (".", "..")
        and GITHUB_REPO_RE.fullmatch(repo)
        and len(repo) <= 100
    )

def is_safe_destination(target):
    destination = DEST.resolve()
    resolved_target = target.resolve()
    return resolved_target == destination or destination in resolved_target.parents

def section(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)

def ask(question):
    return input(f"\n{question} [E/h]: ").strip().lower() in (
        "e", "evet", "y", "yes"
    )

def choose_profile(profiles):
    """Let user choose from multiple profiles."""
    if not profiles:
        return None
    
    if len(profiles) == 1:
        print(f"\n[BİLGİ] Tek profil bulundu: {profiles[0]['name']} ({profiles[0]['browser']})")
        if ask("Bu profil kullanılsın mı?"):
            return profiles[0]
        return None
    
    print(f"\n{len(profiles)} PROFİL BULUNDU:")
    print("-" * 60)
    for i, p in enumerate(profiles, 1):
        bookmarks_count = p.get('bookmarks_count', 0)
        print(f"  {i}. {p['browser']} / {p['name']}")
        print(f"     Yer imi dosyası: {p['bookmarks_file']}")
        print(f"     Yer imi sayısı: ~{bookmarks_count}")
        print()
    
    while True:
        try:
            choice = input(f"Profil seçin (1-{len(profiles)}) veya 'q' çıkış: ").strip()
            if choice.lower() in ('q', 'quit', 'çıkış'):
                return None
            idx = int(choice) - 1
            if 0 <= idx < len(profiles):
                return profiles[idx]
            print(f"Geçersiz seçim. 1-{len(profiles)} arası girin.")
        except ValueError:
            print("Lütfen bir sayı girin.")
        except KeyboardInterrupt:
            print("\nİptal edildi.")
            return None

def discover_profiles():
    """Discover all Chrome/Chromium profiles with bookmarks across all browser roots."""
    profiles = []
    
    for root in BROWSER_ROOTS:
        browser_name = root.name
        if browser_name == "User Data":  # Windows
            browser_name = root.parent.name
        
        print(f"[TARANIYOR] {root}")
        
        # Chrome Local State üzerinden profilleri keşfet
        state_file = root / "Local State"
        
        known_profiles = {}
        if state_file.is_file():
            try:
                with state_file.open(encoding="utf-8") as f:
                    state = json.load(f)
                
                info = state.get("profile", {}).get("info_cache", {})
                
                for profile_name, profile_info in info.items():
                    profile_dir = root / profile_name
                    known_profiles[profile_name] = profile_dir
                    
            except Exception as error:
                print(f"[UYARI] Local State okunamadı: {error}")
        
        # Also scan directories directly for profiles not in Local State
        try:
            profile_entries = list(root.iterdir())
        except OSError as error:
            print(f"[UYARI] Profil dizini okunamadı: {root}: {error}")
            profile_entries = []

        for profile_dir in profile_entries:
            if not profile_dir.is_dir():
                continue
            if profile_dir.name not in known_profiles:
                known_profiles[profile_dir.name] = profile_dir
        
        # Check each profile for bookmarks
        for profile_name, profile_dir in known_profiles.items():
            for filename in ("AccountBookmarks", "Bookmarks"):
                bookmarks_path = profile_dir / filename
                
                if bookmarks_path.is_file():
                    # Count bookmarks
                    count = 0
                    try:
                        with bookmarks_path.open(encoding="utf-8") as f:
                            data = json.load(f)
                        # Quick count of URLs
                        def count_urls(node):
                            c = 0
                            if isinstance(node, dict):
                                if node.get("type") == "url" and node.get("url"):
                                    c += 1
                                for v in node.values():
                                    c += count_urls(v)
                            elif isinstance(node, list):
                                for v in node:
                                    c += count_urls(v)
                            return c
                        count = count_urls(data)
                    except (OSError, json.JSONDecodeError) as error:
                        print(f"[UYARI] Yer imi sayımı yapılamadı: {bookmarks_path}: {error}")
                    
                    profiles.append({
                        "browser": browser_name,
                        "name": profile_name,
                        "bookmarks_file": bookmarks_path,
                        "bookmarks_count": count,
                        "profile_dir": profile_dir
                    })
    
    return profiles

def extract_urls(node, urls):
    if isinstance(node, dict):
        if node.get("type") == "url":
            url = node.get("url")
            if isinstance(url, str):
                urls.add(url)
        for value in node.values():
            extract_urls(value, urls)
    elif isinstance(node, list):
        for value in node:
            extract_urls(value, urls)

def read_bookmarks(bookmarks_file):
    urls = set()
    
    try:
        with bookmarks_file.open(encoding="utf-8") as f:
            data = json.load(f)
        
        extract_urls(data, urls)
        print(f"[OK] {bookmarks_file.parent.name}/{bookmarks_file.name}: {len(urls)} bağlantı")
        
    except Exception as error:
        print(f"[HATA] {bookmarks_file}: {error}")
        return None
    
    print(f"\nToplam benzersiz bağlantı: {len(urls)}")
    return urls

def github_api(url):
    headers = {
        "User-Agent": f"GitHub-Bookmark-Downloader/{VERSION}",
        "Accept": "application/vnd.github+json"
    }
    
    token = os.environ.get("GITHUB_TOKEN")
    
    if token:
        headers["Authorization"] = f"Bearer {token}"
    
    request = urllib.request.Request(url, headers=headers)
    
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())

def get_org_repositories(org):
    repos = set()
    page = 1
    
    print(f"\n[ORGANİZASYON] {org}")
    
    while True:
        url = (
            f"https://api.github.com/orgs/{org}/repos"
            f"?per_page=100&page={page}&type=all"
        )
        
        try:
            data = github_api(url)
        except urllib.error.HTTPError as error:
            print(f"[API HATASI] {org}: HTTP {error.code}")
            break
        except Exception as error:
            print(f"[API HATASI] {org}: {error}")
            break
        
        if not isinstance(data, list) or not data:
            break
        
        for item in data:
            full_name = item.get("full_name")
            if full_name:
                repos.add(full_name)
        
        if len(data) < 100:
            break
        
        page += 1
    
    print(f"[BULUNDU] {len(repos)} repo")
    return repos

def is_organization(owner):
    try:
        data = github_api(f"https://api.github.com/users/{owner}")
        return data.get("type") == "Organization"
    except Exception:
        return False

def normalize_github_url(link):
    try:
        parsed = urlparse(link)
        
        if (parsed.hostname or "").lower() not in (
            "github.com", "www.github.com"
        ):
            return None
        
        parts = [
            unquote(x)
            for x in parsed.path.strip("/").split("/")
            if x
        ]
        
        if not parts:
            return None
        
        # Organizasyon repository sayfası
        if (
            len(parts) >= 3
            and parts[0] == "orgs"
            and parts[2] == "repositories"
        ):
            org = parts[1]
            return ("org", org) if is_valid_github_owner(org) else None

        if parts[0].lower() in EXCLUDED:
            return None
        
        # Organizasyon ana sayfası
        if len(parts) == 1:
            owner = parts[0]
            return ("possible_org", owner) if is_valid_github_owner(owner) else None
        
        owner, repo = parts[:2]
        
        if not is_valid_github_owner(owner):
            return None
        
        if repo.lower() in EXCLUDED:
            return None
        
        if repo.endswith(".git"):
            repo = repo[:-4]
        
        if not is_valid_github_repo(repo):
            return None
        
        return ("repo", f"{owner}/{repo}")
    
    except Exception:
        return None

def discover_repositories(urls):
    repos = set()
    organizations = set()
    possible_orgs = set()
    
    for link in urls:
        result = normalize_github_url(link)
        
        if not result:
            continue
        
        kind, value = result
        
        if kind == "repo":
            repos.add(value)
        elif kind == "org":
            organizations.add(value)
        elif kind == "possible_org":
            possible_orgs.add(value)
    
    print(f"\nDoğrudan repo bağlantıları: {len(repos)}")
    print(f"Organizasyon bağlantıları: {len(organizations)}")
    
    # Ana sayfa bağlantılarının organizasyon olup olmadığını doğrula
    for owner in sorted(possible_orgs):
        if is_organization(owner):
            organizations.add(owner)
    
    for org in sorted(organizations):
        repos.update(get_org_repositories(org))
    
    return repos

def inspect_repositories(repos):
    new = []
    existing = []
    conflicts = []
    
    for name in sorted(repos):
        target = DEST / name

        if not is_safe_destination(target):
            conflicts.append(name)
            continue
        
        if (target / ".git").is_dir():
            existing.append(name)
        elif target.exists():
            conflicts.append(name)
        else:
            new.append(name)
    
    return new, existing, conflicts

def select_repositories(repos):
    """Interactive selection of repositories to download."""
    if not repos:
        return []
    
    sorted_repos = sorted(repos)
    
    section("REPO SEÇİMİ")
    print(f"Toplam {len(sorted_repos)} repo keşfedildi.")
    print("İndirmek istediğiniz repoları seçin:\n")
    
    print("  0. Hepsini seç")
    for i, repo in enumerate(sorted_repos, 1):
        print(f"  {i}. {repo}")
    
    print()
    
    while True:
        try:
            choice = input(f"Seçim (0-{len(sorted_repos)}, virgülle ayrılmış, aralık için '-', 'q' çıkış): ").strip()
            
            if choice.lower() in ('q', 'quit', 'çıkış'):
                return None
            
            if choice == "0":
                print(f"\n[SEÇİLDİ] Tüm {len(sorted_repos)} repo seçildi.")
                return sorted_repos
            
            selected = set()
            parts = [p.strip() for p in choice.split(",")]
            
            for part in parts:
                if "-" in part and not part.startswith("-"):
                    # Range like "1-5"
                    try:
                        start, end = map(int, part.split("-", 1))
                        if 1 <= start <= end <= len(sorted_repos):
                            for idx in range(start, end + 1):
                                selected.add(sorted_repos[idx - 1])
                        else:
                            print(f"Geçersiz aralık: {part}")
                            raise ValueError()
                    except ValueError:
                        print(f"Geçersiz aralık formatı: {part}")
                        break
                else:
                    # Single number
                    try:
                        idx = int(part)
                        if 1 <= idx <= len(sorted_repos):
                            selected.add(sorted_repos[idx - 1])
                        else:
                            print(f"Geçersiz seçim: {idx} (1-{len(sorted_repos)} arası olmalı)")
                            raise ValueError()
                    except ValueError:
                        print(f"Geçersiz giriş: {part}")
                        break
            else:
                # No break occurred
                if selected:
                    print(f"\n[SEÇİLDİ] {len(selected)} repo:")
                    for repo in sorted(selected):
                        print(f"  + {repo}")
                    return sorted(selected)
                else:
                    print("Hiçbir repo seçilmedi.")
        
        except KeyboardInterrupt:
            print("\nİptal edildi.")
            return None

def download_repositories(repos):
    DEST.mkdir(parents=True, exist_ok=True)
    
    success = 0
    failed = 0
    skipped = 0
    results = []
    
    for index, name in enumerate(sorted(repos), 1):
        if "/" not in name:
            print(f"\n[{index}/{len(repos)}] {name}")
            print("[HATA] Geçersiz repository adı")
            failed += 1
            results.append([name, "GEÇERSİZ"])
            continue

        owner, repo = name.split("/", 1)
        if "/" in repo or not is_valid_github_owner(owner) or not is_valid_github_repo(repo):
            print(f"\n[{index}/{len(repos)}] {name}")
            print("[HATA] Geçersiz repository adı")
            failed += 1
            results.append([name, "GEÇERSİZ"])
            continue

        target = DEST / name

        if not is_safe_destination(target):
            print(f"\n[{index}/{len(repos)}] {name}")
            print("[HATA] Güvenli indirme dizini dışına çıkılıyor")
            failed += 1
            results.append([name, "GEÇERSİZ"])
            continue
        
        print(f"\n[{index}/{len(repos)}] {name}")
        
        if (target / ".git").is_dir():
            print("[MEVCUT] Atlandı")
            skipped += 1
            results.append([name, "MEVCUT"])
            continue
        
        if target.exists():
            print("[ÇAKIŞMA] Korundu")
            skipped += 1
            results.append([name, "ÇAKIŞMA"])
            continue
        
        target.parent.mkdir(parents=True, exist_ok=True)
        
        command = [
            "git",
            "-c", "credential.interactive=never",
            "clone",
            "--depth", "1",
            f"https://github.com/{name}.git",
            str(target)
        ]
        
        try:
            env = os.environ.copy()
            token = env.get("GITHUB_TOKEN")
            if token:
                encoded = base64.b64encode(
                    f"x-access-token:{token}".encode("utf-8")
                ).decode("ascii")
                try:
                    config_count = int(env.get("GIT_CONFIG_COUNT", "0"))
                except ValueError:
                    config_count = 0
                env["GIT_CONFIG_COUNT"] = str(config_count + 1)
                env[f"GIT_CONFIG_KEY_{config_count}"] = "http.extraheader"
                env[f"GIT_CONFIG_VALUE_{config_count}"] = f"Authorization: Basic {encoded}"

            result = subprocess.run(command, env=env)
            
            if result.returncode == 0:
                print("[BAŞARILI]")
                success += 1
                results.append([name, "BAŞARILI"])
            else:
                print("[BAŞARISIZ]")
                failed += 1
                results.append([name, "BAŞARISIZ"])
                if target.exists():
                    shutil.rmtree(target)
        except Exception as error:
            print(f"[HATA] {error}")
            failed += 1
            results.append([name, str(error)])
            if target.exists():
                shutil.rmtree(target)
    
    report = DEST / (
        "download-report-" +
        datetime.now().strftime("%Y%m%d-%H%M%S") +
        ".csv"
    )
    
    with report.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Repository", "Status"])
        writer.writerows(results)
    
    section("İNDİRME RAPORU")
    
    print(f"Başarılı : {success}")
    print(f"Mevcut   : {skipped}")
    print(f"Başarısız: {failed}")
    print(f"Toplam   : {len(repos)}")
    print(f"CSV      : {report}")
    print(f"Konum    : {DEST}")

def main():
    section(f"GITHUB BOOKMARK DOWNLOADER v{VERSION}")
    
    system = platform.system()
    print(f"İşletim sistemi: {system}")
    print(f"Tarama konumları: {len(BROWSER_ROOTS)}")
    for root in BROWSER_ROOTS:
        print(f"  - {root}")
    print("AccountBookmarks ve Bookmarks destekleniyor.")
    print("Yer imi dosyaları salt okunur işlenecek.")
    print(f"İndirme klasörü: {DEST}")
    
    # Ensure download directory exists
    DEST.mkdir(parents=True, exist_ok=True)
    print(f"\n[OK] İndirme klasörü hazır: {DEST}")
    
    if not shutil.which("git"):
        print("\n[HATA] Git bulunamadı.")
        return
    
    if not ask("Yer imi taramasına başlansın mı?"):
        print("İptal edildi.")
        return
    
    section("PROFİLLER ARANIYOR")
    
    profiles = discover_profiles()
    
    if not profiles:
        print("[HATA] Hiçbir yer imi dosyası bulunamadı.")
        print("Desteklenen tarayıcılar: Chrome, Chrome Beta, Chrome Canary, Chromium, Brave, Edge")
        return
    
    # Let user choose profile
    chosen = choose_profile(profiles)
    
    if not chosen:
        print("İptal edildi.")
        return
    
    print(f"\n[SEÇİLDİ] {chosen['browser']} / {chosen['name']}")
    print(f"Yer imi dosyası: {chosen['bookmarks_file']}")
    
    if not ask("Seçili profildeki yer imleri işlensin mi?"):
        print("İptal edildi.")
        return
    
    section("YER İMLERİ OKUNUYOR")
    
    urls = read_bookmarks(chosen['bookmarks_file'])
    
    if urls is None:
        return
    
    if not urls:
        print("[HATA] Yer imi bulunamadı.")
        return
    
    section("GITHUB REPO KEŞFİ")
    
    repos = discover_repositories(urls)
    
    if not repos:
        print("[SONUÇ] GitHub reposu bulunamadı.")
        return
    
    # Ana döngü: repo seçimi ve indirme işlemi
    while True:
        # Interactive repository selection
        selected_repos = select_repositories(repos)
        
        if selected_repos is None:
            print("İptal edildi.")
            return
        
        if not selected_repos:
            print("Hiçbir repo seçilmedi.")
            # Kullanıcıya tekrar deneme şansı ver
            if not ask("Tekrar repo seçmek ister misiniz?"):
                return
            continue
        
        new, existing, conflicts = inspect_repositories(selected_repos)
        
        section("İNDİRME ÖNCESİ RAPOR")
        
        print(f"Seçilen repo     : {len(selected_repos)}")
        print(f"Yeni repo        : {len(new)}")
        print(f"Mevcut repo      : {len(existing)}")
        print(f"Klasör çakışması : {len(conflicts)}")
        print(f"Hedef            : {DEST}")
        
        if not new:
            print("\nYeni indirilecek repo yok.")
        else:
            print("\nİNDİRİLECEK YENİ REPOLAR:")
            for name in new:
                print("  +", name)
            
            if ask(f"{len(new)} yeni repo indirilsin mi?"):
                download_repositories(new)
            else:
                print("\nİndirme iptal edildi. Mevcut dosyalara dokunulmadı.")
        
        # İndirme tamamlandı, kullanıcıya devam sorusu sor
        print()
        section("İŞLEM TAMAMLANDI")
        while True:
            choice = input("Başka indirmek istediğiniz repo var mı? (e/evet - tekrar seç, q/çıkış - programdan çık): ").strip().lower()
            if choice in ('e', 'evet', 'y', 'yes'):
                print("\nRepo seçim ekranına dönülüyor...")
                break  # Ana döngünün başına dön
            elif choice in ('q', 'quit', 'çıkış', 'h', 'hayır', 'n', 'no'):
                print("Program sonlandırılıyor. İyi günler!")
                return
            else:
                print("Geçersiz seçim. Lütfen 'e' (evet), 'h' (hayır) veya 'q' (çıkış) girin.")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nKullanıcı tarafından iptal edildi.")
        sys.exit(1)
