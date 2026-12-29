//! The signed release is selected by our own service. The web UI never supplies
//! a file name, URL, arguments or checksum to the Windows installer.
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, BufRead, Read},
    os::windows::{fs::OpenOptionsExt, process::CommandExt},
    path::{Path, PathBuf},
    process::Command,
    sync::Mutex,
};
use tauri::Manager;

#[derive(Debug)]
struct Package {
    version: String,
    digest: String,
    restart: bool,
}

#[derive(Default)]
pub struct Updates {
    pending: Mutex<Option<Package>>,
    directory: PathBuf,
}

fn version(value: &str) -> Option<[u32; 3]> {
    let mut parts = value.split('.');
    let result = [
        parts.next()?.parse().ok()?,
        parts.next()?.parse().ok()?,
        parts.next()?.parse().ok()?,
    ];
    parts.next().is_none().then_some(result)
}

fn package(value: &str, digest: &str) -> Option<Package> {
    if version(value)? <= version(env!("CARGO_PKG_VERSION"))?
        || digest.len() != 64
        || !digest.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return None;
    }
    Some(Package {
        version: value.into(),
        digest: digest.into(),
        restart: false,
    })
}

pub fn listen(app: &tauri::App, data: &Path, output: impl BufRead + Send + 'static) {
    app.manage(Updates {
        directory: data.join("updates"),
        ..Default::default()
    });
    let handle = app.handle().clone();
    std::thread::spawn(move || {
        for line in output.lines().map_while(Result::ok) {
            let updates = handle.state::<Updates>();
            let Ok(mut pending) = updates.pending.lock() else {
                break;
            };
            let fields: Vec<_> = line.split_ascii_whitespace().collect();
            match fields.as_slice() {
                ["ready", number, digest] => *pending = package(number, digest),
                ["cancel"] => *pending = None,
                ["restart"] if pending.is_some() => {
                    pending.as_mut().unwrap().restart = true;
                    drop(pending);
                    handle.exit(0);
                    break;
                }
                _ => (),
            }
        }
    });
}

// Hold a read-only handle denying writers and deletion through CreateProcess.
// A later exit must not install a file that changed after the original download.
fn verified_file(path: &Path, expected: &str) -> io::Result<File> {
    let mut file = File::options().read(true).share_mode(1).open(path)?;
    let mut hash = Sha256::new();
    let mut buffer = [0u8; 65536];
    loop {
        let n = file.read(&mut buffer)?;
        if n == 0 {
            break;
        }
        hash.update(&buffer[..n]);
    }
    if format!("{:x}", hash.finalize()) != expected {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "更新包已变化"));
    }
    Ok(file)
}

impl Updates {
    pub fn on_exit(&self) -> io::Result<()> {
        let Some(pkg) = self.pending.lock().unwrap().take() else {
            return Ok(());
        };
        // The next startup checks the actual running version before reporting success.
        fs::write(self.directory.join("attempted"), pkg.version)?;
        let setup = self.directory.join("setup.exe");
        let _locked = verified_file(&setup, &pkg.digest)?;
        let mut installer = Command::new(&setup);
        installer.args(["/S", "/UPDATE"]).creation_flags(0x08000000);
        if pkg.restart {
            installer.arg("/R");
        }
        installer.spawn()?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_downgrades_and_invalid_handoffs() {
        let hash = "f".repeat(64);
        assert!(package(env!("CARGO_PKG_VERSION"), &hash).is_none());
        assert!(package("0.0.1", &hash).is_none());
        assert!(package("99.0.0-beta", &hash).is_none());
        assert!(package("99.0.0", "missing").is_none());
        assert!(!package("99.0.0", &hash).unwrap().restart);
    }

    #[test]
    fn package_is_locked_until_spawn() {
        let exe = std::env::current_exe().unwrap();
        let digest = format!("{:x}", Sha256::digest(fs::read(&exe).unwrap()));
        assert!(verified_file(&exe, &digest).is_ok());
        assert!(verified_file(&exe, &"0".repeat(64)).is_err());
    }
}
