//! Runs the worker as a launchd agent, so tasks keep running after the app quits. The
//! app installs or updates it when it opens. In development, it runs the checkout with
//! uv.

use std::{
    env,
    error::Error,
    ffi::OsString,
    fs, io,
    path::{Path, PathBuf},
    process::Command,
    time::Duration,
};

use plist::{Dictionary, Value};
use service_manager::{
    LaunchdServiceManager, RestartPolicy, ServiceInstallCtx, ServiceLabel, ServiceManager,
    ServiceUninstallCtx,
};
use tauri::{AppHandle, Manager};

use super::{utils, Sidecar};
use crate::logs;

const NAME: &str = "worker";
/// The app's version from package.json, set by build.rs. Empty if the backend hasn't been
/// packaged, such as in development.
const VERSION: &str = utils::BACKEND_VERSION;
/// How long launchd waits for it to stop before killing it, such as when logging out.
const EXIT_TIMEOUT_SECS: u64 = 10;
/// It kills itself on SIGTERM, so this is only for a stuck worker.
const KILL_TIMEOUT: Duration = Duration::from_secs(5);

/// Doesn't get the API token, since the agent's commands can see its environment.
pub struct Worker;

impl Sidecar for Worker {
    /// Stops it if it runs another version, which may use the old tables.
    fn stop_for_upgrade(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        if !is_current(app)? {
            kill(&label(app))?;
        }
        Ok(())
    }

    fn start(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        if is_current(app)? {
            return Ok(());
        }
        kill(&label(app))?;

        let (program, args, working_dir) = if tauri::is_dev() {
            match utils::backend(app) {
                utils::Backend::Python => {
                    let backend = Path::new(concat!(env!("CARGO_MANIFEST_DIR"), "/../../backend"))
                        .canonicalize()?;
                    let args = ["run", "python", "-m", "capri.main", "worker", "start"];
                    (find_in_path("uv")?, args.to_vec(), backend)
                }
                utils::Backend::Go => {
                    let backend =
                        Path::new(concat!(env!("CARGO_MANIFEST_DIR"), "/../../backend-go"))
                            .canonicalize()?;
                    let args = ["run", "./cmd/capri", "worker", "start"];
                    (find_in_path("go")?, args.to_vec(), backend)
                }
            }
        } else {
            let config_dir = app.path().app_config_dir()?;
            fs::create_dir_all(&config_dir)?;
            (install_binary(app)?, vec!["worker", "start"], config_dir)
        };

        let log_dir = utils::data_dir(app)?.join("logs");
        fs::create_dir_all(&log_dir)?;
        logs::create(&log_dir, NAME)?;
        let log = log_dir.join(format!("{NAME}.log"));

        let mut program_args = vec![path_value(&program)];
        program_args.extend(args.iter().map(|arg| Value::from(*arg)));
        let mut plist = Dictionary::new();
        plist.insert("Label".into(), label(app).into());
        // Shows it as part of the app in System Settings > Login Items
        plist.insert(
            "AssociatedBundleIdentifiers".into(),
            app.config().identifier.clone().into(),
        );
        plist.insert("ProgramArguments".into(), Value::Array(program_args));
        plist.insert("EnvironmentVariables".into(), environment(app)?.into());
        plist.insert("WorkingDirectory".into(), path_value(&working_dir));
        plist.insert("StandardOutPath".into(), path_value(&log));
        plist.insert("StandardErrorPath".into(), path_value(&log));
        plist.insert("RunAtLoad".into(), true.into());
        plist.insert("KeepAlive".into(), true.into());
        plist.insert("ExitTimeOut".into(), EXIT_TIMEOUT_SECS.into());
        // Otherwise, macOS can slow down the agent's commands and VMs
        plist.insert("ProcessType".into(), "Interactive".into());
        let mut contents = Vec::new();
        Value::from(plist).to_writer_xml(&mut contents)?;

        // Writes the plist to ~/Library/LaunchAgents and loads it, which starts it
        LaunchdServiceManager::user().install(ServiceInstallCtx {
            label: label(app).parse()?,
            program,
            args: args.into_iter().map(OsString::from).collect(),
            contents: Some(String::from_utf8(contents)?),
            username: None,
            working_directory: Some(working_dir),
            environment: None,
            autostart: true,
            restart_policy: RestartPolicy::default(),
        })?;
        Ok(())
    }

    /// Keeps running after the app quits.
    fn stop(&self) {}
}

fn label(app: &AppHandle) -> String {
    // Its own label, so the dev agent can't replace the installed app's worker
    let suffix = if tauri::is_dev() { "-dev" } else { "" };
    format!("{}.{NAME}{suffix}", app.config().identifier)
}

fn plist_path(app: &AppHandle) -> Result<PathBuf, Box<dyn Error>> {
    let agents = app.path().home_dir()?.join("Library/LaunchAgents");
    Ok(agents.join(format!("{}.plist", label(app))))
}

/// The packaged backend for this version, which the agent runs.
fn binary_path(app: &AppHandle) -> Result<PathBuf, Box<dyn Error>> {
    let name = format!(
        "{}{}",
        utils::backend(app).binary_stem(),
        env::consts::EXE_SUFFIX
    );
    Ok(app
        .path()
        .app_data_dir()?
        .join("backend")
        .join(VERSION)
        .join(name))
}

/// Whether the agent runs this app's backend. Never in development, since the checkout
/// may have changed.
fn is_current(app: &AppHandle) -> Result<bool, Box<dyn Error>> {
    if tauri::is_dev() {
        return Ok(false);
    }
    if VERSION.is_empty() {
        return Err("the app was built without the backend".into());
    }
    let binary = binary_path(app)?;
    let Ok(plist) = Value::from_file(plist_path(app)?) else {
        return Ok(false);
    };
    let program = plist
        .as_dictionary()
        .and_then(|plist| plist.get("ProgramArguments"))
        .and_then(Value::as_array)
        .and_then(|args| args.first())
        .and_then(Value::as_string);
    Ok(binary.exists() && program == binary.to_str())
}

/// Removes it, and waits for it to stop. Its SIGTERM handler stops it at once,
/// interrupting any run or reply. The next worker deletes their VMs and marks them as
/// failed.
pub(crate) fn kill(label: &str) -> Result<(), Box<dyn Error>> {
    let pid = job_pid(label);
    // Removing the job first stops launchd from starting it again
    LaunchdServiceManager::user().uninstall(ServiceUninstallCtx {
        label: label.parse::<ServiceLabel>()?,
    })?;
    if let Some(pid) = pid {
        // launchd makes it a process group, which includes PyInstaller's or uv's child
        utils::terminate(pid, KILL_TIMEOUT);
    }
    Ok(())
}

fn job_pid(label: &str) -> Option<u32> {
    let output = Command::new("/bin/launchctl")
        .args(["list", label])
        .output()
        .ok()?;
    String::from_utf8_lossy(&output.stdout)
        .lines()
        .find_map(|line| line.trim().strip_prefix("\"PID\" = "))
        .and_then(|pid| pid.trim_end_matches(';').parse().ok())
}

/// Copies the packaged backend out of the app, so moving or updating the app doesn't
/// affect the agent, and deletes other versions.
fn install_binary(app: &AppHandle) -> Result<PathBuf, Box<dyn Error>> {
    let binary = binary_path(app)?;
    let version_dir = binary.parent().ok_or("no version folder")?;
    fs::create_dir_all(version_dir)?;
    let temp = version_dir.join("new");
    fs::copy(bundled_binary(app)?, &temp)?;
    fs::rename(temp, &binary)?;

    let backend_dir = version_dir.parent().ok_or("no backend folder")?;
    for entry in fs::read_dir(backend_dir)? {
        let entry = entry?;
        if entry.file_type()?.is_dir() && entry.file_name() != VERSION {
            fs::remove_dir_all(entry.path())?;
        }
    }
    Ok(binary)
}

fn bundled_binary(app: &AppHandle) -> io::Result<PathBuf> {
    let name = format!(
        "{}{}",
        utils::backend(app).binary_stem(),
        env::consts::EXE_SUFFIX
    );
    Ok(tauri::utils::platform::current_exe()?.with_file_name(name))
}

fn environment(app: &AppHandle) -> Result<Dictionary, Box<dyn Error>> {
    let mut env = Dictionary::new();
    // launchd's PATH doesn't have Homebrew, which has limactl
    let base = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin";
    let path = match env::var("PATH") {
        // Also finds uv and the tools a developer has
        Ok(path) if tauri::is_dev() => format!("{path}:{base}"),
        _ => base.into(),
    };
    env.insert("PATH".into(), path.into());
    env.insert("PYTHONUNBUFFERED".into(), "1".into());
    env.insert("CAPRI_DATA_DIR".into(), path_value(&utils::data_dir(app)?));
    env.insert("CAPRI_VERSION".into(), VERSION.into());
    for name in ["CAPRI_ENV_FILE", "DATABASE_PATH"] {
        if let Ok(value) = env::var(name) {
            env.insert(name.into(), value.into());
        }
    }
    if !tauri::is_dev() && !env.contains_key("CAPRI_ENV_FILE") {
        let file = app.path().app_config_dir()?.join(".env");
        env.insert("CAPRI_ENV_FILE".into(), path_value(&file));
    }
    Ok(env)
}

fn find_in_path(program: &str) -> Result<PathBuf, Box<dyn Error>> {
    let path = env::var_os("PATH").unwrap_or_default();
    env::split_paths(&path)
        .map(|dir| dir.join(program))
        .find(|candidate| candidate.is_file())
        .ok_or_else(|| format!("{program} isn't on the PATH").into())
}

fn path_value(path: &Path) -> Value {
    Value::from(path.to_string_lossy().into_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Uses launchd, so it's ignored by default. Run with `cargo test -- --ignored`.
    #[test]
    #[ignore]
    fn kill_stops_the_job_and_its_children() {
        let label = format!("com.capri.test-kill-{}", std::process::id());
        let script = "sleep 300 & wait";
        let mut plist = Dictionary::new();
        plist.insert("Label".into(), label.clone().into());
        plist.insert(
            "ProgramArguments".into(),
            Value::Array(vec!["/bin/sh".into(), "-c".into(), script.into()]),
        );
        plist.insert("RunAtLoad".into(), true.into());
        plist.insert("KeepAlive".into(), true.into());
        let mut contents = Vec::new();
        Value::from(plist).to_writer_xml(&mut contents).unwrap();
        LaunchdServiceManager::user()
            .install(ServiceInstallCtx {
                label: label.parse().unwrap(),
                program: "/bin/sh".into(),
                args: vec![],
                contents: Some(String::from_utf8(contents).unwrap()),
                username: None,
                working_directory: None,
                environment: None,
                autostart: false,
                restart_policy: RestartPolicy::default(),
            })
            .unwrap();

        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(10);
        let pid = loop {
            if let Some(pid) = job_pid(&label) {
                break pid;
            }
            assert!(std::time::Instant::now() < deadline, "the job didn't start");
            std::thread::sleep(std::time::Duration::from_millis(100));
        };
        let group = || {
            let output = Command::new("/bin/ps")
                .args(["-axo", "pgid=,stat="])
                .output()
                .unwrap();
            String::from_utf8_lossy(&output.stdout)
                .lines()
                .filter(|line| {
                    let mut fields = line.split_whitespace();
                    fields.next() == Some(&pid.to_string())
                        && !fields.next().unwrap_or("Z").starts_with('Z')
                })
                .count()
        };
        while group() < 2 {
            assert!(
                std::time::Instant::now() < deadline,
                "the child didn't start"
            );
            std::thread::sleep(std::time::Duration::from_millis(100));
        }

        kill(&label).unwrap();
        std::thread::sleep(std::time::Duration::from_millis(500));
        assert_eq!(group(), 0, "processes of the job are still running");
        assert_eq!(job_pid(&label), None, "launchd started it again");
    }
}
