//! FenixRemote: destek kodu ile anlık destek oturumu.
//!
//! Müşteri https://<sunucu>/destek sayfasından teknisyenin verdiği 6 haneli kodu girer ve
//! `FenixRemote-Destek-<kod>.exe` dosyasını indirir. Program açıldığında dosya adındaki kodu
//! okur ve kendi ID'sini `<api-server>/fx/client/join` adresine bildirir. Teknisyen panelde
//! "Destek oturumları" listesinde müşteriyi görür ve bağlanır; müşteri ekranda kabul eder.
//!
//! macOS'ta kod, indirilen FenixRemote-Destek-<kod>.dmg dosyasının adından okunur.
//!
//! Şifre gönderilmez: bağlantı müşterinin onayıyla kurulur.

use hbb_common::{config::Config, log};
use std::time::Duration;

/// Oturum açık kaldığı sürece sunucuya "buradayım" bildirimi aralığı.
const HEARTBEAT: Duration = Duration::from_secs(20);
/// En fazla bu kadar süre bildirim yapılır (destek oturumu üst sınırı).
const MAX_RUNTIME: Duration = Duration::from_secs(8 * 60 * 60);

/// Dosya adından destek kodunu çıkarır: "...destek-123456...", "(1)" gibi ekler sorun değildir.
pub fn code_from_name(name: &str) -> Option<String> {
    let lower = name.to_lowercase();
    let file = lower.rsplit(['\\', '/']).next().unwrap_or(&lower);
    let pos = file.find("destek")?;
    let rest = &file[pos + "destek".len()..];
    let rest = rest.trim_start_matches(|c: char| c == '-' || c == '_' || c == ' ');
    let digits: String = rest.chars().take_while(|c| c.is_ascii_digit()).collect();
    if digits.len() == 6 {
        Some(digits)
    } else {
        None
    }
}

/// Bu çalıştırmanın destek kodu (yalnızca kurulu olmayan, indirilmiş dosyadan çalışırken).
pub fn support_code() -> Option<String> {
    if let Ok(v) = std::env::var("FENIX_SUPPORT_CODE") {
        if let Some(c) = code_from_name(&format!("destek-{}", v.trim())) {
            return Some(c);
        }
    }
    if let Ok(name) = std::env::var(crate::common::PORTABLE_APPNAME_RUNTIME_ENV_KEY) {
        if let Some(c) = code_from_name(&name) {
            return Some(c);
        }
    }
    if let Some(c) = std::env::current_exe()
        .ok()
        .and_then(|exe| code_from_name(exe.to_str().unwrap_or_default()))
    {
        return Some(c);
    }
    #[cfg(target_os = "macos")]
    if let Some(c) = macos_code_from_dmg() {
        return Some(c);
    }
    None
}

/// macOS: uygulama paketinin adı sabittir; kod indirilen .dmg'nin adındadır
/// (FenixRemote-Destek-123456.dmg). Bkz. `dmg_match`.
#[cfg(target_os = "macos")]
fn macos_dmg_match() -> Option<(String, bool)> {
    let exe = std::env::current_exe().ok()?;
    let out = std::process::Command::new("/usr/bin/hdiutil").arg("info").output().ok()?;
    dmg_match(&String::from_utf8_lossy(&out.stdout), exe.to_str()?)
}

#[cfg(target_os = "macos")]
fn macos_code_from_dmg() -> Option<String> {
    macos_dmg_match().map(|(c, _)| c)
}

/// Bu süreç kesin olarak bir destek dosyası mı? (dosya adı, ortam değişkeni ya da uygulama
/// doğrudan destek DMG'sinin içinden / Gatekeeper kopyasından çalışıyor). Uygulamalar'a
/// sürüklenmiş kopya oturuma katılır ama kesin sayılmaz: teknisyenin kurulu uygulaması,
/// takılı kalmış bir destek DMG'si yüzünden kısıtlı arayüze düşmesin.
fn is_strict_support() -> bool {
    static STRICT: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *STRICT.get_or_init(|| {
        if let Ok(v) = std::env::var("FENIX_SUPPORT_CODE") {
            if code_from_name(&format!("destek-{}", v.trim())).is_some() {
                return true;
            }
        }
        if let Ok(name) = std::env::var(crate::common::PORTABLE_APPNAME_RUNTIME_ENV_KEY) {
            if code_from_name(&name).is_some() {
                return true;
            }
        }
        if std::env::current_exe()
            .ok()
            .and_then(|exe| code_from_name(exe.to_str().unwrap_or_default()))
            .is_some()
        {
            return true;
        }
        #[cfg(target_os = "macos")]
        if let Some((_, strict)) = macos_dmg_match() {
            return strict;
        }
        false
    })
}

/// Destek dosyasında arayüzü sadeleştirir: yalnızca gelen bağlantı (uzak ID kutusu, adres
/// defteri, son bağlantılar yok), ayarlar, hesap girişi ve kurulum kapalı. Teknisyenin
/// kurduğu normal uygulama etkilenmez. `load_custom_client` sonunda çağrılır.
pub fn apply_support_ui() {
    if !is_strict_support() {
        return;
    }
    let mut hard = hbb_common::config::HARD_SETTINGS.write().unwrap();
    hard.insert("conn-type".to_owned(), "incoming".to_owned());
    for k in ["disable-settings", "disable-account", "disable-ab", "disable-installation"] {
        hard.insert(k.to_owned(), "Y".to_owned());
    }
}

/// `hdiutil info` çıktısından, `exe` yolunu içeren takılı görüntünün destek kodunu bulur.
/// Gatekeeper uygulamayı rastgele bir yola taşıdıysa (App Translocation) bağ kurulamaz;
/// o durumda yalnızca tek bir destek görüntüsü takılıysa onun kodu kabul edilir.
pub fn code_for_exe_from_hdiutil(info: &str, exe: &str) -> Option<String> {
    dmg_match(info, exe).map(|(c, _)| c)
}

/// `(kod, kesin)`: kesin = uygulama doğrudan destek görüntüsünün içinden ya da App
/// Translocation kopyasından çalışıyor; değilse tek takılı destek görüntüsünden çıkarım.
pub fn dmg_match(info: &str, exe: &str) -> Option<(String, bool)> {
    let mut images: Vec<(String, Vec<String>)> = Vec::new();
    for section in info.split("================================================") {
        let mut image_path = None;
        let mut mounts = Vec::new();
        for line in section.lines() {
            if let Some(rest) = line.strip_prefix("image-path") {
                image_path = Some(rest.trim_start_matches(|c: char| c == ' ' || c == ':' || c == '\t').to_string());
            } else if line.starts_with("/dev/") {
                if let Some(mount) = line.split('\t').nth(2).map(str::trim) {
                    if mount.starts_with('/') {
                        mounts.push(mount.to_string());
                    }
                }
            }
        }
        if let Some(path) = image_path {
            images.push((path, mounts));
        }
    }
    let inside = |mount: &str| exe.starts_with(&format!("{}/", mount.trim_end_matches('/')));
    if let Some((path, _)) = images.iter().find(|(_, m)| m.iter().any(|x| inside(x))) {
        return code_from_name(path).map(|c| (c, true));
    }
    // Uygulama takili bir disk goruntusunden calismiyor: App Translocation ile kopyalanmis ya da
    // musteri onu DMG'deki kisayolla Uygulamalar'a surüklemis. Tam olarak bir destek DMG'si
    // takiliysa kod odur. Baska bir diskten (/Volumes/...) calisan kopya baglanmaz.
    if exe.starts_with("/Volumes/") {
        return None;
    }
    let codes: Vec<String> = images.iter().filter_map(|(p, _)| code_from_name(p)).collect();
    if codes.len() == 1 {
        let strict = exe.contains("/AppTranslocation/");
        return codes.into_iter().next().map(|c| (c, strict));
    }
    None
}

/// Destek dosyası adı mı? (Windows'ta hızlı destek / taşınabilir modu açmak için)
pub fn is_support_exe(exe: &str) -> bool {
    code_from_name(exe).is_some()
}

fn current_id() -> String {
    #[cfg(not(any(target_os = "android", target_os = "ios")))]
    {
        let id = crate::ipc::get_id();
        if !id.is_empty() {
            return id;
        }
    }
    Config::get_id()
}

/// Release derlemesi `panic = 'abort'` ile derlenir: bir panik programı mesaj bırakmadan
/// kapatır (kayıt dosyası da tamponda kalır). Panik mesajını ve yerini hem kayda yazar hem
/// kayıt klasörüne `panic.txt` olarak eşzamanlı ekler.
pub fn install_panic_hook() {
    let prev = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        let thread = std::thread::current().name().unwrap_or("?").to_owned();
        let bt = std::backtrace::Backtrace::force_capture();
        let msg = format!(
            "[{}] PANIC (thread {}): {}\n{}\n",
            chrono_like_now(),
            thread,
            info,
            bt
        );
        log::error!("{}", msg);
        log::logger().flush();
        let path = Config::log_path().join("panic.txt");
        if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
            use std::io::Write;
            let _ = f.write_all(msg.as_bytes());
            let _ = f.sync_all();
        }
        prev(info);
    }));
}

fn chrono_like_now() -> String {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs().to_string())
        .unwrap_or_default()
}

/// Destek kodu varsa arka planda sunucuya kayıt ve periyodik bildirim başlatır.
pub fn start() {
    let Some(code) = support_code() else {
        return;
    };
    log::info!("FenixRemote destek kodu bulundu: {}", code);
    std::thread::spawn(move || run(code));
}

/// Katılım döngüsü. DİKKAT: `current_id()` (ipc::get_config) kendi tokio runtime'ını açar;
/// bir runtime'ın içinden (block_on/async) çağrılırsa panikler ve release derlemesinde
/// (panic = 'abort') tüm program kapanır. Bu yüzden döngü senkron; yalnızca HTTP isteği
/// ayrı bir runtime'da çalışır.
fn run(code: String) {
    let rt = match hbb_common::tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
    {
        Ok(rt) => rt,
        Err(e) => {
            log::error!("destek: runtime oluşturulamadı: {}", e);
            return;
        }
    };
    let started = std::time::Instant::now();
    let mut joined = false;
    let mut warned = false;
    while started.elapsed() < MAX_RUNTIME {
        let id = current_id();
        // ui_interface seçenek önbelleği bu iş parçacığında henüz dolmamış olabilir;
        // custom.txt'deki zorunlu ayarlar Config üzerinden okunur.
        let api = crate::common::get_api_server(
            Config::get_option("api-server"),
            Config::get_option("custom-rendezvous-server"),
        );
        if (id.is_empty() || api.is_empty()) && !warned {
            log::info!("destek: ID ya da sunucu henüz hazır değil (id boş: {}, api boş: {})", id.is_empty(), api.is_empty());
            warned = true;
        }
        if !id.is_empty() && !api.is_empty() {
            let body = serde_json::json!({
                "code": code,
                "id": id,
                "hostname": crate::common::hostname(),
                "os": std::env::consts::OS,
                "version": crate::VERSION,
                "uuid": crate::encode64(hbb_common::get_uuid()),
            });
            let url = format!("{}/fx/client/join", api);
            let res = rt.block_on(crate::post_request(url, body.to_string(), "Content-Type: application/json"));
            match res {
                Ok(resp) => {
                    let v: serde_json::Value = serde_json::from_str(&resp).unwrap_or_default();
                    match v["status"].as_str() {
                        Some("ok") => {
                            if !joined {
                                log::info!("destek: oturuma katıldı ({})", code);
                                joined = true;
                            }
                        }
                        Some("closed") | Some("expired") | Some("invalid") => {
                            log::info!("destek: oturum sona erdi ({:?})", v["status"]);
                            return;
                        }
                        _ => log::warn!("destek: beklenmeyen yanıt: {}", resp),
                    }
                }
                Err(e) => log::warn!("destek: sunucuya ulaşılamadı: {}", e),
            }
        }
        let wait = if joined { HEARTBEAT } else { Duration::from_secs(3) };
        std::thread::sleep(wait);
    }
}

#[cfg(test)]
mod tests {
    use super::code_from_name;

    #[test]
    fn parses_support_code() {
        assert_eq!(code_from_name("FenixRemote-Destek-482913.exe"), Some("482913".into()));
        assert_eq!(code_from_name("C:\\Users\\a\\Downloads\\FenixRemote-Destek-482913 (1).exe"), Some("482913".into()));
        assert_eq!(code_from_name("fenixremote_destek_000123.exe"), Some("000123".into()));
        assert_eq!(code_from_name("FenixRemote-1.5.5-windows-x64.exe"), None);
        assert_eq!(code_from_name("FenixRemote-Destek-12345.exe"), None);
        assert_eq!(code_from_name("/Users/a/Downloads/FenixRemote-Destek-482913 (2).dmg"), Some("482913".into()));
    }

    const INFO: &str = "framework : 1\n================================================\nimage-path      : /Users/a/Downloads/FenixRemote-Destek-482913 (2).dmg\nwriteable       : false\n/dev/disk4\tGUID_partition_scheme\t\n/dev/disk5s1\t41504653-0000\t/Volumes/FenixRemote\n================================================\nimage-path      : /Users/a/Other.dmg\n/dev/disk6s1\t41504653-0000\t/Volumes/Other\n";

    #[test]
    fn dmg_code_bound_to_running_app() {
        use super::code_for_exe_from_hdiutil as f;
        assert_eq!(f(INFO, "/Volumes/FenixRemote/FenixRemote.app/Contents/MacOS/FenixRemote"), Some("482913".into()));
        // Uygulamalar'a sürüklenmiş kopya: tek destek görüntüsü takılıysa onun kodu
        assert_eq!(f(INFO, "/Applications/FenixRemote.app/Contents/MacOS/FenixRemote"), Some("482913".into()));
        let two = format!("{}================================================\nimage-path      : /Users/a/Downloads/FenixRemote-Destek-111222.dmg\n/dev/disk7s1\t41504653-0000\t/Volumes/FenixRemote 2\n", INFO);
        assert_eq!(f(&two, "/Applications/FenixRemote.app/Contents/MacOS/FenixRemote"), None);
        assert_eq!(f(&two, "/Volumes/FenixRemote 2/FenixRemote.app/Contents/MacOS/FenixRemote"), Some("111222".into()));
        let none = "image-path      : /Users/a/Other.dmg\n/dev/disk6s1\t41504653-0000\t/Volumes/Other\n";
        assert_eq!(f(none, "/Applications/FenixRemote.app/Contents/MacOS/FenixRemote"), None);
        // benzer adlı başka bir birim eşleşmez
        assert_eq!(f(INFO, "/Volumes/FenixRemote 1/FenixRemote.app/Contents/MacOS/FenixRemote"), None);
        assert_eq!(f(INFO, "/private/var/folders/x/T/AppTranslocation/U/d/FenixRemote.app/Contents/MacOS/FenixRemote"), Some("482913".into()));
        assert_eq!(f("", "/Volumes/FenixRemote/FenixRemote.app/Contents/MacOS/FenixRemote"), None);
    }

    #[test]
    fn strictness_of_dmg_match() {
        use super::dmg_match as m;
        assert_eq!(m(INFO, "/Volumes/FenixRemote/FenixRemote.app/Contents/MacOS/FenixRemote"), Some(("482913".into(), true)));
        assert_eq!(m(INFO, "/private/var/folders/x/T/AppTranslocation/U/d/FenixRemote.app/Contents/MacOS/FenixRemote"), Some(("482913".into(), true)));
        assert_eq!(m(INFO, "/Applications/FenixRemote.app/Contents/MacOS/FenixRemote"), Some(("482913".into(), false)));
    }
}
