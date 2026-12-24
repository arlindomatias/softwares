//! Files dropped on the Control Panel under Wayland. winit 0.30 reports them only
//! on X11, so this listens on winit's connection with its own event queue. It also
//! brings the panel forward, which winit cannot do there.

use std::ffi::{OsString, c_void};
use std::io::{PipeReader, PipeWriter, Read, Write};
use std::os::fd::AsFd;
use std::os::unix::ffi::OsStringExt;
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread::{self, JoinHandle};

use eframe::CreationContext;
use eframe::egui::Context;
use eframe::wgpu::rwh::{HasDisplayHandle, HasWindowHandle, RawDisplayHandle, RawWindowHandle};
use rustix::event::{PollFd, PollFlags, poll};
use wayland_backend::client::{Backend, ObjectId};
use wayland_client::globals::{GlobalListContents, registry_queue_init};
use wayland_client::protocol::wl_data_device::{self, WlDataDevice};
use wayland_client::protocol::wl_data_device_manager::{DndAction, WlDataDeviceManager};
use wayland_client::protocol::wl_data_offer::{self, WlDataOffer};
use wayland_client::protocol::wl_registry::{self, WlRegistry};
use wayland_client::protocol::wl_seat::{self, WlSeat};
use wayland_client::protocol::wl_surface::WlSurface;
use wayland_client::{
    Connection, Dispatch, EventQueue, Proxy, QueueHandle, delegate_noop, event_created_child,
};

use wayland_protocols::xdg::activation::v1::client::xdg_activation_v1::XdgActivationV1;

use crate::state::Shared;

const FILES: &str = "text/uri-list";
/// The most bytes read from the program that the files come from.
const MAX_LIST: u64 = 1024 * 1024;

pub struct WaylandDrops {
    orders: Orders,
    thread: Option<JoinHandle<()>>,
}

struct Orders {
    /// An activation token for the panel, or `None` to end the thread.
    sender: Sender<Option<String>>,
    /// One byte for each order wakes the thread.
    wake: Arc<PipeWriter>,
}

impl Orders {
    fn give(&self, order: Option<String>) {
        if self.sender.send(order).is_ok() {
            let _ = (&*self.wake).write_all(&[0]);
        }
    }
}

impl WaylandDrops {
    /// Brings the panel forward with an activation token.
    pub fn raiser(&self) -> Box<dyn Fn(String) + Send> {
        let orders = Orders {
            sender: self.orders.sender.clone(),
            wake: Arc::clone(&self.orders.wake),
        };
        Box::new(move |token| orders.give(Some(token)))
    }

    /// `None` when the windows are not on Wayland.
    pub fn listen(cc: &CreationContext, shared: &Arc<Shared>) -> Option<Self> {
        let RawDisplayHandle::Wayland(display) = cc.display_handle().ok()?.as_raw() else {
            return None;
        };
        let RawWindowHandle::Wayland(window) = cc.window_handle().ok()?.as_raw() else {
            return None;
        };
        // SAFETY: the display outlives the application, which joins the thread
        // when it is dropped.
        let backend = unsafe { Backend::from_foreign_display(display.display.as_ptr().cast()) };
        let connection = Connection::from_backend(backend);
        let (globals, queue) = registry_queue_init::<Listener>(&connection).ok()?;
        let handle = queue.handle();
        let manager: WlDataDeviceManager = globals.bind(&handle, 3..=3, ()).ok()?;
        let seat: WlSeat = globals.bind(&handle, 1..=1, ()).ok()?;
        manager.get_data_device(&seat, &handle, ());
        let listener = Listener {
            shared: Arc::clone(shared),
            ctx: cc.egui_ctx.clone(),
            panel: window.surface.as_ptr() as usize,
            offer: None,
        };
        let activation = globals.bind(&handle, 1..=1, ()).ok();
        // SAFETY: the surface of the panel lives as long as the application, which
        // joins the thread when it is dropped.
        let surface = unsafe {
            ObjectId::from_ptr(WlSurface::interface(), window.surface.as_ptr().cast()).ok()?
        };
        let panel = WlSurface::from_id(&connection, surface).ok()?;
        let raise = move |token| {
            let activation: Option<&XdgActivationV1> = activation.as_ref();
            if let Some(activation) = activation {
                activation.activate(token, &panel);
            }
        };
        let (woken, wake) = std::io::pipe().ok()?;
        let (sender, receiver) = channel();
        let thread =
            thread::spawn(move || run(&connection, queue, listener, woken, &receiver, raise));
        let orders = Orders {
            sender,
            wake: Arc::new(wake),
        };
        Some(Self {
            orders,
            thread: Some(thread),
        })
    }
}

impl Drop for WaylandDrops {
    fn drop(&mut self) {
        self.orders.give(None);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

fn run(
    connection: &Connection,
    mut queue: EventQueue<Listener>,
    mut listener: Listener,
    mut woken: PipeReader,
    orders: &Receiver<Option<String>>,
    raise: impl Fn(String),
) {
    while queue.dispatch_pending(&mut listener).is_ok() && connection.flush().is_ok() {
        let Some(guard) = queue.prepare_read() else {
            continue;
        };
        let socket = guard.connection_fd();
        let mut ready = [
            PollFd::new(&socket, PollFlags::IN),
            PollFd::new(&woken, PollFlags::IN),
        ];
        let result = poll(&mut ready, None);
        let ordered = !ready[1].revents().is_empty();
        let received = result.is_ok() && !ready[0].revents().is_empty();
        if received && guard.read().is_err() {
            return;
        }
        if ordered {
            let _ = woken.read_exact(&mut [0]);
            match orders.recv() {
                Ok(Some(token)) => raise(token),
                _ => return,
            }
        }
    }
}

struct Listener {
    shared: Arc<Shared>,
    ctx: Context,
    /// Address of the panel's surface.
    panel: usize,
    /// Files that are being dragged over the panel.
    offer: Option<WlDataOffer>,
}

/// Whether an offer has files.
#[derive(Default)]
struct HasFiles(AtomicBool);

impl Dispatch<WlDataDevice, ()> for Listener {
    fn event(
        listener: &mut Self,
        _: &WlDataDevice,
        event: wl_data_device::Event,
        _: &(),
        connection: &Connection,
        _: &QueueHandle<Self>,
    ) {
        use wl_data_device::Event;
        match event {
            Event::Enter {
                serial,
                surface,
                id: Some(offer),
                ..
            } => {
                let has_files = offer.data::<HasFiles>();
                let has_files = has_files.is_some_and(|files| files.0.load(Ordering::Relaxed));
                if has_files && surface.id().as_ptr() as *mut c_void as usize == listener.panel {
                    offer.accept(serial, Some(FILES.into()));
                    offer.set_actions(DndAction::Copy, DndAction::Copy);
                    listener.offer = Some(offer);
                } else {
                    offer.accept(serial, None);
                    offer.destroy();
                }
            }
            Event::Leave => {
                if let Some(offer) = listener.offer.take() {
                    offer.destroy();
                }
            }
            Event::Drop => {
                if let Some(offer) = listener.offer.take() {
                    listener.read(offer, connection.clone());
                }
            }
            // The clipboard belongs to egui.
            Event::Selection { id: Some(offer) } => offer.destroy(),
            _ => {}
        }
    }

    event_created_child!(Listener, WlDataDevice, [
        wl_data_device::EVT_DATA_OFFER_OPCODE => (WlDataOffer, HasFiles::default()),
    ]);
}

impl Listener {
    /// Reads the list on a thread, because the other program decides when it ends.
    fn read(&self, offer: WlDataOffer, connection: Connection) {
        let Ok((input, output)) = std::io::pipe() else {
            return;
        };
        offer.receive(FILES.into(), output.as_fd());
        let _ = connection.flush();
        drop(output);
        let (shared, ctx) = (Arc::clone(&self.shared), self.ctx.clone());
        thread::spawn(move || {
            let mut list = Vec::new();
            let _ = input.take(MAX_LIST).read_to_end(&mut list);
            offer.finish();
            offer.destroy();
            let _ = connection.flush();
            shared.open_dropped(&ctx, paths(&list).into_iter());
        });
    }
}

impl Dispatch<WlDataOffer, HasFiles> for Listener {
    fn event(
        _: &mut Self,
        _: &WlDataOffer,
        event: wl_data_offer::Event,
        files: &HasFiles,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let wl_data_offer::Event::Offer { mime_type } = event
            && mime_type == FILES
        {
            files.0.store(true, Ordering::Relaxed);
        }
    }
}

impl Dispatch<WlRegistry, GlobalListContents> for Listener {
    fn event(
        _: &mut Self,
        _: &WlRegistry,
        _: wl_registry::Event,
        _: &GlobalListContents,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<WlSeat, ()> for Listener {
    fn event(
        _: &mut Self,
        _: &WlSeat,
        _: wl_seat::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

delegate_noop!(Listener: ignore WlDataDeviceManager);
delegate_noop!(Listener: ignore XdgActivationV1);

/// The local files of a `text/uri-list`.
fn paths(list: &[u8]) -> Vec<PathBuf> {
    let lines = list.split(|byte| matches!(byte, b'\r' | b'\n'));
    let path = |line: &[u8]| {
        let rest = line.strip_prefix(b"file:")?;
        // The name of the computer can stand before the path.
        let path = match rest.strip_prefix(b"//") {
            Some(rest) => &rest[rest.iter().position(|byte| *byte == b'/')?..],
            None => rest,
        };
        Some(OsString::from_vec(decode(path)).into())
    };
    lines.filter_map(path).collect()
}

/// Replaces `%20` and the like.
fn decode(text: &[u8]) -> Vec<u8> {
    let mut bytes = Vec::with_capacity(text.len());
    let mut rest = text;
    while let [first, tail @ ..] = rest {
        let code = (*first == b'%').then(|| tail.get(..2)).flatten();
        let code = code.and_then(|code| std::str::from_utf8(code).ok());
        let byte = code.and_then(|code| u8::from_str_radix(code, 16).ok());
        bytes.push(byte.unwrap_or(*first));
        rest = if byte.is_some() { &tail[2..] } else { tail };
    }
    bytes
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_dropped_list_gives_local_paths() {
        let list = b"# note\r\nfile:///tmp/A%C3%A7%C3%A3o%201.pdf\r\n\
                     https://example.com/a.pdf\r\nfile://host/b%.pdf\r\nfile:/c.pdf";
        let expected = ["/tmp/A\u{e7}\u{e3}o 1.pdf", "/b%.pdf", "/c.pdf"];
        assert_eq!(paths(list), expected.map(PathBuf::from));
        assert!(paths(b"").is_empty());
    }
}
