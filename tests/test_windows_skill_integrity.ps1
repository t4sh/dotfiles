# Check the real Windows skill CLI and the Git Bash staged-index contract.
#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
. (Join-Path $root 'scripts/lib/windows-common.ps1')
Assert-DotfilesWindows
$python = Resolve-DotfilesPython

Invoke-DotfilesNative (Join-Path $root 'bin/dot.cmd') @('skills')

Invoke-DotfilesNativeUtf8 $python @(
    '-B', (Join-Path $PSScriptRoot 'test_skill_installation.py'),
    'SkillInstallationTests.test_ignored_file_in_a_locked_skill_fails_until_tracked',
    'SkillInstallationTests.test_locked_tree_detects_missing_files_in_a_staged_export_and_fresh_checkout',
    'SkillInstallationTests.test_locked_tree_accepts_git_normalized_text_but_preserves_binary_bytes',
    'SkillInstallationTests.test_git_index_modes_preserve_paths_with_spaces_and_non_ascii_characters'
)

Invoke-DotfilesNativeUtf8 $python @(
    '-B', (Join-Path $PSScriptRoot 'test_checkout_guards.py'),
    'CheckoutGuardTests.test_skillsfile_check_uses_the_index_in_both_directions',
    'CheckoutGuardTests.test_held_reference_change_is_rejected_from_the_staged_tree',
    'CheckoutGuardTests.test_unheld_locked_tree_must_be_complete_in_the_index'
)
