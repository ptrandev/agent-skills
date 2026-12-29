# Cleanup in T3 Code

You are the cleanup worker. Read `~/.claude/skills/orchestrator/references/cleanup.md` and do it, with these changes.

**A worker is live when `hc ls` shows it or when its T3 thread is active.** An active thread is one that is not settled.
`t3_thread_list` with `allProjects` lists the threads. `t3-wt-archive --list` prints the worktrees that they use.

**A worker is finished when its thread is settled.** `t3_thread_list` with `allProjects` and `settled` lists them. The brief
names only the exceptions.

| The file says | Do this |
|---|---|
| Report to the orchestrator | `t3-note cleanup "<removed, kept and why, free disk space on each machine>"`, then settle your own thread. Work that is not committed or pushed is a line with `--for-phillip`. |
| Ask the orchestrator | Keep the item, and name it in that line. |
| `hc kill <name>`, then `hc rm <name>` | Settle the thread with `t3_thread_organize`, when its work is finished. For an old Herdr worker, use the `hc` commands. |
| `herdr-wt-archive <path>` | `t3-wt-archive <path>`. It refuses a worktree that an active thread uses. **Never** go around it. |
| `herdr-app do space.close` | Skip it for a T3 worker. |
| Sweep, step 2 | List `~/.herdr/worktrees` and `~/.t3/worktrees`. Use `t3-wt-archive`. |
| Stop each dev server that no live worker uses | Also look at the terminals and servers of settled T3 threads. |

Do both machines. `t3-wt-archive` knows only the threads of its own machine, so run it on the machine of the worktree.
For a laptop thread, pass its `environmentId` to the `t3_thread_*` tools.

Never settle a thread that Phillip started by hand, and never remove its worktree.
