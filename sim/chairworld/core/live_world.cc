#include "sim/chairworld/core/live_world.hh"

#include <algorithm>
#include <cmath>

#include "chair/numbers.hh"

namespace chairworld {
namespace {
constexpr uint64_t kStep = 10000000;                             // ns
constexpr uint64_t kSecond = 1000000000ull;
double apart(const chair::Pose2& a, const chairloop::Body& b) { return std::hypot(a.x - b.x, a.y - b.y); }
}  // namespace

LiveWorld::LiveWorld(const std::string& world, double density, uint64_t seed, double look_ms) : world_(chairloop::make_world(world, density, seed, 0.2)), seed_(seed) {
    delays_.look = look_ms;
    sees_ = chairloop::make_truth(delays_, seed_);
    if (world_) body_ = world_->start;
}

chair::Pose2 LiveWorld::to_world(const chair::Pose2& p) const {
    const double c = std::cos(turn_.heading), s = std::sin(turn_.heading);
    return {turn_.x + p.x * c - p.y * s, turn_.y + p.x * s + p.y * c, chair::wrap(p.heading + turn_.heading)};
}
chair::Pose2 LiveWorld::to_odom(const chair::Pose2& p) const {
    const double c = std::cos(turn_.heading), s = std::sin(turn_.heading), x = p.x - turn_.x, y = p.y - turn_.y;
    return {x * c + y * s, -x * s + y * c, chair::wrap(p.heading - turn_.heading)};
}

void LiveWorld::pose(const chair::PoseAt& p) {
    if (!world_ || !p.t_ns || (anchored_ && p.epoch == pose_.epoch && p.t_ns <= pose_.t_ns)) return;
    if (!anchored_ || p.epoch != pose_.epoch) {                  // the chair is where it was in the world, whatever the new frame calls it
        turn_.heading = chair::wrap(body_.h - p.p.heading);
        const double c = std::cos(turn_.heading), s = std::sin(turn_.heading);
        turn_.x = body_.x - (p.p.x * c - p.p.y * s), turn_.y = body_.y - (p.p.x * s + p.p.y * c);
        if (!anchored_) t0_ns_ = p.t_ns;
        else sees_ = chairloop::make_truth(delays_, seed_);      // pictures of the old frame fit no more
        anchored_ = true;
        map_ = {}, tracks_ = {};
    }
    pose_ = p;
    const chair::Pose2 w = to_world(p.p);
    body_ = {w.x, w.y, w.heading, double(p.v), double(p.w)};
    moved_ = true;
}

bool LiveWorld::tick(uint64_t now) {
    if (!world_ || !anchored_) return false;
    if (!step_ns_ || now > step_ns_ + kSecond) step_ns_ = now;   // it was held up: no catching up
    for (; step_ns_ + kStep <= now; step_ns_ += kStep) world_->step(body_, double(kStep) * 1e-9);
    if (moved_) judge(now), moved_ = false;
    if (now - look_ns_ >= uint64_t(delays_.look_every * 1e6)) {
        look_ns_ = now;
        // the picture is taken where the chair is known to have been: its time is the pose's
        if (pose_.t_ns > now || now - pose_.t_ns > uint64_t(chair::num::pose_age_max * 1e9)) ++no_pose_;
        else {
            chair::PoseAt p = pose_;
            p.p = {body_.x, body_.y, body_.h};
            sees_->look(p.t_ns, *world_, p);
        }
    }
    const uint64_t before = sees_->views_ns();
    chair::MapView m;
    chair::Tracks t;
    sees_->know(now, m, t);
    if (sees_->views_ns() == before || !m.valid()) return false;
    map_ = m, tracks_ = t;
    map_.pose = to_odom(m.pose);
    const double c = std::cos(turn_.heading), s = std::sin(turn_.heading);
    for (uint32_t i = 0; i < tracks_.n; ++i) {
        chair::Track& q = tracks_.t[i];
        const chair::Pose2 at = to_odom({q.x, q.y, 0});
        const double vx = q.vx, vy = q.vy;
        q.x = float(at.x), q.y = float(at.y), q.vx = float(vx * c + vy * s), q.vy = float(-vx * s + vy * c);
    }
    return true;
}

void LiveWorld::judge(uint64_t now) {
    watch_.tick(double(now - std::min(now, t0_ns_)) * 1e-9, now, *world_, body_, true, permit_, plan_);
    least_ = std::min(least_, watch_.nearest);
    world_->around(body_.x, body_.y, 1e6, people_);
    double least = 1e9;                                          // who is nearest to its outline, seen from the chair
    for (const auto& m : people_) {
        const double dx = m.x - body_.x, dy = m.y - body_.y, c = std::cos(body_.h), s = std::sin(body_.h), x = dx * c + dy * s, y = -dx * s + dy * c;
        const double d = std::hypot(std::max({x - chair::num::hull_front, -chair::num::hull_rear - x, 0.0}), std::max(std::fabs(y) - chair::num::hull_side, 0.0)) - m.half;
        if (d < least) least = d, near_ahead_ = x, near_left_ = y;
    }
    if (std::fabs(body_.v) > 0.03) stands_ns_ = 0;
    else if (!stands_ns_) stands_ns_ = now;
    const double stood = stands_ns_ ? double(now - stands_ns_) * 1e-9 : 0;
    if (leg_ + 1 < world_->route.size()) {
        if (apart(world_->route[leg_], body_) < 1.2) ++leg_;
        return;
    }
    const chair::Pose2& last = world_->route.back();
    switch (world_->end) {
        case chairloop::End::reach: arrived_ = arrived_ || body_.x >= world_->finish_x || apart(last, body_) < 0.5; break;
        case chairloop::End::pose: arrived_ = stood > 1 && apart(last, body_) < 0.06 && std::fabs(chair::wrap(last.heading - body_.h)) < 0.061; break;
        case chairloop::End::hand_over: arrived_ = arrived_ || (stood > 3 && std::hypot(body_.x - world_->start.x, body_.y - world_->start.y) > 8); break;
    }
}

Said LiveWorld::person(uint64_t now) {
    Said s;
    if (!anchored_ || arrived_ || now - t0_ns_ < uint64_t((world_->settle + 3) * 1e9) || now - said_ns_ < kSecond) return s;
    const bool fresh = permit_.fresh(now), last = leg_ + 1 == world_->route.size();
    const bool park = world_->end == chairloop::End::pose && last;
    const auto where = [&] { s = {park ? chair::WishKind::park : chair::WishKind::goal, goal(), park}; said_leg_ = leg_; };
    gave_ns_ = fresh && permit_.command == chair::Command::hand_over ? (gave_ns_ ? gave_ns_ : now) : 0;
    if (said_leg_ != leg_) where();
    else if (fresh && permit_.command == chair::Command::wait && permit_.reason == chair::Reason::asked) s.kind = chair::WishKind::yes;
    else if (gave_ns_ && now - gave_ns_ > kSecond && world_->end != chairloop::End::hand_over) s.kind = chair::WishKind::go;
    else if (fresh && !permit_.has_goal && permit_.command != chair::Command::hand_over && now - said_ns_ > 3 * kSecond) where();      // it has not heard, or has forgotten
    if (s.kind != chair::WishKind::none) said_ns_ = now;
    return s;
}

}  // namespace chairworld
