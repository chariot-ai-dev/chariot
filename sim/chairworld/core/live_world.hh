// live_world.hh: a drawn world that goes on in real time round a chair that is driven by somebody else: the controller, or its simulator. Pure: no clock,
// no Theia. The pose comes in, in the odometry frame; what perception would know of the world comes out, in the same frame.
#pragma once
#include <memory>
#include <string>
#include <vector>

#include "chair/chair.hh"
#include "loop/stages.hh"
#include "loop/watch.hh"
#include "loop/world.hh"

namespace chairworld {

struct Said { chair::WishKind kind = chair::WishKind::none; chair::Pose2 at; bool has_heading = false; };      // a person's wish; `at` in odom

class LiveWorld {
public:
    // false from ok(): no such world
    LiveWorld(const std::string& world, double density, uint64_t seed, double look_ms);
    bool ok() const { return world_ != nullptr; }

    void pose(const chair::PoseAt&);                             // the chair's estimate. The first one of an epoch says where the world lies
    void permit(const chair::Permit& p) { permit_ = p; }
    void plan(const chair::Plan& p) { plan_ = p; }
    // A hundred times a second. true: a picture's work is done, map() and tracks() are new.
    bool tick(uint64_t now_ns);

    const chair::MapView& map() const { return map_; }           // its pointers hold until the next tick
    const chair::Tracks& tracks() const { return tracks_; }
    Said person(uint64_t now_ns);                                // what a person would say now who wants to get there; none most of the time

    bool anchored() const { return anchored_; }
    chair::Pose2 goal() const { return to_odom(world_->route[leg_]); }
    size_t leg() const { return leg_; }
    size_t legs() const { return world_->route.size(); }
    bool arrived() const { return arrived_; }
    const chairloop::Body& body() const { return body_; }        // in the drawn world's frame
    const chairloop::Watch& watch() const { return watch_; }
    double least() const { return least_; }
    double near_ahead() const { return near_ahead_; }           // m, in the chair's own frame: the person who is nearest to it
    double near_left() const { return near_left_; }
    size_t people() const { return people_.size(); }
    uint32_t no_pose() const { return no_pose_; }

private:
    chair::Pose2 to_world(const chair::Pose2&) const;
    chair::Pose2 to_odom(const chair::Pose2&) const;
    void judge(uint64_t now_ns);

    std::unique_ptr<chairloop::World> world_;
    chairloop::Delays delays_;
    uint64_t seed_;
    std::unique_ptr<chairloop::Perception> sees_;
    chairloop::Watch watch_;
    chairloop::Body body_;
    chair::PoseAt pose_;
    chair::Permit permit_;
    chair::Plan plan_;
    chair::MapView map_;
    chair::Tracks tracks_;
    std::vector<chairloop::Person> people_;
    chair::Pose2 turn_;                                          // odom -> world: first turned by turn_.heading, then moved
    bool anchored_ = false, arrived_ = false, moved_ = false;
    size_t leg_ = 0, said_leg_ = size_t(-1);
    double least_ = 1e9, near_ahead_ = 0, near_left_ = 0;
    uint64_t t0_ns_ = 0, step_ns_ = 0, look_ns_ = 0, said_ns_ = 0, stands_ns_ = 0, gave_ns_ = 0;
    uint32_t no_pose_ = 0;
};

}  // namespace chairworld
