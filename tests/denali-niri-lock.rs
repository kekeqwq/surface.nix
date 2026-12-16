//! Exercise upstream Niri's session-lock path, not the user's compositor.
//! The fixture uses a private UnixStream pair. No DRM device or screen capture.
use std::cell::RefCell;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, OnceLock};
use std::time::Duration;

use smithay::backend::renderer::gles::GlesRenderer;
use smithay::output::Output;
use smithay::reexports::wayland_protocols::ext::session_lock::v1::client::{
    ext_session_lock_manager_v1::ExtSessionLockManagerV1 as Manager,
    ext_session_lock_surface_v1::{self, ExtSessionLockSurfaceV1 as Role},
    ext_session_lock_v1::{self, ExtSessionLockV1 as Lock},
};
use wayland_client::protocol::wl_registry::{self, WlRegistry};
use wayland_client::protocol::wl_surface::WlSurface;
use wayland_client::{Connection, Dispatch, Proxy, QueueHandle};

use super::client::{ClientId, State};
use super::Fixture;
use crate::niri::{LockState, Niri, OutputRenderElements};
use crate::render_helpers::{RenderCtx, RenderTarget};

// Bind only the lock manager on this additional registry. The fixture's
// registry already manages the compositor, viewporter, buffers and outputs.
type RegistryData = Arc<OnceLock<Manager>>;
impl Dispatch<WlRegistry, RegistryData> for State {
    fn event(
        _: &mut Self,
        registry: &WlRegistry,
        event: wl_registry::Event,
        manager: &RegistryData,
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let wl_registry::Event::Global { name, interface, .. } = event {
            if interface == Manager::interface().name {
                manager.set(registry.bind(name, 1, qh, ())).unwrap();
            }
        }
    }
}
wayland_client::delegate_noop!(State: Manager);

impl Dispatch<Lock, Arc<AtomicBool>> for State {
    fn event(
        _: &mut Self,
        _: &Lock,
        event: ext_session_lock_v1::Event,
        locked: &Arc<AtomicBool>,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        assert!(matches!(event, ext_session_lock_v1::Event::Locked));
        assert!(!locked.swap(true, Ordering::Relaxed));
    }
}

type Configure = Arc<OnceLock<(u32, u32, u32)>>;
impl Dispatch<Role, Configure> for State {
    fn event(
        _: &mut Self,
        _: &Role,
        event: ext_session_lock_surface_v1::Event,
        config: &Configure,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            ext_session_lock_surface_v1::Event::Configure { serial, width, height } => {
                config.set((serial, width, height)).unwrap();
            }
            _ => unreachable!(),
        }
    }
}

struct Panel {
    surface: WlSurface,
    role: Role,
    config: Configure,
}

impl Panel {
    fn new(f: &mut Fixture, id: ClientId, lock: &Lock, name: &str) -> Self {
        let client = f.client(id);
        let output = client.output(name);
        let surface = client.state.compositor.as_ref().unwrap().create_surface(&client.qh, ());
        let config = Configure::default();
        let role = lock.get_lock_surface(&surface, &output, &client.qh, config.clone());
        f.double_roundtrip(id);
        assert!(config.get().is_some());
        Self { surface, role, config }
    }

    fn paint(&self, f: &mut Fixture, id: ClientId) {
        let c = f.client(id);
        let (serial, width, height) = *self.config.get().unwrap();
        let viewport = c.state.viewporter.as_ref().unwrap().get_viewport(&self.surface, &c.qh, ());
        viewport.set_destination(width as i32, height as i32);
        let buffer = c.state.spbm.as_ref().unwrap().create_u32_rgba_buffer(
            0, 0, 0, u32::MAX, &c.qh, (),
        );
        self.role.ack_configure(serial);
        self.surface.attach(Some(&buffer), 0, 0);
        self.surface.commit();
        f.double_roundtrip(id);
    }
}

#[derive(Debug, PartialEq)]
enum Scene {
    BackgroundOnly,
    WithLocker,
}

thread_local! {
    static SCENES: RefCell<Vec<(String, Scene)>> = const { RefCell::new(Vec::new()) };
}

// Hook only the headless backend's render callback. It normally skips scene
// construction. Use Niri's real output render path, not a model of LockState.
pub(crate) fn record(niri: &Niri, output: &Output, renderer: &mut GlesRenderer) {
    if !niri.is_locked() {
        return;
    }
    let ctx = RenderCtx { renderer, target: RenderTarget::Output, xray: None };
    let elements = niri.render_to_vec(ctx, output, false);
    let Some(OutputRenderElements::SolidColor(bg)) = elements.last() else {
        panic!("locked output has no solid background");
    };
    let c = bg.color();
    assert_eq!([c.r(), c.g(), c.b(), c.a()], [0.3, 0.1, 0.1, 1.0]);
    let scene = match &elements[..elements.len() - 1] {
        [] => Scene::BackgroundOnly,
        [OutputRenderElements::Wayland(_)] => Scene::WithLocker,
        _ => panic!("unexpected layer in locked headless fixture"),
    };
    SCENES.with(|log| log.borrow_mut().push((output.name(), scene)));
}

fn take(panel: &str) -> Vec<Scene> {
    SCENES.with(|log| {
        log.borrow_mut().drain(..).filter_map(|(name, scene)| (name == panel).then_some(scene)).collect()
    })
}

#[test]
fn replug_during_confirmed_lock() {
    let mut f = Fixture::new();
    f.niri_state().backend.headless().add_renderer().unwrap();
    f.add_output(1, (640, 480));
    f.add_output(2, (800, 600));
    let id = f.add_client();
    let manager = RegistryData::default();
    let c = f.client(id);
    let _registry = c.display.get_registry(&c.qh, manager.clone());
    f.double_roundtrip(id);
    let locked = Arc::new(AtomicBool::new(false));
    let lock = manager.get().unwrap().lock(&f.client(id).qh, locked.clone());
    let a = Panel::new(&mut f, id, &lock, "headless-1");
    let b = Panel::new(&mut f, id, &lock, "headless-2");
    a.paint(&mut f, id);
    assert!(!locked.load(Ordering::Relaxed));
    assert!(matches!(f.niri().lock_state, LockState::WaitingForSurfaces { .. }));
    b.paint(&mut f, id);
    assert!(locked.load(Ordering::Relaxed));
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    let first = take("headless-2");
    assert_eq!(first.first(), Some(&Scene::WithLocker));
    assert!(!first.contains(&Scene::BackgroundOnly));

    // Keep the first output. Drop the client's old wl_output as well: the
    // upstream fixture doesn't remove proxies on registry.global_remove.
    let old = f.niri_output(2);
    assert_eq!(old.name(), "headless-2");
    f.niri().remove_output(&old);
    let proxy = f.client(id).output("headless-2");
    f.client(id).state.outputs.remove(&proxy);
    b.role.destroy();
    b.surface.destroy();
    proxy.release();
    f.double_roundtrip(id);
    f.niri().queue_redraw_all();
    f.state.server.dispatch();
    let kept = take("headless-1");
    assert!(!kept.is_empty() && kept.iter().all(|s| *s == Scene::WithLocker));

    // Model the active TTY backend's queued redraw after add_output. Run one
    // server iteration before allowing the locker to bind the new global.
    f.add_output(2, (800, 600));
    let new = f.niri_output(2);
    assert_ne!(old, new);
    assert_eq!(new.name(), "headless-2");
    f.niri().queue_redraw(&new);
    f.state.server.dispatch();
    assert_eq!(take("headless-2"), [Scene::BackgroundOnly]);
    f.double_roundtrip(id);
    let replacement = Panel::new(&mut f, id, &lock, "headless-2");
    f.niri().queue_redraw(&new);
    f.state.server.dispatch();
    assert_eq!(take("headless-2").last(), Some(&Scene::BackgroundOnly));
    replacement.paint(&mut f, id);
    assert_eq!(take("headless-2").last(), Some(&Scene::WithLocker));
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    lock.unlock_and_destroy();
    f.double_roundtrip(id);
    assert!(matches!(f.niri().lock_state, LockState::Unlocked));
}

// A second lock request after an unlock must go through the same waiting path
// and reach Locked again, with both outputs repainted by the new locker. This
// catches a stale confirmation or a leaked deadline token from the first cycle.
#[test]
fn relock_after_unlock() {
    let mut f = Fixture::new();
    f.niri_state().backend.headless().add_renderer().unwrap();
    f.add_output(1, (640, 480));
    f.add_output(2, (800, 600));
    let id = f.add_client();
    let manager = RegistryData::default();
    let c = f.client(id);
    let _registry = c.display.get_registry(&c.qh, manager.clone());
    f.double_roundtrip(id);

    for _round in 0..2 {
        let locked = Arc::new(AtomicBool::new(false));
        let lock = manager.get().unwrap().lock(&f.client(id).qh, locked.clone());
        let a = Panel::new(&mut f, id, &lock, "headless-1");
        let b = Panel::new(&mut f, id, &lock, "headless-2");
        a.paint(&mut f, id);
        assert!(!locked.load(Ordering::Relaxed));
        assert!(matches!(f.niri().lock_state, LockState::WaitingForSurfaces { .. }));
        b.paint(&mut f, id);
        assert!(locked.load(Ordering::Relaxed));
        assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
        assert_eq!(take("headless-2").last(), Some(&Scene::WithLocker));
        lock.unlock_and_destroy();
        f.double_roundtrip(id);
        assert!(matches!(f.niri().lock_state, LockState::Unlocked));
    }
}

// If the locker is slow, niri's one second deadline fires and the session locks
// without any locker surface. The re-added output then shows only the dark-red
// A lock requested but never confirmed by a locker (no surface commit) must
// expire at niri's one-second deadline and still lock, rendering only the
// dark-red fallback background on each output. This is the flash-relevant
// fallback: a late locker leaves the fallback on screen until it paints.
#[test]
fn lock_deadline_expires_to_fallback() {
    let mut f = Fixture::new();
    f.niri_state().backend.headless().add_renderer().unwrap();
    f.add_output(1, (640, 480));
    let id = f.add_client();
    let manager = RegistryData::default();
    let c = f.client(id);
    let _registry = c.display.get_registry(&c.qh, manager.clone());
    f.double_roundtrip(id);
    let locked = Arc::new(AtomicBool::new(false));
    let lock = manager.get().unwrap().lock(&f.client(id).qh, locked.clone());
    let _a = Panel::new(&mut f, id, &lock, "headless-1");
    assert!(!locked.load(Ordering::Relaxed));
    assert!(matches!(f.niri().lock_state, LockState::WaitingForSurfaces { .. }));

    // Let the one-second deadline fire. The deadline is a calloop Timer on
    // real time, so sleep past it, then pump the loop. The callback moves the
    // state to Locking and queues a redraw; the following render pass sets
    // lock_render_state = Locked and reports the lock confirmed. No locker
    // surface was ever committed.
    std::thread::sleep(Duration::from_millis(1050));
    for _ in 0..8 {
        f.dispatch();
        f.niri().queue_redraw_all();
        f.state.server.dispatch();
        if matches!(f.niri().lock_state, LockState::Locked(_)) {
            break;
        }
    }
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    // The fallback scene: only the dark-red background, no locker surface.
    assert_eq!(take("headless-1"), [Scene::BackgroundOnly]);
    f.double_roundtrip(id);
    assert!(locked.load(Ordering::Relaxed));
    lock.unlock_and_destroy();
    f.double_roundtrip(id);
    assert!(matches!(f.niri().lock_state, LockState::Unlocked));
}
