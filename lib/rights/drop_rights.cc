// The supervisor hands CAP_SYS_NICE on to every child. The chair's processes need no capability, and while one holds any, the check
// after an update (deploy/ai64/health, which has none) cannot see which program it is and which port it holds: every update would go back.
// A process whose node gets a scheduler in the tree (`sched`: the supervisor then says so in THEIA_NODE_CFG) keeps what it was given.
// Before main, on the main thread: rights belong to a thread, /proc/PID shows the main one's, and later threads inherit them.
#include <linux/capability.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>

__attribute__((constructor)) static void drop_rights() {
    const char* cfg = std::getenv("THEIA_NODE_CFG");
    if (cfg && std::strstr(cfg, "sched:")) return;
    __user_cap_header_struct who{_LINUX_CAPABILITY_VERSION_3, 0};
    __user_cap_data_struct none[_LINUX_CAPABILITY_U32S_3] = {};
    if (::prctl(PR_CAP_AMBIENT, PR_CAP_AMBIENT_CLEAR_ALL, 0, 0, 0) != 0 || ::syscall(SYS_capset, &who, none) != 0)
        std::fprintf(stderr, "drop_rights: %s; this process keeps its capabilities\n", std::strerror(errno));
}
