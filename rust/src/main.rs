//! フィクスチャ適合ランナー（`prompt_extract conformance [dir] [-v]`）。

use std::path::PathBuf;
use std::process::ExitCode;

use prompt_extract::conformance;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.first().map(String::as_str) != Some("conformance") {
        eprintln!("usage: prompt_extract conformance [fixtures_dir] [-v]");
        return ExitCode::from(2);
    }
    let dir = args
        .iter()
        .skip(1)
        .find(|arg| !arg.starts_with('-'))
        .map(PathBuf::from)
        .unwrap_or_else(conformance::default_dir);
    let (total, failures) = conformance::run(&dir);
    let version = conformance::semantics_version();
    if total == 0 {
        println!("NG   semantics_version={version}: {}", failures.join("\n"));
        return ExitCode::FAILURE;
    }
    if failures.is_empty() {
        println!("OK   {total}/{total} fixtures passed (semantics_version={version})");
        ExitCode::SUCCESS
    } else {
        println!("NG   {}/{total} fixture(s) failed (semantics_version={version})", failures.len());
        for failure in &failures {
            println!("{failure}");
        }
        ExitCode::FAILURE
    }
}
