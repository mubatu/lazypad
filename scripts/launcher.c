// Main executable of Lazypad.app.
//
// Starts the Python server as a child process and waits for it. Running it as a
// child (instead of replacing this process) keeps Lazypad.app as the
// "responsible" app, so the Accessibility permission is granted to Lazypad
// rather than to Python.

#include <errno.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
static pid_t child = 0;

static void forward(int sig) {
    if (child > 0) kill(child, sig);
}

int main(void) {
    char exe[PATH_MAX], real[PATH_MAX];
    uint32_t size = sizeof(exe);
    if (_NSGetExecutablePath(exe, &size) != 0 || !realpath(exe, real)) return 1;

    // Contents/MacOS/Lazypad -> Contents/Resources/repo-path
    char cfg[PATH_MAX];
    snprintf(cfg, sizeof(cfg), "%s/../Resources/repo-path", dirname(real));
    FILE *f = fopen(cfg, "r");
    if (!f) return 1;
    char repo[PATH_MAX] = {0};
    if (!fgets(repo, sizeof(repo), f)) { fclose(f); return 1; }
    fclose(f);
    repo[strcspn(repo, "\r\n")] = 0;

    if (chdir(repo) != 0) return 1;
    char python[PATH_MAX];
    snprintf(python, sizeof(python), "%s/.venv/bin/python", repo);

    char *args[] = {python, "-m", "lazypad", NULL};
    signal(SIGTERM, forward);
    signal(SIGINT, forward);
    signal(SIGHUP, forward);
    if (posix_spawn(&child, python, NULL, NULL, args, environ) != 0) return 1;

    int status = 0;
    while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
