# Phase 52 handoff

[How-to guides](how-to/README.md) contains eleven task guides. The README and quickstart link to the index. The guide order puts credential storage before adding an HTTPS server and run inspection before worklet recording.

Commands and flags were checked against the CLI parsers. Console labels were checked against the shipped assets. The documentation test checks the index, guide structure, regular file type, and voice rules. The existing Markdown link test covers every guide.

## Limits reflected in the guides

- Setup needs existing MCP settings files to detect Claude Desktop or Cursor. App servers that use app-managed sign-in or unsupported transports are outside the import flow.
- The console can mark eligible app tools read-only. App tools marked destructive remain writes. The write permission guide covers servers configured in Wyrit.
- Read-only credential stores are updated at their source. The console can refresh its connections, and separate MCP hosts need a restart after rotation.
- The troubleshooting guide points to the app logs, the launching terminal, and server reasons in the console. Wyrit does not provide a separate application log file.
- Harbor and Cedar are fictional examples. The Harbor HTTPS example needs a real endpoint and a stored credential to pass a live connection test.

## Verification

`PYTHONPATH=src python3 -m unittest discover -s tests -p test_doc_links.py` passed all three documentation tests.

`PYTHONPATH=src python3 -m unittest discover -s tests` ran 247 tests with 42 skips and no failures.
