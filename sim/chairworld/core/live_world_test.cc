// The live world round a chair whose odometry frame lies elsewhere and turned: map and tracks must say the same as the world does.
#include <cmath>
#include <cstdio>

#include "sim/chairworld/core/live_world.hh"

static int bad = 0;
#define CHECK(x) do { if (!(x)) ++bad, std::printf("%s:%d: %s\n", __FILE__, __LINE__, #x); } while (0)

int main() {
    using namespace chairworld;
    CHECK(!LiveWorld("nowhere", 0, 1, 55).ok());

    auto world = chairloop::make_world("sidewalk", 0, 1, 0);
    LiveWorld w("sidewalk", 0, 1, 55);
    CHECK(w.ok() && !w.tick(1000000000));
    uint64_t now = 5000000000ull;
    const auto at = [&](double x, double y, double h, uint32_t epoch, double v = 0) { chair::PoseAt p; p.t_ns = now, p.epoch = epoch, p.p = {x, y, h}, p.v = float(v); return p; };
    w.pose(at(100, -50, 2.0, 7));
    int maps = 0;
    uint64_t t = 0;
    for (int k = 0; k < 100; ++k, now += 10000000) {
        if (k % 2 == 0) w.pose(at(100, -50, 2.0, 7));
        if (!w.tick(now)) continue;
        ++maps, t = now;
        CHECK(std::hypot(w.map().pose.x - 100, w.map().pose.y + 50) < 1e-6 && std::fabs(chair::wrap(w.map().pose.heading - 2)) < 1e-6 && w.map().epoch == 7);
        CHECK(now - w.map().t_ns >= 55000000 && now - w.map().t_ns < 90000000);
    }
    CHECK(maps >= 12 && maps <= 15 && t);
    // the goal: as far and in the same direction, seen from the chair, in both frames
    const chair::Pose2 g = w.goal();
    const auto& r = world->route[0];
    CHECK(std::fabs(std::hypot(g.x - 100, g.y + 50) - std::hypot(r.x - world->start.x, r.y - world->start.y)) < 1e-6);
    CHECK(std::fabs(chair::wrap(std::atan2(g.y + 50, g.x - 100) - 2 - (std::atan2(r.y - world->start.y, r.x - world->start.x) - world->start.h))) < 1e-6);

    // the chair goes 3 m ahead, then the frame jumps: it stays where it is in the world, and the goal with it
    for (int k = 0; k <= 300; ++k, now += 10000000) w.pose(at(100 + 0.01 * k * std::cos(2.0), -50 + 0.01 * k * std::sin(2.0), 2.0, 7, 1)), w.tick(now);
    const chairloop::Body b = w.body();
    CHECK(std::fabs(std::hypot(b.x - world->start.x, b.y - world->start.y) - 3) < 1e-6);
    const double far = std::hypot(w.goal().x - (100 + 3 * std::cos(2.0)), w.goal().y - (-50 + 3 * std::sin(2.0)));
    w.pose(at(0, 0, 0, 8));
    CHECK(std::hypot(w.body().x - b.x, w.body().y - b.y) < 1e-6 && std::fabs(std::hypot(w.goal().x, w.goal().y) - far) < 1e-6);

    // people: near the chair in the world is near it in odom, too
    LiveWorld h("busy", 0.3, 2, 55);
    bool seen = false;
    now = 9000000000ull;
    for (int k = 0; k < 200; ++k, now += 10000000) {
        if (k % 2 == 0) h.pose(at(-3, 8, -1, 1));
        if (!h.tick(now)) continue;
        for (uint32_t i = 0; i < h.tracks().n; ++i) { seen = true; CHECK(std::hypot(h.tracks().t[i].x + 3, h.tracks().t[i].y - 8) < 10); }
    }
    CHECK(seen && h.people() > 0);

    // no young pose: no picture, so no map
    const uint32_t none = h.no_pose();
    for (int k = 0; k < 100; ++k, now += 10000000) h.tick(now);
    CHECK(h.no_pose() > none + 8);
    // the person says where to, once, and again when nothing came of it
    int goals = 0;
    for (int k = 0; k < 900; ++k, now += 10000000) {
        if (k % 2 == 0) h.pose(at(-3, 8, -1, 1));
        h.tick(now), goals += h.person(now).kind == chair::WishKind::goal;
    }
    CHECK(goals == 1);
    std::puts(bad ? "FAILED" : "all right");
    return bad != 0;
}
