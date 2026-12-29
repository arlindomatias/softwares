//! Raises a window with a token of the desktop. winit does that only for new
//! windows, and iced offers it for none.

use raw_window_handle::{HasDisplayHandle, HasWindowHandle, RawDisplayHandle, RawWindowHandle};
use wayland_client::backend::{Backend, ObjectId};
use wayland_client::globals::{GlobalListContents, registry_queue_init};
use wayland_client::protocol::wl_registry::WlRegistry;
use wayland_client::protocol::wl_surface::WlSurface;
use wayland_client::{Connection, Dispatch, Proxy, QueueHandle, delegate_noop};
use wayland_protocols::xdg::activation::v1::client::xdg_activation_v1::XdgActivationV1;

struct Ignore;

impl Dispatch<WlRegistry, GlobalListContents> for Ignore {
    fn event(
        _: &mut Self,
        _: &WlRegistry,
        _: <WlRegistry as Proxy>::Event,
        _: &GlobalListContents,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

delegate_noop!(Ignore: XdgActivationV1);

/// Call it on the thread of the window. It waits for one answer of the
/// compositor. False if this is not Wayland or the compositor lacks the
/// protocol. The compositor may still refuse, and does not say so.
pub fn activate(
    display: &(impl HasDisplayHandle + ?Sized),
    window: &(impl HasWindowHandle + ?Sized),
    token: &str,
) -> bool {
    let (Ok(display), Ok(window)) = (display.display_handle(), window.window_handle()) else {
        return false;
    };
    let (RawDisplayHandle::Wayland(raw_display), RawWindowHandle::Wayland(raw_window)) =
        (display.as_raw(), window.as_raw())
    else {
        return false;
    };
    // SAFETY: both handles are borrowed until the end of this function, so
    // the display and the surface stay valid. The backend does not close a
    // foreign display.
    let (connection, surface) = unsafe {
        let backend = Backend::from_foreign_display(raw_display.display.as_ptr().cast());
        let id = ObjectId::from_ptr(WlSurface::interface(), raw_window.surface.as_ptr().cast());
        (Connection::from_backend(backend), id)
    };
    let Ok(surface) = surface.and_then(|id| WlSurface::from_id(&connection, id)) else {
        return false;
    };
    let Ok((globals, queue)) = registry_queue_init::<Ignore>(&connection) else {
        return false;
    };
    let Ok(activation) = globals.bind::<XdgActivationV1, _, _>(&queue.handle(), 1..=1, ()) else {
        return false;
    };
    activation.activate(token.to_owned(), &surface);
    activation.destroy();
    connection.flush().is_ok()
}
