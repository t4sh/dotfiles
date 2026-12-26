export DOTFILES_PUBLIC_SNAPSHOT := 1
.DEFAULT_GOAL := help

ifeq ($(OS),Windows_NT)
include windows.mk
else

.PHONY: skills-runtime skills-engine skills-engine-check skills-browser skills-browser-check brew-base
.PHONY: agent-clients-check agent-clients-generate agent-evals test-agent-fixtures
.PHONY: agent-drift agent-compare agent-link-check
agent-drift: agent-link-check rules-audit agent-clients-check skills ## Check local rulebook, client and skill drift on demand

agent-link-check:
	@test "$$HOME/.agents" -ef "$(CURDIR)/agents" || { echo "~/.agents does not resolve to this checkout's agents directory" >&2; exit 1; }

agent-compare: ## Compare graded client results from CSV on stdin (see agents/CLIENTS.md)
	@python3 -B scripts/compare-agent-evals.py

agent-clients-generate: ## Regenerate native always-on imports from the shared rulebook
	@python3 scripts/gen-agent-imports.py

agent-clients-check: ## Check instruction bridges; runtime evidence is in agents/CLIENTS.md
	@python3 scripts/gen-agent-imports.py --check
	@bash scripts/check-agent-clients.sh

agent-evals: rules-audit test-agent-fixtures ## Check rule budgets, imports and startup behavior offline

test-agent-fixtures:
	@python3 -B tests/test_claude_rulebook.py
	@python3 -B tests/test_agent_imports.py
	@python3 -B tests/test_agent_compare.py

.PHONY: keychain-list keychain-check
keychain-list: ## List configured Keychain references without reading passwords
	@python3 scripts/check-keychain-profiles.py --list

keychain-check: ## Check Keychain item presence only; no password or API access
	@python3 scripts/check-keychain-profiles.py

.PHONY: context7 context7-check claude-mcp claude-mcp-check
.PHONY: figma-check figma-api-check
figma-check: ## Check the dedicated Figma REST API token without displaying it
	@bin/figma-env --check

figma-api-check: ## Make one read-only Figma request; hide token and account data
	@bin/figma-env -- python3 scripts/check-figma-api.py

context7: ## Wire Grok Build, Zed, VS Code and Claude Code to the dedicated Context7 secret (Mac)
	@bin/context7-mcp --check
	@python3 scripts/context7-clients.py setup

context7-check: ## Check Context7 credential/runtime and all four client configurations
	@bin/context7-mcp --check
	@python3 scripts/context7-clients.py check

claude-mcp: ## Wire Claude Code to Paper, brilliant and GitHub (gh keyring token) (Mac)
	@bin/github-mcp-headers --check
	@python3 scripts/claude-mcp-servers.py setup

claude-mcp-check: ## Check gh token availability and Claude Code Paper/brilliant/GitHub wiring
	@bin/github-mcp-headers --check
	@python3 scripts/claude-mcp-servers.py check


.PHONY: all help link unlink brew brew-without-mas brew-core brew-apps node brew-npm brew-mas brew-check brewfile-audit shims macos macos-user macos-dry-run macos-check touch-id-sudo touch-id-sudo-check dock terminal services services-check restore-apps restore-canary restore-shottr post-vault backup backup-canary backup-shottr audit-apps apps-drift hooks hooks-check ssh-setup skills-audit skills skills-update skills-manifest secrets-backup secrets-backup-legacy secrets-compat-fixtures secrets-mount secrets-mount-legacy secrets-health secrets-manifest secrets-restore secrets-restore-apply secrets-pass secrets-pass-import upgrade rules-audit default-apps default-apps-check capture-default-apps doctor verify-bootstrap docs-audit

export DOTFILES := $(CURDIR)
APP_GROUPS ?= all
export APP_GROUPS

.PHONY: app-groups setup-status
app-groups: ## List optional app groups and the current APP_GROUPS selection
	@python3 scripts/app_groups.py list

setup-status: ## Read-only setup report with deferred steps and next commands
	@bash scripts/setup-status.sh


.PHONY: restore-codex-rtk codex-rtk-check restore-claude-rtk claude-rtk-check restore-claude-settings claude-settings-check
restore-codex-rtk: ## Merge the RTK PreToolUse hook into Codex user hooks
	@python3 scripts/rtk-hook.py restore --client codex
	@python3 scripts/rtk-hook.py check --client codex

codex-rtk-check: ## Check Codex has exactly one current RTK hook
	@python3 scripts/rtk-hook.py check --client codex

restore-claude-rtk: ## Merge the RTK PreToolUse hook into Claude Code user settings
	@python3 scripts/rtk-hook.py restore
	@python3 scripts/rtk-hook.py check

claude-rtk-check: ## Check Claude Code has exactly one current RTK hook
	@python3 scripts/rtk-hook.py check

restore-claude-settings: ## Merge saved Claude Code attribution and skill listing overrides
	@python3 scripts/claude-settings.py restore
	@python3 scripts/claude-settings.py check

claude-settings-check: ## Check Claude Code attribution against the saved snapshot
	@python3 scripts/claude-settings.py check

.PHONY: restore-claude-rulebook claude-rulebook-check
restore-claude-rulebook: ## Merge Claude Code startup load enforcement hooks (Mac)
	@if command -v claude >/dev/null 2>&1; then \
		python3 scripts/claude-rulebook.py restore && python3 scripts/claude-rulebook.py check; \
	else echo "Claude startup hooks deferred: install Claude Code, then run make restore-claude-rulebook"; fi

claude-rulebook-check: ## Check Claude Code startup load enforcement hooks
	@if command -v claude >/dev/null 2>&1; then python3 scripts/claude-rulebook.py check; \
	else echo "Claude startup hook check deferred: install Claude Code, then run make restore-claude-rulebook"; fi

.PHONY: grok-build-extensions grok-build-shell-format vscode-extensions restore-zed zed-check restore-grok-build-cli grok-build-cli-check backup-text-replacements
restore-grok-build-cli: ## Merge saved Grok Build CLI attribution preferences
	@bash scripts/restore-apps.sh --only grok-build-cli

grok-build-cli-check: ## Check Grok Build CLI attribution against the saved snapshot
	@python3 scripts/cursor-cli-settings.py check

grok-build-extensions: grok-build-shell-format ## Install the reviewed Grok Build extension set
	@bash scripts/install-grok-build-shell-format.sh ahmadalli.vscode-nginx-conf
	@grok-build --install-extension esbenp.prettier-vscode

grok-build-shell-format: ## Install the pinned Shell Format VSIX in Grok Build on macOS
	@bash scripts/install-grok-build-shell-format.sh

.PHONY: cursor-extensions cursor-shell-format restore-cursor-cli cursor-cli-check
cursor-extensions: grok-build-extensions
cursor-shell-format: grok-build-shell-format
restore-cursor-cli: restore-grok-build-cli
cursor-cli-check: grok-build-cli-check

vscode-extensions: ## Apply the verified formatter version; upstream 7.2.8 is broken
	@code --install-extension foxundermoon.shell-format@7.2.5 --force

restore-zed: ## Restore only Zed settings and keymap with the running-app gate
	@bash scripts/restore-apps.sh --only zed

.PHONY: restore-elyx
restore-elyx: ## Restore the portable Elyx editor preferences after first launch
	@bash scripts/restore-apps.sh --only elyx

zed-check: ## Check Zed settings, keymap, declared extensions and theme assets
	@python3 scripts/check-zed.py

all: ## Re-apply the full existing-Mac setup, including node shims, in a fixed order
	@python3 scripts/app_groups.py list
	@$(MAKE) --no-print-directory link
	@$(MAKE) --no-print-directory rules-audit
	@$(MAKE) --no-print-directory skills-audit
	@$(MAKE) --no-print-directory brew-without-mas
	@$(MAKE) --no-print-directory shims
	@$(MAKE) --no-print-directory portless-service
	@$(MAKE) --no-print-directory skills-engine
	@$(MAKE) --no-print-directory skills-browser
	@$(MAKE) --no-print-directory browse-install
	@$(MAKE) --no-print-directory restore-codex-rtk
	@$(MAKE) --no-print-directory restore-claude-rtk
	@$(MAKE) --no-print-directory restore-claude-settings
	@$(MAKE) --no-print-directory restore-claude-rulebook
	@$(MAKE) --no-print-directory services
	@if [ "$(APP_GROUPS)" = all ]; then $(MAKE) --no-print-directory restore-apps; \
	else echo "App preference restore deferred for partial selection; settings retained. Explicit full restore: make restore-apps"; fi
	@$(MAKE) --no-print-directory dock
	@$(MAKE) --no-print-directory hooks
	@$(MAKE) --no-print-directory macos
	@echo "Setup stages finished; recovery, sign-ins and verification may remain."
	@echo "Next: make setup-status APP_GROUPS=$(APP_GROUPS)"
# macos last: defaults.sh has interactive prompts; a Ctrl-C there previously
# aborted the sequence before dock/hooks could run.
# post-vault / ssh-setup stay manual: never touch canonical key material
# before the existing secret tree has had a chance to be restored.
# terminal is NOT in `all` (would kill parent Terminal.app shell).
# default-apps, doctor, docs-audit, skills, and terminal stay manual.

help: ## Show available make targets
	@awk 'BEGIN {FS = ":.*## "; printf "Usage: make <target>\n\nTargets:\n"} /^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

restore-apps: ## Restore repo-tracked app preference snapshots
	@bash scripts/restore-apps.sh

.PHONY: sublime-check
sublime-check: ## Check Sublime helper, declared packages, theme and syntax resources
	@python3 scripts/check-sublime.py

restore-canary: ## Restore Canary Mail prefs from the secrets vault
	@bash scripts/restore-canary-vault.sh

restore-shottr: ## Restore Shottr prefs from the secrets vault
	@bash scripts/restore-shottr-vault.sh

backup-canary: ## Back up Canary Mail prefs into ~/.secrets
	@bash scripts/backup-canary-vault.sh

backup-shottr: ## Back up Shottr prefs into ~/.secrets
	@bash scripts/backup-shottr-vault.sh

.PHONY: shottr-backup backup-dato restore-dato backup-deskflow
shottr-backup: backup-shottr ## Alias for backup-shottr

backup-dato: ## Back up full Dato preferences into ~/.secrets
	@bash scripts/backup-dato-vault.sh

restore-dato: ## Restore full Dato preferences after launching Dato once
	@bash scripts/restore-dato-vault.sh

backup-deskflow: ## Back up Mac Deskflow configuration and TLS files into ~/.secrets
	@bash scripts/backup-deskflow-vault.sh

backup-text-replacements: ## Back up Mac Text Replacements into ~/.secrets
	@python3 scripts/backup-text-replacements.py

.PHONY: ssh-sockets
ssh-sockets: ## Create the local SSH connection-sharing directory
	@mkdir -p "$(HOME)/.ssh/sockets"
	@chmod 700 "$(HOME)/.ssh/sockets"

ssh-setup: ssh-sockets ## Verify/register restored GitHub auth + signing key
	@bash scripts/ssh-setup.sh

secrets-manifest: ## Install the default vault backup manifest when absent
	@umask 077; mkdir -p "$(HOME)/.dotfiles-local"; \
	if [ -e "$(HOME)/.dotfiles-local/backup.manifest" ]; then \
		echo "  ✓ backup manifest already exists (left unchanged)"; \
	else \
		cp scripts/backup-manifest.example "$(HOME)/.dotfiles-local/backup.manifest"; \
		chmod 600 "$(HOME)/.dotfiles-local/backup.manifest"; \
		echo "  ✓ installed default backup manifest → ~/.dotfiles-local/backup.manifest"; \
	fi

# After transactional secrets restore + secrets-pass-import. Soft-skips Shottr/Canary when payload
# absent. Not in `all` — requires ~/.secrets first.
post-vault: ## After secrets land: link, ssh-setup, vault app restores, restore-apps
	@bash scripts/post-vault.sh


upgrade: ## Update apps/tools and agent skills
	@topgrade


skills-audit: ## Check tracked agent skills for redistribution/license safety
	@bash scripts/audit-skill-licenses.sh --check

# Assert agents/AGENTS.md @-includes and agents/rules/*.md stay 1:1 in sync.
rules-audit: ## Check agent rule, routing, and token-budget contracts
	@bash scripts/audit-rules.sh

brewfile-audit: ## Check Brewfile consistency rules
	@bash scripts/audit-brewfile.sh --check

# Regenerate ./Skillsfile and agents/skills/README.md from agents/.skill-lock.json.
skills-manifest: ## Regenerate Skillsfile and skills README from the skill lockfile
	@python3 scripts/gen-skillsfile.py
	@python3 agents/compareskills.py

# The checked-in agents/ tree is the reproducible restore source. `make link`
# exposes it at ~/.agents; network installs are an explicit update workflow.
skills: skills-audit ## Verify the vendored global skills restored by make link
	@python3 scripts/gen-skillsfile.py --check
	@python3 agents/compareskills.py --check
	@python3 scripts/check-skill-installation.py
	@echo "  ✓ vendored skills are repo-managed at $(CURDIR)/agents/skills"
	@echo "  → upstream refresh is explicit: make skills-update"

skills-engine: ## Install or repair the pinned Impeccable engine (network if missing)
	@python3 scripts/check-skill-installation.py --install-engine

skills-engine-check: ## Check the pinned Impeccable engine without downloading
	@python3 scripts/check-skill-installation.py --engine-only

skills-browser: ## Install Fluid Functionalism audit dependencies without lifecycle scripts
	@python3 scripts/check-skill-installation.py --install-browser

skills-browser-check: ## Check Fluid Functionalism audit dependency loading offline
	@python3 scripts/check-skill-installation.py --browser-only

skills-update: ## Explicitly refresh vendored skills from current upstream sources
	@bash Skillsfile
	@$(MAKE) --no-print-directory skills-manifest
	@$(MAKE) --no-print-directory skills-audit
	@python3 scripts/check-skill-installation.py --locked-trees-only
	@$(MAKE) --no-print-directory skills-engine
	@$(MAKE) --no-print-directory skills-browser
	@git status --short -- Skillsfile agents/.skill-lock.json agents/skills agents/skills/README.md

hooks: ## Install local git hooks and diff drivers
	@git config --local core.hooksPath .githooks
	@chmod +x .githooks/*
	@echo "  ✓ git hooks path → .githooks/ (tracked, dotfiles-managed)"
	@git config --local diff.plist.textconv "plutil -p"
	@git config --local diff.plist.binary true
	@echo "  ✓ plist diff driver (.gitattributes wires *.plist → plist)"

hooks-check: ## Verify this checkout uses the tracked executable git hooks
	@bash scripts/check-hooks.sh

link: ## Apply symlinks from symlinks.tsv
	@bash scripts/link.sh

unlink: ## Remove only symlinks managed by symlinks.tsv
	@bash scripts/unlink.sh

brew: ## Install packages; confirm MAS interactively or defer it safely
	@$(MAKE) brew-base
	@$(MAKE) node
	@$(MAKE) brew-npm
	@DOTFILES="$(CURDIR)" bash scripts/brewfile.sh mas-optional

brew-without-mas: ## Install all non-App-Store Brewfile phases
	@$(MAKE) brew-base
	@$(MAKE) node
	@$(MAKE) brew-npm
	@echo "  - App Store phase deferred; after sign-in run: make brew-mas"

brew-base: ## Install Brewfile except npm and App Store entries
	@$(MAKE) --no-print-directory brew-core
	@$(MAKE) --no-print-directory brew-apps

brew-core: ## Install bootstrap taps, formulae, and uv tools
	@DOTFILES="$(CURDIR)" bash scripts/brewfile.sh core

brew-apps: ## Install selected APP_GROUPS; default all (resumable phase)
	@DOTFILES="$(CURDIR)" bash scripts/brewfile.sh apps
	@if python3 scripts/app_groups.py includes development; then \
		$(MAKE) --no-print-directory vscode-extensions && \
		$(MAKE) --no-print-directory grok-build-extensions; \
	fi

node: ## Install and activate the exact Node version from .node-version
	@DOTFILES="$(CURDIR)" bash scripts/setup-node.sh

brew-npm: ## Install pinned-Node npm globals and enable Corepack shims
	@DOTFILES="$(CURDIR)" bash scripts/brewfile.sh npm

brew-mas: ## Install only App Store apps after signing into the App Store
	@echo "Installing App Store apps (ensure the App Store is signed in)..."
	@DOTFILES="$(CURDIR)" bash scripts/brewfile.sh mas

shims: ## Create/repair node-stable + npx-stable shims from .node-version
	@bash scripts/link-node-shims.sh

brew-check: ## Check whether Brewfile entries are installed
	@DOTFILES="$(CURDIR)" bash scripts/brewfile.sh check

.PHONY: browse-install browse-check
browse-install: ## Install OpenCode's Mac Browse binary; browser pairing is manual
	@bash scripts/opencode-browse.sh install

browse-check: ## Verify the managed Mac config, executable and live Browse MCP connection
	@bash scripts/opencode-browse.sh check

macos: ## Apply interactive macOS defaults
	@bash macos/defaults.sh
	@bash scripts/touch-id-sudo.sh --apply

macos-user: ## Apply only non-privileged per-user macOS defaults
	@bash macos/defaults.sh --user-only

macos-dry-run: ## Preview macOS defaults without changing the machine
	@bash macos/defaults.sh --dry-run
	@bash scripts/touch-id-sudo.sh --dry-run

macos-check: ## Read back managed macOS defaults and Finder view policy
	@bash macos/defaults.sh --check
	@if [ "$(SKIP_FINDER_VIEWS)" != "1" ]; then python3 scripts/apply-finder-views.py --check; fi
	@bash scripts/touch-id-sudo.sh --check

touch-id-sudo: ## Idempotently enable Touch ID authentication for sudo
	@bash scripts/touch-id-sudo.sh --apply

touch-id-sudo-check: ## Check whether Touch ID authentication for sudo is enabled
	@bash scripts/touch-id-sudo.sh --check

dock: ## Restore Dock layout from macos/dock-backup.plist
	@bash macos/dock.sh

# terminal is NOT part of `make all` because `osascript ... to quit` would
# kill the parent shell when invoked from Terminal.app. Run manually from
# iTerm / Ghostty / VS Code integrated terminal, or accept that you'll need
# to reopen Terminal.app afterwards.
terminal: ## Import Terminal.app profiles (quits Terminal.app)
	@if [ -f apps/terminal/terminal.plist ]; then \
		osascript -e 'tell application "Terminal" to quit' 2>/dev/null || true; \
		defaults import com.apple.Terminal apps/terminal/terminal.plist && \
			echo "  ✓ Terminal.app profiles imported (reopen Terminal to see)"; \
	else \
		echo "  - apps/terminal/terminal.plist not found; skipping"; \
	fi

services: ## Install Automator Quick Actions into ~/Library/Services
	@set -e; \
		mkdir -p ~/Library/Services; \
		restore_service() { \
			rc=$$?; \
			trap - EXIT HUP INT TERM; \
			if [ ! -e "$$dest" ] && [ -e "$$old" ]; then \
				mv "$$old" "$$dest" || true; \
			fi; \
			rm -rf "$$tmp"; \
			exit "$$rc"; \
		}; \
		count=0; \
		for workflow in services/*.workflow; do \
			[ -e "$$workflow" ] || continue; \
			name=$$(basename "$$workflow"); \
			dest="$$HOME/Library/Services/$$name"; \
			tmp="$$HOME/Library/Services/.$$name.dotfiles-tmp"; \
			old="$$HOME/Library/Services/.$$name.dotfiles-old"; \
			rm -rf "$$tmp"; \
			if [ ! -e "$$dest" ] && [ -e "$$old" ]; then mv "$$old" "$$dest"; fi; \
			rm -rf "$$old"; \
			cp -R "$$workflow" "$$tmp"; \
			trap restore_service EXIT HUP INT TERM; \
			if [ -e "$$dest" ]; then mv "$$dest" "$$old"; fi; \
			mv "$$tmp" "$$dest"; \
			rm -rf "$$old"; \
			trap - EXIT HUP INT TERM; \
			echo "  ✓ $$name"; \
		count=$$((count + 1)); \
	done; \
	[ "$$count" -gt 0 ] || { echo "  ✗ no Automator workflows found" >&2; exit 1; }; \
	echo "Automator services installed ($$count)."; \
	if [ -x /System/Library/CoreServices/pbs ]; then /System/Library/CoreServices/pbs -update; fi; \
	echo "Enable restored actions in System Settings > General > Login Items & Extensions > Finder."; \
	echo "services-check compares workflow files; verify Finder menus separately."

services-check: ## Compare installed Automator workflows with the repo copies
	@bash scripts/check-services.sh

.PHONY: portless-service portless-service-check
portless-service: ## Install the macOS startup proxy for HTTPS .test previews
	@bash scripts/portless-service.sh install

portless-service-check: ## Check the Portless startup proxy on HTTPS port 443
	@bash scripts/portless-service.sh check

.PHONY: memwatch memwatch-check
memwatch: ## Log the top memory users whenever memory pressure rises (login agent)
	@bash scripts/memwatch.sh install

memwatch-check: ## Check the memwatch memory logger is running
	@bash scripts/memwatch.sh check

default-apps: ## Apply repo default-app policy from config/duti
	@bash scripts/apply-duti.sh

default-apps-check: ## Compare live default-app handlers with config/duti
	@bash scripts/check-duti.sh

capture-default-apps: ## Refresh config/duti from current handlers on this Mac
	@bash scripts/capture-duti.sh

doctor: ## Run read-only bootstrap preflight checks
	@bash scripts/doctor.sh

.PHONY: doctor-agents
doctor-agents: ## Check agent instruction bridges and client hook setup
	@bash scripts/doctor.sh agents

verify-bootstrap: ## Fail unless the post-vault Mac bootstrap is complete
	@$(MAKE) --no-print-directory rules-audit
	@$(MAKE) --no-print-directory skills
	@$(MAKE) --no-print-directory audit-apps
	@$(MAKE) --no-print-directory codex-rtk-check
	@$(MAKE) --no-print-directory claude-rtk-check
	@$(MAKE) --no-print-directory claude-settings-check
	@$(MAKE) --no-print-directory claude-rulebook-check
	@bash scripts/link.sh --check
	@$(MAKE) --no-print-directory services-check
	@$(MAKE) --no-print-directory portless-service-check
	@$(MAKE) --no-print-directory hooks-check
	@$(MAKE) --no-print-directory macos-check
	@$(MAKE) --no-print-directory default-apps-check
	@bash scripts/doctor.sh --strict

docs-audit: ## Check docs/scripts for typos when typos is installed
	@if command -v typos >/dev/null 2>&1; then \
		typos README.md AGENTS.md WINDOWS.md SECRETS-WINDOWS.md Makefile windows.mk install.sh install.ps1 scripts macos zsh powershell config hammerspoon bin git starship docs; \
	else \
		echo "  - typos not installed; run 'make brew' first"; \
	fi


.PHONY: test-public
test-public: test-agent-fixtures ## Run checkout-safe public bootstrap, recovery and preference fixtures
	@PYTHONPATH=tests python3 -B -m unittest $(patsubst tests/%.py,%,$(filter-out tests/test_claude_rulebook.py tests/test_agent_imports.py tests/test_agent_compare.py,$(wildcard tests/test_*.py)))

audit-apps: ## Scan app preference snapshots for secrets/local paths
	@bash scripts/audit-app-prefs.sh

apps-drift: ## Check app preference snapshots against current system state
	@bash scripts/audit-apps-drift.sh

backup: export DOTFILES_REVIEW_MAC_PREFERENCES ?= $(shell test -t 0 && echo 1 || echo 0)
ifeq ($(OVERRIDE),1)
backup: export DOTFILES_REVIEW_MAC_PREFERENCES := 0
endif
backup: ## Review app and system snapshot changes in a terminal; check the public macOS policy first
	@case "$(OVERRIDE)" in ""|0|1) ;; *) echo "OVERRIDE must be 0 or 1" >&2; exit 2 ;; esac
	@for d in .backup-rollback.*; do if [ -d "$$d" ] && [ ! -L "$$d" ] && [ -e "$$d/journal.jsonl" ]; then bash scripts/backup-apps.sh --recovery-check || exit 1; fi; done
	@$(MAKE) --no-print-directory macos-check SKIP_FINDER_VIEWS=1 || { echo "macOS preferences differ or could not be checked. Update policy or restore the saved value, then retry."; exit 1; }
	@OVERRIDE="$(OVERRIDE)" bash scripts/backup-apps.sh
	@if [ -f "$(HOME)/Library/Containers/com.sindresorhus.Dato/Data/Library/Preferences/com.sindresorhus.Dato.plist" ]; then $(MAKE) --no-print-directory backup-dato; else echo "Dato private capture skipped: launch Dato first; previous backup retained."; fi
	@if defaults read cc.ffitch.shottr >/dev/null 2>&1; then $(MAKE) --no-print-directory backup-shottr; else echo "Shottr private capture skipped: preferences unavailable; previous backup retained."; fi
	@if [ -d "$(HOME)/Library/Deskflow" ]; then $(MAKE) --no-print-directory backup-deskflow; else echo "Deskflow private capture skipped: configure Deskflow first; previous backup retained."; fi
	@$(MAKE) --no-print-directory backup-text-replacements

secrets-backup: ## Update vault; preserve baselines and fill capacity with verified snapshots
	@bash scripts/secrets-backup.sh --persistent

.PHONY: secrets-backup-portable
secrets-backup-portable: ## Publish a separate immutable APFS/UDZO recovery DMG
	@bash scripts/secrets-backup-portable.sh

secrets-backup-legacy: ## Append to the legacy mutable sparseimage vault
	@bash scripts/secrets-backup.sh

secrets-compat-fixtures: ## Create disposable APFS UDSP/UDZO compatibility images
	@bash scripts/secrets-format-compat.sh create

secrets-mount: ## Verify the persistent vault (or portable fallback) and browse read-only in Finder
	@bash scripts/secrets-mount.sh

secrets-mount-legacy: ## Open the preserved legacy sparseimage
	@bash scripts/secrets-mount-legacy.sh

secrets-health: ## Validate mounted vault snapshot freshness (day-2 check)
	@bash scripts/secrets-health.sh

secrets-restore: ## Read-only validation of the newest mounted vault snapshot
	@bash scripts/secrets-restore.sh --check

secrets-restore-apply: ## Restore ~/.secrets from the newest validated snapshot
	@bash scripts/secrets-restore.sh --apply

secrets-pass: ## Copy the local vault password from Keychain
	@bash scripts/secrets-pass.sh

secrets-pass-import: ## Import a recovered vault password into the local Keychain
	@bash scripts/secrets-pass-import.sh
endif

skills-runtime: ## Verify skill resources and the version-matched local Impeccable engine
	@python3 scripts/check-skill-installation.py --runtime
