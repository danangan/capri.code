//! Shared by the sidecars. They stop on SIGTERM.

use std::{
    env,
    error::Error,
    fs, io,
    os::unix::process::CommandExt,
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

/// The bundled backend's name, without the target triple.
pub const BINARY: &str = "capri-backend";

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
    // Its own process group, so `stop` reaches its children too
    command.stdin(Stdio::null()).process_group(0);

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

/// Keeps `run_command` from starting the command again, sends it SIGTERM and waits for it
/// to exit. Sends SIGKILL to its process group after `timeout`.
pub fn stop(pid: &Mutex<Option<u32>>, stopped: &AtomicBool, timeout: Duration) {
    let pid = {
        let pid = pid.lock().unwrap();
        stopped.store(true, Ordering::SeqCst);
        *pid
    };
    let Some(pid) = pid else { return };
    let pid = pid as i32;
    // In development, `uv run` is the leader, so the whole group gets SIGTERM. The built
    // backend gets it alone, so commands it runs can finish shutting down.
    let target = if tauri::is_dev() { -pid } else { pid };
    signal(target, libc::SIGTERM);
    if !wait_for(target, timeout) {
        signal(-pid, libc::SIGKILL);
    }
}

/// Sends SIGTERM to a process, or a process group if `target` is negative, and waits for
/// it to exit. SIGKILLs what's left after `timeout`. launchd gives a job its own process
/// group, whose leader is `uv run` in development, or PyInstaller's launcher when built.
/// The whole group gets it, so the backend can save the run in progress.
pub fn terminate(target: i32, timeout: Duration) {
    signal(target, libc::SIGTERM);
    if !wait_for(target, timeout) {
        signal(target, libc::SIGKILL);
    }
}

/// What to signal for a launchd job: its process group if it leads one, so the backend
/// `uv run` or PyInstaller's launcher starts gets the signal too. Otherwise its pid alone, since its group may
/// belong to another process. Call it while the job's leader is alive, since the group is
/// looked up from it.
pub fn process_target(pid: u32) -> i32 {
    let pid = pid as i32;
    // SAFETY: getpgid only takes a pid
    if unsafe { libc::getpgid(pid) } == pid {
        -pid
    } else {
        pid
    }
}

/// Waits for the process, or process group if `pid` is negative, to exit. Returns whether
/// it did within `timeout`.
fn wait_for(pid: i32, timeout: Duration) -> bool {
    let deadline = Instant::now() + timeout;
    while signal(pid, 0) {
        if Instant::now() >= deadline {
            return false;
        }
        thread::sleep(Duration::from_millis(50));
    }
    true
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

/// Runs the backend with `args`: from source with `uv run` in development, or the
/// backend bundled with the built app.
pub fn backend_command(app: &AppHandle, args: &[&str]) -> Result<Command, Box<dyn Error>> {
    let mut command = if tauri::is_dev() {
        dev_backend_command()
    } else {
        let config_dir = app.path().app_config_dir()?;
        fs::create_dir_all(&config_dir)?;
        let mut command = Command::new(binary_path()?);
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
    command.args(args).env("CAPRI_DATA_DIR", data_dir(app)?);
    // A source build has no version, whatever a packaging build left in binaries/VERSION
    if tauri::is_dev() {
        command.env_remove("CAPRI_VERSION");
    } else {
        command.env("CAPRI_VERSION", BACKEND_VERSION);
    }
    Ok(command)
}

/// `uv run`'s arguments for the backend's entry point, before the backend's own.
pub const DEV_BACKEND_ARGS: [&str; 4] = ["run", "python", "-m", "capri.main"];

/// Runs the backend from the checkout in development.
fn dev_backend_command() -> Command {
    let mut command = Command::new("uv");
    command
        .args(DEV_BACKEND_ARGS)
        .current_dir(concat!(env!("CARGO_MANIFEST_DIR"), "/../../backend"))
        .env("PYTHONUNBUFFERED", "1");
    command
}

/// The backend that's bundled with the built app.
fn binary_path() -> io::Result<PathBuf> {
    let name = format!("{BINARY}{}", env::consts::EXE_SUFFIX);
    Ok(tauri::utils::platform::current_exe()?.with_file_name(name))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// As in development: the shell stands in for `uv run`, and its child for the backend,
    /// which takes a moment to shut down.
    #[test]
    fn stop_waits_for_the_process_group() {
        let dir = env::temp_dir().join(format!("stop-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let done = dir.join("done");
        let _ = fs::remove_file(&done);
        let mut command = Command::new("sh");
        command
            .args([
                "-c",
                r#"sh -c 'trap "sleep 0.3; touch \"$0\"; exit 0" TERM; while :; do sleep 0.05; done' "$0"; wait"#,
            ])
            .arg(&done);

        let pid: Arc<Mutex<Option<u32>>> = Arc::default();
        let stopped = Arc::new(AtomicBool::new(false));
        let handle = run_command(
            "test",
            command,
            pid.clone(),
            stopped.clone(),
            1,
            Duration::from_millis(1),
        );
        let deadline = Instant::now() + Duration::from_secs(5);
        let leader = loop {
            if let Some(pid) = *pid.lock().unwrap() {
                break pid as i32;
            }
            assert!(Instant::now() < deadline, "it didn't start");
            thread::sleep(Duration::from_millis(10));
        };
        thread::sleep(Duration::from_millis(200));

        stop(&pid, &stopped, Duration::from_secs(5));
        assert!(done.exists(), "stop returned before the child finished");
        assert!(!signal(-leader, 0), "the process group is still running");
        handle.join().unwrap();
    }

    /// The leader catches SIGTERM and doesn't pass it on, like a launcher. Only signaling
    /// its group reaches the child, so the child must die before the leader is killed.
    #[test]
    fn terminate_reaches_a_child_through_its_group() {
        let dir = env::temp_dir().join(format!("terminate-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let child_pid_file = dir.join("child.pid");
        let _ = fs::remove_file(&child_pid_file);
        let mut command = Command::new("sh");
        let script = format!(
            r#"trap ":" TERM; sleep 300 & echo $! > "{}"; wait"#,
            child_pid_file.display()
        );
        command.args(["-c", &script]).process_group(0);
        let mut child = command.spawn().unwrap();
        let leader = child.id() as i32;
        let deadline = Instant::now() + Duration::from_secs(5);
        let child_pid: i32 = loop {
            if let Ok(pid) = fs::read_to_string(&child_pid_file) {
                if let Ok(pid) = pid.trim().parse() {
                    break pid;
                }
            }
            assert!(Instant::now() < deadline, "the child didn't start");
            thread::sleep(Duration::from_millis(10));
        };

        let target = process_target(child.id());
        let waiter = thread::spawn(move || terminate(target, Duration::from_secs(2)));
        thread::sleep(Duration::from_millis(300));
        assert!(!signal(child_pid, 0), "the child didn't get SIGTERM");
        assert!(signal(leader, 0), "the leader didn't survive SIGTERM");
        waiter.join().unwrap();
        assert!(!signal(-leader, 0), "the process group is still running");
        let _ = child.wait();
    }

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
    fn supervise_does_not_start_after_stop() {
        let pid = Arc::default();
        let stopped = Arc::new(AtomicBool::new(false));
        stop(&pid, &stopped, Duration::from_secs(1));
        let command = Command::new("true");
        run_command("test", command, pid, stopped, 3, Duration::from_millis(1))
            .join()
            .unwrap();
    }
}
