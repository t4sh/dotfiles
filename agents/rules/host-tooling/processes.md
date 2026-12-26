# Background process ownership

Load before starting or managing servers, watchers, or other task background processes.

When you start a server, watcher, or other background process, keep its process or session handle. Use that handle to stop it when the task finishes or is interrupted. If the user still needs it for a preview, monitoring, or handoff, leave it running and tell them how to stop it. Only stop processes you can identify as started by this task.
