use std::{
    fs::{self, File},
    io::{self, BufRead, BufReader, IsTerminal, Write},
    path::Path,
    thread,
    time::Duration,
};

const POLL_INTERVAL: Duration = Duration::from_millis(200);
/// ANSI codes: cyan, yellow, magenta, blue, green. "api" gets green and "worker" yellow.
const COLORS: [u8; 5] = [36, 33, 35, 34, 32];

pub fn create(dir: &Path, file_name: &str) -> io::Result<File> {
    let path = dir.join(format!("{file_name}.log"));
    if path.exists() {
        fs::rename(&path, dir.join(format!("{file_name}.old.log")))?;
    }
    let log_file = File::create(&path)?;
    if tauri::is_dev() {
        let reader = File::open(path)?;
        let prefix = prefix(file_name);

        thread::spawn(move || copy_to_stdout(reader, &prefix));
    }

    Ok(log_file)
}

/// `[name] `, colored if the output is a terminal. The same name always gets the same
/// color.
fn prefix(name: &str) -> String {
    if !io::stdout().is_terminal() {
        return format!("[{name}] ");
    }
    let sum: usize = name.bytes().map(usize::from).sum();
    let color = COLORS[sum % COLORS.len()];
    format!("\x1b[{color}m[{name}]\x1b[0m ")
}

fn copy_to_stdout(log: File, prefix: &str) -> io::Result<()> {
    let mut reader = BufReader::new(log);
    let mut line = Vec::new();
    loop {
        reader.read_until(b'\n', &mut line)?;
        // At the end of the file, the line may be only partly written
        if !line.ends_with(b"\n") {
            thread::sleep(POLL_INTERVAL);
            continue;
        }
        let mut stdout = io::stdout().lock();
        stdout.write_all(prefix.as_bytes())?;
        stdout.write_all(&line)?;
        stdout.flush()?;
        line.clear();
    }
}
