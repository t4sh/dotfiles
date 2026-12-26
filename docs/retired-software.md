# Retired software

Hermes, DevToys, Stability Matrix, CDRViewer and Gifski were retired from the
managed setup. Existing app data remains user-owned.

Grok Build uses the existing Cursor compatibility profile and managed rule and
preference paths. The Homebrew `cursor` cask is retired; `grok-build-app` is
active and Windows retains the `Anysphere.Cursor` package identity. Use
`make grok-build-extensions` or `dot extensions -Editor grok-build` on Windows.
The old Cursor Make targets remain compatibility aliases.

Package captures and managed updates exclude the retired apps. Whole-machine
updates on Windows reject installed retired packages. The old Windows Hermes
shortcut fails closed; former runtime procedures are historical.
