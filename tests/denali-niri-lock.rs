//! Private UnixStream pair + headless Niri + llvmpipe. Only synthetic solid
//! colors enter the offscreen targets; never connect to a running compositor.
use std::cell::RefCell;
use std::fs::File;
use std::io::Write;
use std::net::Shutdown;
use std::os::fd::AsFd;
use std::os::unix::net::UnixStream;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, OnceLock};
use std::time::Duration;

use niri_config::Config;
use smithay::backend::allocator::Fourcc;
use smithay::backend::renderer::damage::OutputDamageTracker;
use smithay::backend::renderer::element::{Element, Id};
use smithay::backend::renderer::gles::{GlesRenderer, GlesTexture};
use smithay::backend::renderer::{Bind, Color32F, ExportMem};
use smithay::output::Output;
use smithay::reexports::rustix::fs::{memfd_create, MemfdFlags};
use smithay::reexports::wayland_protocols::ext::session_lock::v1::client::{
    ext_session_lock_manager_v1::ExtSessionLockManagerV1 as Manager,
    ext_session_lock_surface_v1::{self, ExtSessionLockSurfaceV1 as Role},
    ext_session_lock_v1::{self, ExtSessionLockV1 as Lock},
};
use smithay::reexports::wayland_server::Resource;
use smithay::utils::Rectangle;
use wayland_client::protocol::wl_registry::{self, WlRegistry};
use wayland_client::protocol::wl_shm::{Format, WlShm};
use wayland_client::protocol::wl_shm_pool::WlShmPool;
use wayland_client::protocol::wl_surface::WlSurface;
use wayland_client::{Connection, Dispatch, Proxy, QueueHandle};

use super::client::{ClientId, State};
use super::Fixture;
use crate::niri::{LockRenderState, LockState, Niri, OutputRenderElements, RedrawState};
use crate::render_helpers::{copy_framebuffer, create_texture, RenderCtx, RenderTarget};
use crate::utils::is_mapped;

const PANEL: &str = "eDP-1";
const PEER: &str = "DP-2";
const SMALL: (u16, u16) = (480, 320);

// The fixture already binds wl_compositor, viewporter, single-pixel buffers
// and outputs. Use a second registry only for the two missing interfaces.
#[derive(Default)]
struct Globals {
    manager: OnceLock<Manager>,
    shm: OnceLock<WlShm>,
}

impl Dispatch<WlRegistry, Arc<Globals>> for State {
    fn event(
        _: &mut Self,
        registry: &WlRegistry,
        event: wl_registry::Event,
        globals: &Arc<Globals>,
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let wl_registry::Event::Global {
            name, interface, ..
        } = event
        {
            if interface == Manager::interface().name {
                globals.manager.set(registry.bind(name, 1, qh, ())).unwrap();
            } else if interface == WlShm::interface().name {
                globals.shm.set(registry.bind(name, 1, qh, ())).unwrap();
            }
        }
    }
}
wayland_client::delegate_noop!(State: Manager);
wayland_client::delegate_noop!(State: ignore WlShm);
wayland_client::delegate_noop!(State: WlShmPool);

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
            ext_session_lock_surface_v1::Event::Configure {
                serial,
                width,
                height,
            } => {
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
        let surface = client
            .state
            .compositor
            .as_ref()
            .unwrap()
            .create_surface(&client.qh, ());
        let config = Configure::default();
        let role = lock.get_lock_surface(&surface, &output, &client.qh, config.clone());
        f.double_roundtrip(id);
        assert!(config.get().is_some());
        Self {
            surface,
            role,
            config,
        }
    }

    fn paint(&self, f: &mut Fixture, id: ClientId) {
        let c = f.client(id);
        let (serial, width, height) = *self.config.get().unwrap();
        let viewport = c
            .state
            .viewporter
            .as_ref()
            .unwrap()
            .get_viewport(&self.surface, &c.qh, ());
        viewport.set_destination(width as i32, height as i32);
        let buffer =
            c.state
                .spbm
                .as_ref()
                .unwrap()
                .create_u32_rgba_buffer(0, 0, 0, u32::MAX, &c.qh, ());
        self.role.ack_configure(serial);
        self.surface.attach(Some(&buffer), 0, 0);
        self.surface.commit();
        f.double_roundtrip(id);
    }

    // Same buffer format, scale, damage and attach -> ACK -> commit order as
    // the locker's main surface. Stop just before commit to inspect pending state.
    fn attach_argb(&self, f: &mut Fixture, id: ClientId, shm: &WlShm, pixel: u32) {
        let c = f.client(id);
        let (serial, w, h) = *self.config.get().unwrap();
        let (w, h) = (w as i32 * 2, h as i32 * 2);
        let fd = memfd_create("lock-swatch", MemfdFlags::CLOEXEC).unwrap();
        let mut file = File::from(fd);
        file.write_all(&pixel.to_ne_bytes().repeat((w * h) as usize))
            .unwrap();
        let pool = shm.create_pool(file.as_fd(), w * h * 4, &c.qh, ());
        let buffer = pool.create_buffer(0, w, h, w * 4, Format::Argb8888, &c.qh, ());
        pool.destroy();
        self.surface.set_buffer_scale(2);
        self.surface.attach(Some(&buffer), 0, 0);
        self.surface.damage_buffer(0, 0, i32::MAX, i32::MAX);
        self.role.ack_configure(serial);
        f.double_roundtrip(id);
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Scene {
    Warning,
    Placeholder,
    SolidLocker,
    GreenArgb,
    ClearArgb,
}

fn first_panel_scene() -> Scene {
    match std::env::var("DENALI_LOCK_CASE").unwrap().as_str() {
        "upstream" => Scene::Warning,
        "bounded" => Scene::Placeholder,
        _ => panic!("unknown lock comparison"),
    }
}

thread_local! {
    static SCENES: RefCell<Vec<(String, Scene)>> = const { RefCell::new(Vec::new()) };
}

// Keep one age-one texture per *output object*, never per connector name.
// The headless backend still returns its own fake presentation feedback.
struct Target {
    texture: GlesTexture,
    damage: OutputDamageTracker,
    last: Option<Scene>,
}

fn warning(rgba: &[u8]) {
    // Permit either rounding at half an 8-bit step.
    assert!(matches!(rgba, [76..=77, 25..=26, 25..=26, 255]));
}

pub(crate) fn record(niri: &Niri, output: &Output, renderer: &mut GlesRenderer) {
    if !niri.is_locked() {
        return;
    }
    let ctx = RenderCtx {
        renderer,
        target: RenderTarget::Output,
        xray: None,
    };
    let elements = niri.render_to_vec(ctx, output, false);
    let Some(OutputRenderElements::SolidColor(bg)) = elements.last() else {
        panic!("locked output has no solid background");
    };
    let c = bg.color();
    let color = [c.r(), c.g(), c.b(), c.a()];
    let size = output.current_mode().unwrap().size;
    let full = Rectangle::from_size(size);
    let area = (size.w * size.h) as usize;
    assert_eq!(
        bg.geometry(output.current_scale().fractional_scale().into()),
        full
    );
    let target = output.user_data().get_or_insert(|| {
        RefCell::new(Target {
            texture: create_texture(renderer, size, Fourcc::Abgr8888).unwrap(),
            damage: OutputDamageTracker::from_output(output),
            last: None,
        })
    });
    let Target {
        texture,
        damage,
        last,
    } = &mut *target.borrow_mut();
    let mut fb = renderer.bind(texture).unwrap();
    let result = damage
        .render_output(renderer, &mut fb, 1, &elements, Color32F::TRANSPARENT)
        .unwrap();
    result.sync.wait().unwrap();
    let visible = |id: &Id| {
        result
            .states
            .element_render_state(id.clone())
            .unwrap()
            .visible_area
    };
    let mapping = copy_framebuffer(renderer, &fb, Fourcc::Abgr8888).unwrap();
    let bytes = renderer.map_texture(&mapping).unwrap();
    let pixel = &bytes[..4];
    assert!(bytes == pixel.repeat(area), "nonuniform synthetic target");
    let surface = niri.output_state[output].lock_surface.as_ref();
    let scene = match &elements[..elements.len() - 1] {
        [] => {
            assert!(!surface.is_some_and(|s| s.alive() && is_mapped(s.wl_surface())));
            assert_eq!(visible(bg.id()), area);
            if color == [0., 0., 0., 1.] {
                assert_eq!(pixel, [0, 0, 0, 255]);
                Scene::Placeholder
            } else {
                assert_eq!(color, [0.3, 0.1, 0.1, 1.]);
                warning(pixel);
                Scene::Warning
            }
        }
        [OutputRenderElements::Wayland(layer)] => {
            assert_eq!(
                layer.id(),
                &Id::from_wayland_resource(surface.unwrap().wl_surface())
            );
            assert_eq!(color, [0.3, 0.1, 0.1, 1.]);
            assert_eq!(visible(layer.id()), area);
            if visible(bg.id()) == 0 {
                assert_eq!(pixel, [0, 0, 0, 255]);
                Scene::SolidLocker
            } else {
                // ARGB with no opaque-region hint: both elements can be counted
                // as visible even when the final pixel has no red component.
                assert_eq!(visible(bg.id()), area);
                if pixel == [0, 255, 0, 255] {
                    Scene::GreenArgb
                } else {
                    warning(pixel);
                    Scene::ClearArgb
                }
            }
        }
        _ => panic!("unexpected layer in locked headless fixture"),
    };
    if last.replace(scene) != Some(scene) {
        assert!(full
            .subtract_rects(result.damage.unwrap().iter().copied())
            .is_empty());
    } else if matches!(scene, Scene::Warning | Scene::Placeholder) {
        assert!(result.damage.is_none(), "unchanged placeholder repainted");
    }
    SCENES.with(|log| log.borrow_mut().push((output.name(), scene)));
}

fn take(name: &str) -> Vec<Scene> {
    SCENES.with(|log| {
        let mut log = log.borrow_mut();
        let scenes = log
            .iter()
            .filter_map(|(n, s)| (n == name).then_some(*s))
            .collect();
        log.retain(|(n, _)| n != name);
        scenes
    })
}

fn setup(peer: bool, size: (u16, u16)) -> (Fixture, ClientId, Arc<Globals>) {
    let config =
        Config::parse_mem("output \"eDP-1\" { scale 2; }\noutput \"DP-2\" { scale 1; }\n").unwrap();
    let mut f = Fixture::with_config(config);
    f.niri_state().backend.headless().add_renderer().unwrap();
    if peer {
        f.add_output(1, (640, 360));
    }
    f.add_output(2, size);
    let id = f.add_client();
    let globals = Arc::new(Globals::default());
    let c = f.client(id);
    let _registry = c.display.get_registry(&c.qh, globals.clone());
    f.double_roundtrip(id);
    (f, id, globals)
}

fn request(f: &mut Fixture, id: ClientId, globals: &Globals) -> (Lock, Arc<AtomicBool>) {
    let locked = Arc::new(AtomicBool::new(false));
    let lock = globals
        .manager
        .get()
        .unwrap()
        .lock(&f.client(id).qh, locked.clone());
    (lock, locked)
}

fn confirm(f: &mut Fixture, id: ClientId, globals: &Globals) -> (Lock, Panel) {
    let (lock, locked) = request(f, id, globals);
    let panel = Panel::new(f, id, &lock, PANEL);
    if f.niri().output_state.len() == 2 {
        let peer = Panel::new(f, id, &lock, PEER);
        peer.paint(f, id);
        assert!(!locked.load(Ordering::Relaxed));
        assert!(matches!(
            f.niri().lock_state,
            LockState::WaitingForSurfaces { .. }
        ));
    }
    panel.paint(f, id);
    assert!(locked.load(Ordering::Relaxed));
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    assert_eq!(take(PANEL), [Scene::SolidLocker]);
    (lock, panel)
}

fn unlock(f: &mut Fixture, id: ClientId, lock: Lock) {
    lock.unlock_and_destroy();
    f.double_roundtrip(id);
    assert!(matches!(f.niri().lock_state, LockState::Unlocked));
}

fn output(f: &mut Fixture, name: &str) -> Output {
    f.niri()
        .output_state
        .keys()
        .find(|o| o.name() == name)
        .unwrap()
        .clone()
}

fn remove(f: &mut Fixture, id: ClientId, panel: Panel) -> Output {
    let old = output(f, PANEL);
    f.niri().remove_output(&old);
    // The fixture ignores registry.global_remove; retire the old proxy too.
    let proxy = f.client(id).output(PANEL);
    f.client(id).state.outputs.remove(&proxy);
    panel.role.destroy();
    panel.surface.destroy();
    proxy.release();
    f.double_roundtrip(id);
    old
}

fn add(f: &mut Fixture, id: ClientId, n: u8, size: (u16, u16), expected: Scene) -> Output {
    let name = if n == 2 { PANEL } else { PEER };
    f.add_output(n, size);
    let new = output(f, name);
    let state = &f.niri().output_state[&new];
    assert!(matches!(state.redraw_state, RedrawState::Queued));
    assert!(state.lock_render_state == LockRenderState::Locked && state.lock_surface.is_none());
    // No explicit queue_redraw: add_output -> reposition_outputs did it.
    f.state.server.dispatch();
    assert!(!f
        .client(id)
        .state
        .outputs
        .values()
        .any(|value| value == name));
    assert_eq!(take(name), [expected]);
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    f.double_roundtrip(id);
    new
}

fn redraw(f: &mut Fixture, panel: &Output) {
    f.niri().queue_redraw(panel);
    f.state.server.dispatch();
}

#[test]
fn replug_during_confirmed_lock() {
    let size = (2880, 1920);
    let (mut f, id, globals) = setup(true, size);
    let (lock, panel) = confirm(&mut f, id, &globals);
    let kept = output(&mut f, PEER);
    let peer = f.niri().output_state[&kept]
        .lock_surface
        .as_ref()
        .unwrap()
        .wl_surface()
        .clone();
    let old = remove(&mut f, id, panel);
    let expected = first_panel_scene();
    let new = add(&mut f, id, 2, size, expected);
    assert_ne!(old, new);
    let replacement = Panel::new(&mut f, id, &lock, PANEL);
    let (_, w, h) = *replacement.config.get().unwrap();
    assert_eq!((w, h), (1440, 960));
    redraw(&mut f, &new);
    assert_eq!(take(PANEL), [expected]);
    replacement.attach_argb(&mut f, id, globals.shm.get().unwrap(), 0xff00ff00);
    redraw(&mut f, &new);
    assert_eq!(take(PANEL), [expected]);
    replacement.surface.commit();
    f.double_roundtrip(id);
    assert_eq!(take(PANEL), [Scene::GreenArgb]);
    redraw(&mut f, &kept);
    assert_eq!(
        f.niri().output_state[&kept]
            .lock_surface
            .as_ref()
            .unwrap()
            .wl_surface(),
        &peer
    );
    let frames = take(PEER);
    assert!(frames.len() >= 2 && frames.iter().all(|s| *s == Scene::SolidLocker));
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    unlock(&mut f, id, lock);
}

#[test]
fn transparent_locker_keeps_warning() {
    let (mut f, id, globals) = setup(true, SMALL);
    let (lock, panel) = confirm(&mut f, id, &globals);
    remove(&mut f, id, panel);
    add(&mut f, id, 2, SMALL, first_panel_scene());
    let replacement = Panel::new(&mut f, id, &lock, PANEL);
    replacement.attach_argb(&mut f, id, globals.shm.get().unwrap(), 0);
    replacement.surface.commit();
    f.double_roundtrip(id);
    assert_eq!(take(PANEL), [Scene::ClearArgb]);
    unlock(&mut f, id, lock);
}

#[test]
fn replug_deadline_and_late_paint() {
    let (mut f, id, globals) = setup(true, SMALL);
    let (lock, panel) = confirm(&mut f, id, &globals);
    remove(&mut f, id, panel);
    let new = add(&mut f, id, 2, SMALL, first_panel_scene());
    let late = Panel::new(&mut f, id, &lock, PANEL);
    std::thread::sleep(Duration::from_millis(1050));
    f.state.server.dispatch();
    if first_panel_scene() == Scene::Placeholder {
        // The timer itself must have caused damage, with no client commit.
        assert_eq!(take(PANEL), [Scene::Warning]);
    }
    redraw(&mut f, &new);
    assert_eq!(take(PANEL).last(), Some(&Scene::Warning));
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    late.paint(&mut f, id);
    assert_eq!(take(PANEL), [Scene::SolidLocker]);
    unlock(&mut f, id, lock);
}

#[test]
fn replug_locker_disconnect() {
    let (mut f, id, globals) = setup(true, SMALL);
    let (_lock, panel) = confirm(&mut f, id, &globals);
    remove(&mut f, id, panel);
    let new = add(&mut f, id, 2, SMALL, first_panel_scene());
    // Disconnect this private fixture socket. No invalid protocol destroy,
    // no unlock request and no dispatch of the now-disconnected test client.
    let fd = f
        .client(id)
        .connection
        .as_fd()
        .try_clone_to_owned()
        .unwrap();
    UnixStream::from(fd).shutdown(Shutdown::Both).unwrap();
    for _ in 0..4 {
        f.state.server.dispatch();
    }
    assert!(matches!(&f.niri().lock_state, LockState::Locked(owner) if !owner.is_alive()));
    if first_panel_scene() == Scene::Placeholder {
        assert_eq!(take(PANEL).last(), Some(&Scene::Warning));
    }
    redraw(&mut f, &new);
    assert_eq!(take(PANEL).last(), Some(&Scene::Warning));
}

#[test]
fn retained_panel_and_scope() {
    let (mut f, id, globals) = setup(false, SMALL);
    let (lock, panel) = confirm(&mut f, id, &globals);
    let kept = output(&mut f, PANEL);
    let state = f.niri_state();
    state.niri.deactivate_monitors(&mut state.backend);
    redraw(&mut f, &kept);
    assert!(take(PANEL).is_empty());
    let state = f.niri_state();
    state.niri.activate_monitors(&mut state.backend);
    f.state.server.dispatch();
    assert_eq!(take(PANEL), [Scene::SolidLocker]);
    assert_eq!(kept, output(&mut f, PANEL));
    // Neither a panel with no surviving peer nor an external output qualifies.
    remove(&mut f, id, panel);
    let sole = add(&mut f, id, 2, SMALL, Scene::Warning);
    let replacement = Panel::new(&mut f, id, &lock, PANEL);
    // With no peer, keyboard focus can move to the new, still-unmapped
    // surface at configure. Check every such redraw before the first paint.
    redraw(&mut f, &sole);
    let unpainted = take(PANEL);
    assert!(!unpainted.is_empty() && unpainted.iter().all(|s| *s == Scene::Warning));
    replacement.paint(&mut f, id);
    assert_eq!(take(PANEL), [Scene::SolidLocker]);
    add(&mut f, id, 1, SMALL, Scene::Warning);
    unlock(&mut f, id, lock);
}

#[test]
fn relock_after_unlock() {
    let (mut f, id, globals) = setup(true, SMALL);
    let (lock, panel) = confirm(&mut f, id, &globals);
    remove(&mut f, id, panel);
    add(&mut f, id, 2, SMALL, first_panel_scene());
    unlock(&mut f, id, lock);
    let (lock, _panel) = confirm(&mut f, id, &globals);
    unlock(&mut f, id, lock);
}

#[test]
fn lock_deadline_expires_to_fallback() {
    let (mut f, id, globals) = setup(false, SMALL);
    let (lock, locked) = request(&mut f, id, &globals);
    let _unpainted = Panel::new(&mut f, id, &lock, PANEL);
    assert!(!locked.load(Ordering::Relaxed));
    assert!(matches!(
        f.niri().lock_state,
        LockState::WaitingForSurfaces { .. }
    ));
    // Upstream's initial lock deadline is independent of any replug timer.
    std::thread::sleep(Duration::from_millis(1050));
    f.state.server.dispatch();
    f.double_roundtrip(id);
    assert!(matches!(f.niri().lock_state, LockState::Locked(_)));
    assert_eq!(take(PANEL), [Scene::Warning]);
    assert!(locked.load(Ordering::Relaxed));
    unlock(&mut f, id, lock);
}
