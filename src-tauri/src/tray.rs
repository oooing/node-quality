use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Manager, WindowEvent, Wry,
};
use windows_sys::Win32::{
    Foundation::HWND,
    UI::{
        Controls::{
            TaskDialogIndirect, TASKDIALOGCONFIG, TASKDIALOG_BUTTON, TDCBF_CANCEL_BUTTON,
            TDF_ALLOW_DIALOG_CANCELLATION, TDF_POSITION_RELATIVE_TO_WINDOW, TDF_USE_COMMAND_LINKS,
        },
        WindowsAndMessaging::{MessageBoxW, IDNO, IDYES, MB_ICONWARNING, MB_OK, MB_YESNOCANCEL},
    },
};

const HIDE: i32 = 101;
const EXIT: i32 = 102;

struct CloseMode {
    preference: PathBuf,
    direct: CheckMenuItem<Wry>,
    prompting: AtomicBool,
}

fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}

fn warning(parent: HWND, message: &str) {
    unsafe {
        MessageBoxW(
            parent,
            wide(message).as_ptr(),
            wide("云鉴").as_ptr(),
            MB_OK | MB_ICONWARNING,
        );
    }
}

impl CloseMode {
    fn save(&self, direct: bool) {
        // The Python service owns settings.json. Never race it for that file.
        if std::fs::write(&self.preference, if direct { "tray" } else { "ask" }).is_ok() {
            let _ = self.direct.set_checked(direct);
        } else {
            let _ = self.direct.set_checked(!direct);
            warning(
                std::ptr::null_mut(),
                "未能保存关闭偏好，请检查数据目录权限。",
            );
        }
    }
}

fn ask(parent: HWND) -> (i32, bool) {
    let title = wide("云鉴");
    let question = wide("关闭窗口后，继续监控吗？");
    let hide = wide("最小化到托盘\n在后台运行。右键托盘图标可退出云鉴。");
    let exit = wide("退出云鉴\n停止监控和检测，保留历史记录。");
    let remember = wide("下次关闭时直接收进托盘");
    let buttons = [
        TASKDIALOG_BUTTON {
            nButtonID: HIDE,
            pszButtonText: hide.as_ptr(),
        },
        TASKDIALOG_BUTTON {
            nButtonID: EXIT,
            pszButtonText: exit.as_ptr(),
        },
    ];
    let config = TASKDIALOGCONFIG {
        cbSize: std::mem::size_of::<TASKDIALOGCONFIG>() as u32,
        hwndParent: parent,
        dwFlags: TDF_ALLOW_DIALOG_CANCELLATION
            | TDF_POSITION_RELATIVE_TO_WINDOW
            | TDF_USE_COMMAND_LINKS,
        dwCommonButtons: TDCBF_CANCEL_BUTTON,
        pszWindowTitle: title.as_ptr(),
        pszMainInstruction: question.as_ptr(),
        pszVerificationText: remember.as_ptr(),
        pButtons: buttons.as_ptr(),
        cButtons: buttons.len() as u32,
        nDefaultButton: HIDE,
        ..Default::default()
    };
    let (mut action, mut checked) = (0, 0);
    // The buffers and button array live until the modal call returns.
    let result =
        unsafe { TaskDialogIndirect(&config, &mut action, std::ptr::null_mut(), &mut checked) };
    if result < 0 {
        let fallback = wide("最小化到托盘吗？\n选择“否”将退出云鉴，选择“取消”返回窗口。");
        action =
            match unsafe { MessageBoxW(parent, fallback.as_ptr(), title.as_ptr(), MB_YESNOCANCEL) }
            {
                IDYES => HIDE,
                IDNO => EXIT,
                _ => 0,
            };
    }
    (action, checked != 0)
}

pub fn restore(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

pub fn install(app: &tauri::App, preference: PathBuf) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "打开云鉴", true, None::<&str>)?;
    let direct = CheckMenuItem::with_id(
        app,
        "close-mode",
        "关闭时直接收进托盘",
        true,
        std::fs::read_to_string(&preference).as_deref().ok() == Some("tray"),
        None::<&str>,
    )?;
    let separator = PredefinedMenuItem::separator(app)?;
    let quit = MenuItem::with_id(app, "quit", "退出云鉴", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &direct, &separator, &quit])?;
    let icon = app
        .default_window_icon()
        .ok_or_else(|| std::io::Error::other("缺少云鉴图标"))?;
    TrayIconBuilder::with_id("yunjian")
        .icon(icon.clone())
        .tooltip("云鉴 · 左键打开，右键退出")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => restore(app),
            "close-mode" => {
                if let Some(mode) = app.try_state::<CloseMode>() {
                    if let Ok(checked) = mode.direct.is_checked() {
                        mode.save(checked);
                    }
                }
            }
            "quit" => app.exit(0),
            _ => (),
        })
        .on_tray_icon_event(|tray, event| {
            if matches!(
                event,
                TrayIconEvent::Click {
                    button: MouseButton::Left,
                    button_state: MouseButtonState::Up,
                    ..
                }
            ) {
                restore(tray.app_handle());
            }
        })
        .build(app)?;
    app.manage(CloseMode {
        preference,
        direct,
        prompting: AtomicBool::new(false),
    });
    Ok(())
}

pub fn handle_close(window: &tauri::Window, event: &WindowEvent) {
    let WindowEvent::CloseRequested { api, .. } = event else {
        return;
    };
    if window.label() != "main" {
        return;
    }
    // Leave normal window close behavior intact if there is no usable tray.
    let Some(mode) = window.try_state::<CloseMode>() else {
        return;
    };
    api.prevent_close();
    if mode.prompting.swap(true, Ordering::AcqRel) {
        return;
    }
    let parent = window.hwnd().map(|h| h.0).unwrap_or(std::ptr::null_mut());
    let (action, remember) = if mode.direct.is_checked().unwrap_or(false) {
        (HIDE, false)
    } else {
        ask(parent)
    };
    if action == HIDE {
        if window.hide().is_err() {
            warning(parent, "未能收进托盘，云鉴窗口已保留。");
        } else if remember {
            mode.save(true);
        }
    } else if action == EXIT {
        window.app_handle().exit(0);
    }
    mode.prompting.store(false, Ordering::Release);
}
