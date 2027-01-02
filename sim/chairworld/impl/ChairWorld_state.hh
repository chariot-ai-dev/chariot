#pragma once
#include <memory>
#include <vector>

#include "ground/map_shelf.hh"
#include "sim/chairworld/core/live_world.hh"

namespace ara::chairworld {
struct ChairWorldState {
    std::unique_ptr<::chairworld::LiveWorld> world;
    ::ground::MapWriter shelf;
    std::string shelf_name, name;
    std::vector<uint8_t> cells = std::vector<uint8_t>(::ground::shelf::kBytes);
    bool asks = false;
    uint32_t maps = 0, sets = 0, wishes = 0, states = 0, tries = 0;
    uint64_t state_ns = 0, full_ns = 0;             // full_ns: before it every cell is sent as unseen
};
}  // namespace ara::chairworld
