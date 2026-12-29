mod editor;
mod logo;
mod panic;

use std::io::{self, BufWriter, Write};
use std::path::PathBuf;
use std::process::{Command, ExitCode};

use iced::futures::executor::{ThreadPool, block_on};
use nativefy_engine::ENGINE_ARGUMENT;
use nativefy_platform::{Launch, Start};
use nativefy_settings::Dirs;

use editor::{Editor, Message};

/// Runs file work and waits. One pool thread per processor core would only
/// cost memory. Two let a report arrive while a slow disk saves.
struct Threads(ThreadPool);

impl iced::Executor for Threads {
    fn new() -> io::Result<Self> {
        ThreadPool::builder().pool_size(2).create().map(Self)
    }

    fn spawn(&self, future: impl Future<Output = ()> + Send + 'static) {
        self.0.spawn_ok(future);
    }

    fn block_on<T>(&self, future: impl Future<Output = T>) -> T {
        block_on(future)
    }
}

/// This program again, as the analyzer. The link stays valid when a package
/// upgrade replaces the file. The child needs no environment.
fn engine() -> Command {
    let mut command = Command::new("/proc/self/exe");
    command.arg(ENGINE_ARGUMENT).env_clear().current_dir("/");
    command
}

fn main() -> ExitCode {
    // First, so that no panic can print text.
    panic::install();
    if std::env::args_os()
        .nth(1)
        .is_some_and(|a| a == ENGINE_ARGUMENT)
    {
        let output = BufWriter::new(io::stdout().lock());
        return match nativefy_engine::serve(io::stdin().lock(), output) {
            Ok(()) => ExitCode::SUCCESS,
            Err(_) => ExitCode::FAILURE,
        };
    }
    let Err(error) = run() else {
        return ExitCode::SUCCESS;
    };
    // The error bodies come from the system and are not printed.
    let part = match error {
        iced::Error::ExecutorCreationFailed(_) => "executor",
        iced::Error::WindowCreationFailed(_) => "window",
        iced::Error::GraphicsCreationFailed(_) => "graphics",
    };
    let _ = writeln!(io::stderr(), "nativefy: could not start the {part}");
    ExitCode::FAILURE
}

/// There is one window at most.
fn view(editor: &Editor, _window: iced::window::Id) -> iced::Element<'_, Message> {
    editor.view()
}

fn run() -> iced::Result {
    let open = std::env::args_os()
        .nth(1)
        .filter(|path| !path.is_empty())
        .map(PathBuf::from);
    let launch = Launch {
        open: open.clone(),
        activation_token: std::env::var("XDG_ACTIVATION_TOKEN").ok(),
        bus_address: None,
    };
    let Start::Run(platform, events) = nativefy_platform::start(launch) else {
        // The running window took the request.
        return Ok(());
    };
    iced::daemon(
        move || {
            let (mut editor, task) = Editor::launch(Dirs::from_env(), open.clone());
            let reports = editor.start_analysis(Some(engine));
            let window = editor.open_window();
            editor.connect(platform.clone());
            let desktop = iced::Task::stream(events.clone()).map(Message::Desktop);
            (editor, iced::Task::batch([window, task, reports, desktop]))
        },
        Editor::update,
        view,
    )
    .title(|editor: &Editor, _window| editor.title())
    // `None` follows the system light or dark preference.
    .theme(|editor: &Editor, _window| editor.theme())
    .scale_factor(|editor: &Editor, _window| editor.scale())
    .subscription(Editor::subscription)
    .executor::<Threads>()
    .run()
}
