# Console

Run `wyrit console` to manage your Wyrit install. Run `wyrit demo` to try the same pages with fictional servers, credentials, worklets, and runs. Changes in the demo apply to its temporary data.

![Wyrit console tour](media/console-tour.gif)

## Status line and Overview

The status line stays at the top. Read the pill first, then check how many servers are connected, how many can write, what needs attention, and when the last run ended. Hover over the last run time for the exact time. The console refreshes every five seconds. Use the theme buttons to follow your system or choose light or dark. On a phone, use **Console page** to move between pages.

In **Overview**, open a **Needs you** item to go to the place where you can act. Select a count to open filtered **Runs**. Use **Pause** to hold the **Live activity** list while you read it. Press it again to resume.

## Servers

Check each server's write block. **Writes blocked** means every agent can only read. **Writes allowed on N tools** shows which tools can write when there are three or fewer. **Writes allowed** means the server's write tools can write.

Use **Change** to edit the server default or the setting for one tool. **Save write settings** asks for confirmation when the change allows writes. Check the server and tool names, then select **Allow writes on N tools**. The setting applies on the agents' next request. Blocking writes saves without confirmation. Select **Undo** within 10 seconds to restore the old settings. Undo asks for confirmation if it would allow writes again.

Use **Add server**, **Edit**, and **Test** to set up a connection. Use **More** to enable or disable a server or to remove it. Read the removal dialog before confirming. Select **Reload** after editing `wyrit.toml` outside the console.

Open **From your apps** to see app server names, sources, and connection status. Change the connection in the app shown on the row. **Not used yet** means Wyrit has yet to load those settings in an app session. **Not running** means its reported sessions have stopped or expired. On a supported app server, use **Mark read-only** for one tool or select several and use **Mark the selected tools read-only**. The change applies on the app's next request to Wyrit.

## Credentials

Review stores, credential references, and the servers using each reference. Choose **Test** to check a reference. Use a writable store to add a credential and **Rotate** to replace its value. For a read-only store, make changes at the source. To remove a credential from a writable store, open its **More** menu and read the server and header references in the confirmation dialog. See [Credentials](CREDENTIALS.md) for store setup.

## Tools and writes

Check **Writes by server** or use **Change** to edit write permissions. Under **Tools agents see**, search by tool name and use **Show** or **Hide** to change visibility.

Under **Limits**, set values for **All servers** or for an individual server. The form shows the current value and lets you clear an override to use the default.

- **Time limit per run (seconds)** limits the whole script.
- **Time limit per call (seconds)** limits an individual tool call.
- **Most tool calls per run** caps how many calls a script can make.
- **Largest result (KB)** caps how much data a tool can return to a script.

## Worklets

Open a worklet in the review queue. Check **Source**, **Input schema**, **Tools**, and **Recorded steps** when present. Enter **Your name for the record** and select **Approve** or **Reject**. Approved worklets are available to agents by name. Use the library to check run history, retire a worklet, or restore it for review.

![Reviewing recorded steps and approving a worklet](media/worklet-review.gif)

## Runs

Filter by outcome, server, tool, worklet, run ID, period, or group. Use **Apply filters** to show results and **Clear filters** to reset. Expand a row to see its source when retained, individual calls, and the **Run record**. Use **Pause feed** to hold the list while you read. If a call shows **Outcome unknown**, check the system it called before retrying.

Select **Save as worklet** on a run with suitable retained source. For several runs, select their checkboxes and choose **Make a worklet**. With a connected app session, use **Start recording** and **Stop recording**. Choose **Open recording** to read the recorded steps, candidate inputs, and worklet draft.

![Opening a finished recording and reading its draft](media/recording.gif)

Under **Activity and history**, choose the activity window and open **Tool activity**, **Limits hit and writes blocked**, or **Server history**. Use **Capture settings** to manage how long Wyrit keeps generated code or tool arguments and results.

## MCPxy pairing

Pair an optional MCPxy endpoint with **MCPxy address**, **Upstream name**, and **Credential for MCPxy**. Use a test upstream with read-only credentials and keep MCPxy's write blocking on. The live check sends the selected write once. Choose a write that is safe to send to that test upstream. Review the discovery, read, write, and sandbox results. Use the links in **Latest live check** to open the related runs.
