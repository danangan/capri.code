//! Shared by the sidecars. They stop on SIGTERM, each in its own way. PyInstaller's and
//! uv's launcher pass it on to their child.

use std::{
    env,
    error::Error,
    fs, io,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

use tauri::{AppHandle, Manager};

use crate::logs;

/// A run this long resets the count of failures.
const RAN_LONG_ENOUGH: Duration = Duration::from_secs(60);

/// The app's version from package.json, set by build.rs. Empty if the backend hasn't been
/// packaged, such as in development.
pub const BACKEND_VERSION: &str = env!("BACKEND_VERSION");

/// Which backend to run. The app picks it with the CAPRI_BACKEND environment variable
/// ("go" or "python"), or else a `backend` file in the data folder. Go is the default.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Backend {
    Python,
    Go,
}

impl Backend {
    fn parse(value: &str) -> Option<Self> {
        match value.trim().to_lowercase().as_str() {
            "go" | "golang" => Some(Self::Go),
            "python" | "py" => Some(Self::Python),
            _ => None,
        }
    }

    /// The packaged binary's name, without the target triple or `.exe`.
    pub fn binary_stem(self) -> &'static str {
        match self {
            Self::Python => "capri-backend",
            Self::Go => "capri-backend-go",
        }
    }
}

/// The backend the app was configured to run. `CAPRI_BACKEND` wins, then the `backend`
/// file in the data folder (for people who can't set the app's environment).
pub fn backend(app: &AppHandle) -> Backend {
    let from_env = env::var("CAPRI_BACKEND").ok();
    let from_env_file = backend_env_file(app).and_then(|path| env_value(&path, "CAPRI_BACKEND"));
    let from_file = data_dir(app)
        .ok()
        .and_then(|dir| fs::read_to_string(dir.join("backend")).ok());
    choose(
        from_env.as_deref(),
        from_env_file.as_deref(),
        from_file.as_deref(),
    )
}

/// The app's `.env`, which can also set `CAPRI_BACKEND`. It's the same file the backends
/// read (`CAPRI_ENV_FILE` in the built app).
fn backend_env_file(app: &AppHandle) -> Option<PathBuf> {
    if let Some(path) = env::var_os("CAPRI_ENV_FILE") {
        return Some(PathBuf::from(path));
    }
    if tauri::is_dev() {
        return Some(PathBuf::from(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../backend/.env"
        )));
    }
    app.path().app_config_dir().ok().map(|dir| dir.join(".env"))
}

/// Reads one KEY=value line, ignoring `export`, comments and quotes.
fn env_value(path: &Path, name: &str) -> Option<String> {
    let text = fs::read_to_string(path).ok()?;
    for line in text.lines() {
        let line = line.trim();
        if line.starts_with('#') {
            continue;
        }
        let line = line.strip_prefix("export ").unwrap_or(line);
        if let Some((key, value)) = line.split_once('=') {
            if key.trim() == name {
                let value = value.trim().trim_matches(|c| c == '"' || c == '\'');
                return Some(value.to_owned());
            }
        }
    }
    None
}

/// The environment wins over the `.env` and backend file, in that order. A missing or
/// unknown value falls through, and everything falls back to Go.
fn choose(from_env: Option<&str>, from_env_file: Option<&str>, from_file: Option<&str>) -> Backend {
    from_env
        .and_then(Backend::parse)
        .or_else(|| from_env_file.and_then(Backend::parse))
        .or_else(|| from_file.and_then(Backend::parse))
        .unwrap_or(Backend::Go)
}

/// Sends the command's output to `<name>.log` in `log_dir`.
pub fn log_to_file(log_dir: &Path, name: &str, command: &mut Command) -> io::Result<()> {
    fs::create_dir_all(log_dir)?;
    let log = logs::create(log_dir, name)?;
    command.stdout(log.try_clone()?).stderr(log);
    Ok(())
}

/// Runs the command in a thread until `stop`. If it exits, starts it again after
/// `initial_delay`, doubling the delay each time it fails again, and gives up after
/// `max_attempts` failures in a row.
pub fn run_command(
    name: &'static str,
    mut command: Command,
    pid: Arc<Mutex<Option<u32>>>,
    stopped: Arc<AtomicBool>,
    max_attempts: u32,
    initial_delay: Duration,
) -> JoinHandle<()> {
    command.stdin(Stdio::null());

    thread::spawn(move || {
        let mut failures = 0;
        loop {
            let started = Instant::now();
            let child = {
                // Held while spawning, so `stop` can't miss a new process
                let mut held_pid = pid.lock().unwrap();
                if stopped.load(Ordering::SeqCst) {
                    return;
                }
                command
                    .spawn()
                    .inspect(|child| *held_pid = Some(child.id()))
            };
            let result = child.and_then(|mut child| child.wait());
            // Its pid may be reused once it has exited
            pid.lock().unwrap().take();
            if stopped.load(Ordering::SeqCst) {
                return;
            }
            match result {
                Ok(status) => eprintln!("{name} stopped ({status})"),
                Err(e) => eprintln!("could not run {name}: {e}"),
            }

            // Otherwise, occasional crashes would add up to `max_attempts`
            if started.elapsed() >= RAN_LONG_ENOUGH {
                failures = 0;
            }

            failures += 1;

            if failures >= max_attempts {
                eprintln!("{name} failed {failures} times in a row, not restarting it");
                return;
            }

            let delay = initial_delay.saturating_mul(2u32.saturating_pow(failures - 1));
            eprintln!("restarting {name} in {delay:?}");
            thread::sleep(delay);
        }
    })
}

/// Sends SIGTERM to the command `run_command` runs, and keeps it from starting it again.
pub fn stop(pid: &Mutex<Option<u32>>, stopped: &AtomicBool) {
    let pid = pid.lock().unwrap();
    stopped.store(true, Ordering::SeqCst);
    if let Some(pid) = *pid {
        signal(pid as i32, libc::SIGTERM);
    }
}

/// Sends SIGTERM to a process that isn't a child of the app, and SIGKILL to its process
/// group if it's still running after `timeout`.
pub fn terminate(pid: u32, timeout: Duration) {
    let pid = pid as i32;
    signal(pid, libc::SIGTERM);
    let deadline = Instant::now() + timeout;
    while signal(pid, 0) {
        if Instant::now() >= deadline {
            signal(-pid, libc::SIGKILL);
            return;
        }
        thread::sleep(Duration::from_millis(50));
    }
}

/// Sends `signal` to `pid`, or to a process group if it's negative. Returns whether the
/// process exists.
fn signal(pid: i32, signal: i32) -> bool {
    // SAFETY: kill() only takes integers
    unsafe { libc::kill(pid, signal) == 0 }
}

/// Where the backend keeps its data: ~/.capri-dev in development, so it never touches
/// the installed app's ~/.capri. Logs go in its `logs` folder.
pub fn data_dir(app: &AppHandle) -> Result<PathBuf, Box<dyn Error>> {
    let name = if tauri::is_dev() {
        ".capri-dev"
    } else {
        ".capri"
    };
    Ok(app.path().home_dir()?.join(name))
}

/// Runs `main.py` or the Go backend with `args`: from source with uv or go in
/// development, or the backend bundled with the built app.
pub fn backend_command(app: &AppHandle, args: &[&str]) -> Result<Command, Box<dyn Error>> {
    let selected = backend(app);
    let mut command = if tauri::is_dev() {
        dev_backend_command(selected)
    } else {
        let config_dir = app.path().app_config_dir()?;
        fs::create_dir_all(&config_dir)?;
        let mut command = Command::new(binary_path(app)?);
        // Apps opened from Finder don't get the shell's PATH, which is needed to find
        // limactl
        let path = env::var("PATH").unwrap_or_default();
        command
            .current_dir(&config_dir)
            .env("PATH", format!("{path}:/opt/homebrew/bin:/usr/local/bin"));
        if env::var_os("CAPRI_ENV_FILE").is_none() {
            command.env("CAPRI_ENV_FILE", config_dir.join(".env"));
        }
        command
    };
    command
        .args(args)
        .env("PYTHONUNBUFFERED", "1")
        .env("CAPRI_VERSION", BACKEND_VERSION)
        .env("CAPRI_DATA_DIR", data_dir(app)?);
    Ok(command)
}

/// Runs the backend from the checkout in development.
fn dev_backend_command(selected: Backend) -> Command {
    match selected {
        Backend::Python => {
            let mut command = Command::new("uv");
            command
                .args(["run", "python", "-m", "capri.main"])
                .current_dir(concat!(env!("CARGO_MANIFEST_DIR"), "/../../backend"));
            command
        }
        Backend::Go => {
            let mut command = Command::new("go");
            command
                .args(["run", "./cmd/capri"])
                // The Go backend reads CAPRI_VERSION, since `go run` has no VERSION file
                .current_dir(concat!(env!("CARGO_MANIFEST_DIR"), "/../../backend-go"));
            command
        }
    }
}

/// The backend that's bundled with the built app.
fn binary_path(app: &AppHandle) -> io::Result<PathBuf> {
    let name = format!("{}{}", backend(app).binary_stem(), env::consts::EXE_SUFFIX);
    Ok(tauri::utils::platform::current_exe()?.with_file_name(name))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn supervise_backs_off_and_gives_up() {
        let dir = env::temp_dir().join(format!("supervise-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let runs = dir.join("runs");
        let _ = fs::remove_file(&runs);
        let mut command = Command::new("sh");
        command
            .args(["-c", "date +%s%N >> \"$0\"; exit 1"])
            .arg(&runs);

        let started = Instant::now();
        let pid = Arc::default();
        let stopped = Arc::default();
        run_command("test", command, pid, stopped, 3, Duration::from_millis(100))
            .join()
            .unwrap();

        assert_eq!(fs::read_to_string(&runs).unwrap().lines().count(), 3);
        // Waits 100 ms, then 200 ms
        let elapsed = started.elapsed();
        assert!(elapsed >= Duration::from_millis(300), "{elapsed:?}");
        assert!(elapsed < Duration::from_secs(2), "{elapsed:?}");
    }

    #[test]
    fn parses_the_backend_choice() {
        assert_eq!(Backend::parse("go"), Some(Backend::Go));
        assert_eq!(Backend::parse(" GO\n"), Some(Backend::Go));
        assert_eq!(Backend::parse("golang"), Some(Backend::Go));
        assert_eq!(Backend::parse("python"), Some(Backend::Python));
        assert_eq!(Backend::parse("py"), Some(Backend::Python));
        assert_eq!(Backend::parse("ruby"), None);
        assert_eq!(Backend::Go.binary_stem(), "capri-backend-go");
        assert_eq!(Backend::Python.binary_stem(), "capri-backend");
        assert_eq!(choose(Some("go"), None, Some("python")), Backend::Go);
        assert_eq!(choose(Some("python"), Some("go"), None), Backend::Python);
        assert_eq!(choose(None, Some("go"), Some("python")), Backend::Go);
        assert_eq!(choose(None, None, Some("go")), Backend::Go);
        assert_eq!(choose(Some("nonsense"), Some("go"), None), Backend::Go);
        assert_eq!(choose(None, Some("nonsense"), None), Backend::Go);
        assert_eq!(choose(None, None, None), Backend::Go);
        assert_eq!(choose(None, None, Some("python")), Backend::Python);
    }

    #[test]
    fn reads_the_backend_from_an_env_file() {
        let dir = env::temp_dir().join(format!("capri-backend-env-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join(".env");
        fs::write(&path, "# settings\nexport CAPRI_BACKEND = \"go\"\n").unwrap();
        assert_eq!(env_value(&path, "CAPRI_BACKEND").as_deref(), Some("go"));
        assert_eq!(env_value(&path, "OTHER"), None);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn runs_the_selected_backend_from_the_checkout() {
        let python = dev_backend_command(Backend::Python);
        assert_eq!(python.get_program(), "uv");
        assert!(python
            .get_args()
            .any(|arg| arg == "-m" || arg == "capri.main"));
        assert!(python.get_current_dir().unwrap().ends_with("backend"));

        let go = dev_backend_command(Backend::Go);
        assert_eq!(go.get_program(), "go");
        assert!(go.get_args().any(|arg| arg == "./cmd/capri"));
        assert!(go.get_current_dir().unwrap().ends_with("backend-go"));
    }

    #[test]
    fn supervise_does_not_start_after_stop() {
        let pid = Arc::default();
        let stopped = Arc::new(AtomicBool::new(false));
        stop(&pid, &stopped);
        let command = Command::new("true");
        run_command("test", command, pid, stopped, 3, Duration::from_millis(1))
            .join()
            .unwrap();
    }
}
