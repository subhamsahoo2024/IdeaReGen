use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::{Arc, Mutex};
use tauri::Manager;

pub struct BackendState {
    pub child: Arc<Mutex<Option<Child>>>,
}

fn sidecar_candidate_names() -> Vec<&'static str> {
    if cfg!(target_os = "windows") {
        vec![
            "backend-sidecar.exe",
            "backend-sidecar-x86_64-pc-windows-msvc.exe",
            "backend-sidecar-aarch64-pc-windows-msvc.exe",
        ]
    } else if cfg!(target_os = "macos") {
        vec![
            "backend-sidecar",
            "backend-sidecar-aarch64-apple-darwin",
            "backend-sidecar-x86_64-apple-darwin",
        ]
    } else {
        vec![
            "backend-sidecar",
            "backend-sidecar-x86_64-unknown-linux-gnu",
            "backend-sidecar-aarch64-unknown-linux-gnu",
        ]
    }
}

fn find_sidecar_binary(app_handle: &tauri::AppHandle) -> Option<PathBuf> {
    let mut search_dirs: Vec<PathBuf> = Vec::new();
    if let Ok(exe_path) = std::env::current_exe() {
        if let Some(exe_dir) = exe_path.parent() {
            search_dirs.push(exe_dir.to_path_buf());
        }
    }
    if let Ok(res_dir) = app_handle.path().resource_dir() {
        search_dirs.push(res_dir.join("binaries"));
        search_dirs.push(res_dir);
    }

    let names = sidecar_candidate_names();
    for dir in &search_dirs {
        for name in &names {
            let candidate = dir.join(name);
            if candidate.exists()
                && candidate.metadata().map(|m| m.len() > 1024).unwrap_or(false)
            {
                return Some(candidate);
            }
        }
    }
    None
}

#[tauri::command]
fn greet(name: &str) -> String {
    format!("Hello, {}! You've been greeted from Rust!", name)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let backend_child: Arc<Mutex<Option<Child>>> = Arc::new(Mutex::new(None));
    let proc_for_exit = Arc::clone(&backend_child);

    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .manage(BackendState {
            child: Arc::clone(&backend_child),
        })
        .setup(move |app| {
            let app_handle = app.handle().clone();
            let proc_clone = Arc::clone(&backend_child);

            tauri::async_runtime::spawn(async move {
                if let Some(candidate) = find_sidecar_binary(&app_handle) {
                    if let Ok(child) = Command::new(candidate).spawn() {
                        if let Ok(mut lock) = proc_clone.lock() {
                            *lock = Some(child);
                        }
                    }
                }
            });

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![greet])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(move |_app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                if let Ok(mut lock) = proc_for_exit.lock() {
                    if let Some(mut child) = lock.take() {
                        let _ = child.kill();
                    }
                }
            }
        });
}
