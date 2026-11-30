# Console

Run `wyrit console` to manage the installed host. Run `wyrit demo` to explore with fictional data.

## Overview

See connected servers, today's runs, recent activity, and **Needs you**. Select a count or attention item to open the related page or filtered Runs feed.

![Overview, a failed run, worklet review, and credential inventory](media/console-tour.gif)

## Runs

Filter by outcome, server, capability, worklet, time period, or run ID. Select **Apply filters** to combine filters. Expand a run to see retained source, individual calls, and ledger evidence. Select **Pause feed** to keep the current rows in view. If a call has an unknown outcome, check the downstream system before retrying.

Select a successful run with retained source to save it as a worklet. To use several runs, select their checkboxes and choose **Make a worklet**. With a connected MCP session, use **Start recording** and **Stop recording**. Select a finished recording and choose **Open recording** to read its steps and draft.

![Opening a finished recording and reading its draft](media/recording.gif)

## Servers

Add, edit, test, enable, or remove downstream servers. Use credential references for HTTPS headers. App servers appear after the app connects to Wyrit. The Servers page shows their source, discovered tools, and write policy from the latest observation. Change these servers in the app that owns them. **Reload file** picks up changes made outside this console.

## Capabilities and policy

Search discovered tools by name and inspect their schemas. Set which tools the agent can see and which writes Wyrit allows. Set global or server limits for time, call count, and output size. Use the activity window to inspect recent policy and capability events.

## Credentials

See configured stores, references, and the servers using them. Test references and add or rotate values in writable stores. Manage values in read-only stores at the source. See [Credentials](CREDENTIALS.md) for setup and migration.

## Worklets

Open the review queue to inspect proposed source, inputs, capabilities, and any recording. Enter an operator label and select **Approve** or **Reject**. The library shows approved worklets and their run statistics. Use it to retire worklets or restore retired ones for review.

![Reviewing recorded steps and approving a worklet](media/worklet-review.gif)

## MCPxy

Pair an HTTPS MCPxy endpoint using its base URL, upstream slug, and credential store reference. Use a test upstream with read-only credentials and keep MCPxy's write deny policy enabled. The live check dispatches the selected write once. Choose a write that is safe to dispatch against the test upstream.

Run the check to inspect discovery, reads, write denial, and guest isolation. Open the linked run records to inspect the results.
