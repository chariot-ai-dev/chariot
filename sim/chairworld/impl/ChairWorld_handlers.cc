// ChairWorld: a thin layer over chairworld::LiveWorld (core/, tested without Theia). A test's node: see system/chairworld/package.art.
#include "lib/ChairWorld.hh"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstring>

#include "ParamsConfig.hh"
#include "TimerService.hh"
#include "chair/convert.hh"

namespace ara::chairworld {

namespace {
constexpr uint32_t kTickMs = 10;
constexpr double kRad = ::chair::kPi / 180;
constexpr float kViews[4] = {25, -25, 140, -140};                // degrees: the four lenses, 100 degrees wide each

uint64_t now_ns() {                                              // CLOCK_MONOTONIC, as every *_ns in system.drive
    return uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count());
}

template <size_t N> void put(char (&to)[N], const std::string& from) { std::snprintf(to, N, "%s", from.c_str()); }

// The cells first, then the header that names them.
void send_map(ChairWorld& node, ChairWorldState& s, uint64_t now) {
    const ::chair::MapView& m = s.world->map();
    const size_t n = size_t(m.nx) * m.ny;
    if (3 * n > s.cells.size()) return;
    std::copy_n(m.cls, n, s.cells.data()), std::copy_n(m.use, n, s.cells.data() + n), std::copy_n(m.age, n, s.cells.data() + 2 * n);
    if (now < s.full_ns) std::fill_n(s.cells.data(), 2 * n, uint8_t(0)), std::fill_n(s.cells.data() + 2 * n, n, uint8_t(255));
    GroundMapHeader h{};
    h.version = 1, h.seq = s.maps + 1, h.t_ns = m.t_ns, h.pub_ns = now, h.clock = system_drive_DriveClock_DriveClock_DRIVE_CLOCK_MONO, h.epoch = m.epoch, h.sim_truth = true;
    h.x = m.pose.x, h.y = m.pose.y, h.heading = m.pose.heading, h.res = m.res, h.nx = m.nx, h.ny = m.ny, h.x0 = m.x0, h.y0 = m.y0, h.chunk_bytes = uint32_t(3 * n);
    h.views_count = 4;
    for (uint32_t i = 0; i < 4; ++i) h.views[i].view = h.views[i].camera = i, h.views[i].yaw = float(kViews[i] * kRad), h.views[i].half_fov = float(50 * kRad), h.views[i].t_ns = m.t_ns, h.views[i].ok = true;
    if (!s.shelf.open(s.shelf_name.c_str()) || !s.shelf.put(h.seq, h.t_ns, s.cells.data(), h.chunk_bytes)) {
        if (s.tries++ % 100 == 0) std::fprintf(stderr, "[%s] no shelf %s: another writer has it?\n", ChairWorld::kNodeName, s.shelf_name.c_str());
        return;
    }
    ++s.maps;
    node.broadcast_map_out_map(h);
}

void send_state(ChairWorld& node, ChairWorldState& s, uint64_t now) {
    const auto& w = *s.world;
    WorldState m{};
    m.seq = ++s.states, m.t_ns = now, m.anchored = w.anchored(), m.maps = s.maps, m.no_pose = w.no_pose();
    put(m.name, s.name);
    if (w.anchored()) {
        const ::chair::Pose2 g = w.goal();
        m.epoch = w.map().epoch, m.goal_x = g.x, m.goal_y = g.y, m.goal_heading = g.heading;
        m.leg = uint32_t(w.leg()), m.legs = uint32_t(w.legs()), m.arrived = w.arrived(), m.x = float(w.body().x), m.y = float(w.body().y), m.heading = float(w.body().h);
        m.people = uint32_t(w.people()), m.nearest = float(std::min(99.0, w.watch().nearest)), m.least = float(std::min(99.0, w.least()));
        const auto& broken = w.watch().times;
        for (size_t i = 0; i < broken.size(); ++i) (i == size_t(::chairloop::Broken::near) ? m.near : m.broken) += uint32_t(broken[i]);
        if (!w.watch().found.empty()) put(m.what, ::chairloop::broken_name(w.watch().found.back().what));
    }
    node.broadcast_state_out_state(m);
}
}  // namespace

void ChairWorld::init(ChairWorldState& s) {
    const auto cfg = ::theia::runtime::get_config().node(kNodeName);
    s.name = cfg.str("world", "sidewalk"), s.shelf_name = cfg.str("shelf", ::ground::kShelf), s.asks = cfg.boolean("asks", false);
    s.full_ns = now_ns() + uint64_t(cfg.u32("empty_ms", 0)) * 1000000;
    s.world = std::make_unique<::chairworld::LiveWorld>(s.name, cfg.f64("density", 0.1), cfg.u32("seed", 1), cfg.f64("look_ms", 55));
    if (!s.world->ok()) { std::fprintf(stderr, "[%s] no world '%s': nothing is sent\n", kNodeName, s.name.c_str()); return; }
    std::fprintf(stderr, "[%s] a DRAWN world, '%s': nothing here was seen by a camera\n", kNodeName, s.name.c_str());
    pg_join<PoseOdom>();
    pg_join<DrivePermit>();
    pg_join<DrivePlan>();
    ::theia::runtime::send_after(::theia::runtime::process_timers(), kTickMs, *this, "tick");
}

void ChairWorld::handle_info(const char* info, ChairWorldState& s) {
    if (!info || std::strcmp(info, "tick") != 0) return;
    ::theia::runtime::send_after(::theia::runtime::process_timers(), kTickMs, *this, "tick");
    const uint64_t now = now_ns();
    if (s.world->tick(now)) {
        broadcast_tracks_out_set(::chair::to(s.world->tracks(), ++s.sets, true));
        send_map(*this, s, now);
    }
    if (s.asks) {
        const ::chairworld::Said q = s.world->person(now);
        if (q.kind != ::chair::WishKind::none) {
            Wish w{};
            w.seq = ++s.wishes, w.t_ns = now, w.valid_ms = 2000, w.source = 1, w.kind = decltype(w.kind)(q.kind), w.x = q.at.x, w.y = q.at.y, w.heading = q.at.heading, w.has_heading = q.has_heading;
            broadcast_wish_out_wish(w);
        }
    }
    // who comes near, step by step: for whoever asks later how it came about
    if (s.world->anchored() && s.world->watch().nearest < 0.3) {
        const auto& b = s.world->body();
        std::fprintf(stderr, "[%s] near %.3f s  gap %.3f  v %.3f w %.3f  person ahead %.2f left %.2f  own approach %d\n", kNodeName, double(now) * 1e-9, s.world->watch().nearest, b.v, b.w, s.world->near_ahead(), s.world->near_left(), int(s.world->watch().nears()));
    }
    if (now - s.state_ns >= 200000000ull) s.state_ns = now, send_state(*this, s, now);
}

void ChairWorld::handle_cast(const PoseOdom& m, ChairWorldState& s) { s.world->pose(::chair::from(m)); }
void ChairWorld::handle_cast(const DrivePermit& m, ChairWorldState& s) { s.world->permit(::chair::from(m)); }
void ChairWorld::handle_cast(const DrivePlan& m, ChairWorldState& s) { s.world->plan(::chair::from(m)); }

}  // namespace ara::chairworld
