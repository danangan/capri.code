//! Runs the worker, and the cleanup worker that deletes unused sandbox VMs, as launchd
//! agents. Each outlives a crash of the app and launchd restarts it if it stops. The app
//! installs or updates them when it opens, and removes them when it quits. In development,
//! they run the checkout with `uv run`.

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
const CLEANUP_NAME: &str = "cleanup-worker";
/// The app's version from package.json, set by build.rs. Empty if the backend hasn't been
/// packaged, such as in development.
const VERSION: &str = utils::BACKEND_VERSION;
/// How long launchd waits for it to stop before killing it, such as when logging out.
const EXIT_TIMEOUT_SECS: u64 = 10;
/// It kills itself on SIGTERM, so this is only for a stuck worker. Also the plist's
/// ExitTimeOut, so launchd and the app don't kill it while it saves the run in progress.
const KILL_TIMEOUT: Duration = Duration::from_secs(EXIT_TIMEOUT_SECS);

/// Doesn't get the API token, since the agent's commands can see its environment.
pub struct Worker;

impl Sidecar for Worker {
    /// Stops it if it runs another version, which may use the old tables.
    fn stop_for_upgrade(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        if !is_current(app, NAME)? {
            kill(&label(app, NAME))?;
        }
        Ok(())
    }

    fn start(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        start_agent(app, NAME, &["worker", "start"])
    }

    /// Removes it, so a run in progress is saved as interrupted. The next worker continues
    /// it.
    fn stop(&self, app: &AppHandle) {
        stop_agent(app, NAME)
    }
}

/// Deletes the VMs and folders of finished tasks and chats once they've gone unused for a
/// day. Its own launchd agent, with the worker's lifecycle: the app starts it when it
/// opens, and stops it when it quits.
pub struct CleanupWorker;

impl Sidecar for CleanupWorker {
    fn stop_for_upgrade(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        if !is_current(app, CLEANUP_NAME)? {
            kill(&label(app, CLEANUP_NAME))?;
        }
        Ok(())
    }

    fn start(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        start_agent(app, CLEANUP_NAME, &["cleanup-worker", "start"])
    }

    /// A scan in progress finishes first, so nothing is left half deleted.
    fn stop(&self, app: &AppHandle) {
        stop_agent(app, CLEANUP_NAME)
    }
}

/// Installs the agent for `name`, which runs the backend with `command`, and loads it.
pub(crate) fn start_agent(
    app: &AppHandle,
    name: &'static str,
    command: &[&str],
) -> Result<(), Box<dyn Error>> {
    if is_current(app, name)? {
        return Ok(());
    }
    kill(&label(app, name))?;

    let (program, args, working_dir) = if tauri::is_dev() {
        let backend =
            Path::new(concat!(env!("CARGO_MANIFEST_DIR"), "/../../backend")).canonicalize()?;
        let mut args = utils::DEV_BACKEND_ARGS.to_vec();
        args.extend(command);
        (find_in_path("uv")?, args, backend)
    } else {
        let config_dir = app.path().app_config_dir()?;
        fs::create_dir_all(&config_dir)?;
        (install_binary(app)?, command.to_vec(), config_dir)
    };

    let log_dir = utils::data_dir(app)?.join("logs");
    fs::create_dir_all(&log_dir)?;
    logs::create(&log_dir, name)?;
    let log = log_dir.join(format!("{name}.log"));

    let mut program_args = vec![path_value(&program)];
    program_args.extend(args.iter().map(|arg| Value::from(*arg)));
    let mut plist = Dictionary::new();
    plist.insert("Label".into(), label(app, name).into());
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
        label: label(app, name).parse()?,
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

/// Removes the agent, so it stops and launchd doesn't start it again.
pub(crate) fn stop_agent(app: &AppHandle, name: &str) {
    if let Err(e) = kill(&label(app, name)) {
        eprintln!("could not stop the {name}: {e}");
    }
}

pub(crate) fn label(app: &AppHandle, name: &str) -> String {
    // Its own label, so the dev agent can't replace the installed app's worker
    let suffix = if tauri::is_dev() { "-dev" } else { "" };
    format!("{}.{name}{suffix}", app.config().identifier)
}

fn plist_path(app: &AppHandle, name: &str) -> Result<PathBuf, Box<dyn Error>> {
    let agents = app.path().home_dir()?.join("Library/LaunchAgents");
    Ok(agents.join(format!("{}.plist", label(app, name))))
}

/// The packaged backend for this version, which the agent runs.
fn binary_path(app: &AppHandle) -> Result<PathBuf, Box<dyn Error>> {
    let name = format!("{}{}", utils::BINARY, env::consts::EXE_SUFFIX);
    Ok(app
        .path()
        .app_data_dir()?
        .join("backend")
        .join(VERSION)
        .join(name))
}

/// Whether the agent runs this app's backend. Never in development, since the checkout
/// may have changed.
pub(crate) fn is_current(app: &AppHandle, name: &str) -> Result<bool, Box<dyn Error>> {
    if tauri::is_dev() {
        return Ok(false);
    }
    if VERSION.is_empty() {
        return Err("the app was built without the backend".into());
    }
    let binary = binary_path(app)?;
    let Ok(plist) = Value::from_file(plist_path(app, name)?) else {
        return Ok(false);
    };
    let program = plist
        .as_dictionary()
        .and_then(|plist| plist.get("ProgramArguments"))
        .and_then(Value::as_array)
        // The binary first, which is the same for both agents, then its command
        .and_then(|args| args.get(1))
        .and_then(Value::as_string);
    Ok(binary.exists() && program.is_some_and(|program| program == name))
}

/// Removes it, and waits for it to stop. Its SIGTERM handler saves the run in progress as
/// interrupted and stops it. The next worker stops its VM and continues it.
pub(crate) fn kill(label: &str) -> Result<(), Box<dyn Error>> {
    let pid = job_pid(label);
    // Resolve the group before launchd removes the job and stops its leader: in
    // development that's `uv run`, and the backend it starts is the process to signal.
    let target = pid.map(utils::process_target);
    // Removing the job first stops launchd from starting it again
    let uninstalled = LaunchdServiceManager::user().uninstall(ServiceUninstallCtx {
        label: label.parse::<ServiceLabel>()?,
    });
    // Even if launchd couldn't remove it, stop what it runs, so quitting doesn't leave a
    // worker behind.
    if let Some(target) = target {
        utils::terminate(target, KILL_TIMEOUT);
    }
    uninstalled?;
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
    fs::copy(bundled_binary()?, &temp)?;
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

fn bundled_binary() -> io::Result<PathBuf> {
    let name = format!("{}{}", utils::BINARY, env::consts::EXE_SUFFIX);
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
    // A source build has no version, whatever a packaging build left in binaries/VERSION
    if !tauri::is_dev() {
        env.insert("CAPRI_VERSION".into(), VERSION.into());
    }
    for name in ["CAPRI_ENV_FILE", "CAPRI_GO_DATABASE_PATH"] {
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
