// macOS only. Record execution identity at launch and use the kernel's
// version-checked signal path after independent ownership and approval checks.
#include <bsm/libbsm.h>
#include <errno.h>
#include <inttypes.h>
#include <libproc.h>
#include <limits.h>
#include <mach/mach.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

static int read_token(pid_t pid, audit_token_t *token) {
    mach_port_t task = MACH_PORT_NULL;
    if (task_name_for_pid(mach_task_self(), pid, &task) != KERN_SUCCESS)
        return 0;
    mach_msg_type_number_t count = TASK_AUDIT_TOKEN_COUNT;
    kern_return_t result = task_info(task, TASK_AUDIT_TOKEN, (task_info_t)token, &count);
    mach_port_deallocate(mach_task_self(), task);
    return result == KERN_SUCCESS && count == TASK_AUDIT_TOKEN_COUNT &&
           audit_token_to_pid(*token) == pid && audit_token_to_euid(*token) == geteuid();
}

static int keep(const char *reason) {
    fprintf(stderr, "Keep: %s\n", reason);
    return 1;
}

int main(int argc, char **argv) {
    int record = argc == 3 && strcmp(argv[1], "record") == 0;
    int stop = argc == 4 && strcmp(argv[1], "stop") == 0;
    if (!record && !stop && !(argc == 4 && strcmp(argv[1], "check") == 0)) {
        fputs("Usage: macos-process record PID | check PID RECEIPT | stop PID RECEIPT\n", stderr);
        return 2;
    }
    char *end;
    errno = 0;
    long value = strtol(argv[2], &end, 10);
    if (errno || *end || value <= 1 || value > INT_MAX || value == getpid())
        return keep("invalid target");
    pid_t pid = (pid_t)value;

    char boot[64] = {0};
    size_t size = sizeof boot;
    struct rusage_info_v0 usage = {0};
    audit_token_t before, live;
    // Bracket the PID lookup. An exit or exec during the read invalidates it.
    if (sysctlbyname("kern.bootsessionuuid", boot, &size, NULL, 0) ||
        size < 2 || size > sizeof boot || boot[size - 1] || !boot[0] ||
        !read_token(pid, &before) ||
        proc_pid_rusage(pid, RUSAGE_INFO_V0, (rusage_info_t *)&usage) ||
        !usage.ri_proc_start_abstime || !read_token(pid, &live) ||
        audit_token_to_pidversion(before) != audit_token_to_pidversion(live))
        return keep("process identity unavailable or changed");

    char receipt[128];
    int length = snprintf(receipt, sizeof receipt, "%s:%d:%" PRIu64 ":%d",
                          boot, pid, usage.ri_proc_start_abstime, audit_token_to_pidversion(live));
    if (length <= 0 || (size_t)length >= sizeof receipt)
        return keep("invalid process identity");
    if (record) {
        puts(receipt);
        return 0;
    }
    if (strcmp(receipt, argv[3]) != 0)
        return keep("launch receipt differs");
    // A PID can be reassigned after comparison. Bind TERM to this execution.
    if (stop && proc_signal_with_audittoken(&live, SIGTERM) != 0)
        return keep("kernel refused the stop");
    puts(stop ? "TERM sent, verify exit" : "Identity matches");
    return 0;
}
