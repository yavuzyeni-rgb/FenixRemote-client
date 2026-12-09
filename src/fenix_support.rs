//! FenixRemote: destek kodu ile anlık destek oturumu.
//!
//! Müşteri https://<sunucu>/destek sayfasından teknisyenin verdiği 6 haneli kodu girer ve
//! `FenixRemote-Destek-<kod>.exe` dosyasını indirir. Program açıldığında dosya adındaki kodu
//! okur ve kendi ID'sini `<api-server>/fx/client/join` adresine bildirir. Teknisyen panelde
//! "Destek oturumları" listesinde müşteriyi görür ve bağlanır; müşteri ekranda kabul eder.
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
    let exe = std::env::current_exe().ok()?;
    code_from_name(exe.to_str().unwrap_or_default())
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

/// Destek kodu varsa arka planda sunucuya kayıt ve periyodik bildirim başlatır.
pub fn start() {
    let Some(code) = support_code() else {
        return;
    };
    log::info!("FenixRemote destek kodu bulundu: {}", code);
    std::thread::spawn(move || {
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
        rt.block_on(run(code));
    });
}

async fn run(code: String) {
    let started = std::time::Instant::now();
    let mut joined = false;
    while started.elapsed() < MAX_RUNTIME {
        let id = current_id();
        let api = crate::ui_interface::get_api_server();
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
            match crate::post_request(url, body.to_string(), "Content-Type: application/json").await {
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
        hbb_common::sleep(wait.as_secs_f32()).await;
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
    }
}
