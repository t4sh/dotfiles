"""Persistent-vault integrity fixtures; opt-in native Mac round trip uses fake data."""
import hashlib
from datetime import datetime, timedelta
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('vault_integrity', ROOT / 'scripts/vault-integrity.py')
vault = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vault)


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def snapshot(self, stamp):
        root = self.root / stamp
        (root / 'payload/secrets/empty').mkdir(parents=True)
        (root / 'payload/secrets/value').write_text(stamp)
        (root / vault.RECEIPT).write_text(json.dumps({'schema': 1, 'entries': vault.inventory(root)}))
        return root

    def test_modified_added_deleted_files_and_empty_directories_fail(self):
        for mutation in ['modified', 'added', 'deleted', 'empty-directory']:
            with self.subTest(mutation=mutation):
                root = self.snapshot(mutation)
                vault.check(root)
                file = root / 'payload/secrets/value'
                if mutation == 'modified': file.write_text('changed')
                elif mutation == 'added': (file.parent / 'extra').write_text('extra')
                elif mutation == 'deleted': file.unlink()
                else: (file.parent / 'empty').rmdir()
                with self.assertRaises(ValueError): vault.check(root)

    def test_corrupt_old_snapshot_blocks_retention_without_deletion(self):
        for i in range(7): self.snapshot(f'20260910-12000{i}')
        (self.root / '20260910-120000/payload/secrets/value').write_text('corrupt')
        result = subprocess.run(['python3', str(ROOT / 'scripts/vault-integrity.py'),
                                 'prune', str(self.root), '--keep', '5'], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'snapshot content differs', result.stderr)
        self.assertEqual(len(vault.snapshots(self.root)), 7)

    def test_retention_keeps_two_and_ignores_partial(self):
        for i in range(7): self.snapshot(f'20260910-12000{i}')
        (self.root / '.unfinished.partial').mkdir()
        subprocess.run(['python3', str(ROOT / 'scripts/vault-integrity.py'),
                        'prune', str(self.root), '--keep', '2'], check=True)
        self.assertEqual([p.name for p in vault.verified_snapshots(self.root)],
                         [f'20260910-12000{i}' for i in range(6, 4, -1)])
        self.assertTrue((self.root / '.unfinished.partial').exists())

    def test_space_retention_fills_capacity_and_preserves_baseline(self):
        baseline = self.snapshot('baselines/20260909-165053')
        for i in range(7): self.snapshot(f'20260910-12000{i}')
        # Each rolling snapshot occupies ten units; baseline/other use is
        # already subtracted from the available capacity.
        def usage(_):
            return SimpleNamespace(free=70 - 10 * len(vault.snapshots(self.root)))
        with patch.object(vault.shutil, 'disk_usage', side_effect=usage):
            vault.prune_space(self.root, 20)
        self.assertEqual([p.name for p in vault.snapshots(self.root)],
                         [f'20260910-12000{i}' for i in range(6, 1, -1)])
        self.assertTrue(baseline.exists())
        vault.check(baseline)

    def test_space_retention_keeps_all_when_room_is_available(self):
        for i in range(7): self.snapshot(f'20260910-12000{i}')
        with patch.object(vault.shutil, 'disk_usage', return_value=SimpleNamespace(free=100)):
            vault.prune_space(self.root, 20)
        self.assertEqual(len(vault.snapshots(self.root)), 7)

    def test_space_retention_refuses_to_delete_last_two(self):
        for i in range(2): self.snapshot(f'20260910-12000{i}')
        with patch.object(vault.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)):
            with self.assertRaises(ValueError): vault.prune_space(self.root, 20)
        self.assertEqual(len(vault.snapshots(self.root)), 2)

    def test_space_retention_verifies_every_receipt_before_deleting(self):
        for i in range(4): self.snapshot(f'20260910-12000{i}')
        (self.root / '20260910-120000/payload/secrets/value').write_text('bad')
        with patch.object(vault.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)):
            with self.assertRaises(ValueError): vault.prune_space(self.root, 20)
        self.assertEqual(len(vault.snapshots(self.root)), 4)

    def test_space_retention_supports_first_backup_and_explicit_cap(self):
        self.snapshot('20260910-120000')
        with patch.object(vault.shutil, 'disk_usage', return_value=SimpleNamespace(free=100)):
            vault.prune_space(self.root, 20)
            for i in range(1, 5): self.snapshot(f'20260910-12000{i}')
            vault.prune_space(self.root, 20, keep=2)
        self.assertEqual(len(vault.snapshots(self.root)), 2)

    def test_space_retention_rejects_invalid_policy_before_mutation(self):
        self.snapshot('20260910-120000')
        for reserve, minimum, cap in [(0, 2, None), (20, 0, None), (20, 2, 1)]:
            with self.subTest(reserve=reserve, minimum=minimum, cap=cap):
                with self.assertRaises(ValueError):
                    vault.prune_space(self.root, reserve, minimum, cap)
        self.assertEqual(len(vault.snapshots(self.root)), 1)

    def test_space_retention_pre_copy_floor_keeps_one(self):
        for i in range(4):
            self.snapshot(f'20260910-12000{i}')
        def usage(_):
            return SimpleNamespace(free=30 - 10 * len(vault.snapshots(self.root)))
        with patch.object(vault.shutil, 'disk_usage', side_effect=usage):
            vault.prune_space(self.root, 20, min_keep=1)
        self.assertEqual([p.name for p in vault.snapshots(self.root)],
                         ['20260910-120003'])

    def test_count_prune_requires_keep_before_mutation(self):
        self.snapshot('20260910-120000')
        result = subprocess.run(['python3', str(ROOT / 'scripts/vault-integrity.py'),
                                 'prune', str(self.root)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'prune requires --keep', result.stderr)
        self.assertEqual(len(vault.snapshots(self.root)), 1)

    def test_persistent_script_defaults_auto_retention_and_1g(self):
        script = (ROOT / 'scripts/secrets-backup.sh').read_text()
        self.assertIn('if (( PERSISTENT )); then KEEP="${DOTFILES_BACKUP_KEEP:-auto}"; fi', script)
        self.assertIn('if (( PERSISTENT )); then SIZE_CAP="${DOTFILES_VAULT_SIZE:-1g}"; fi', script)
        self.assertIn('--min-keep 1', script)
        self.assertIn('--min-keep 2', script)

    def test_sidecars_detect_changed_image(self):
        image = self.root / 'DotfilesSecrets.dmg'
        image.write_bytes(b'fixture image')
        vault.sidecars(image, ['20260910-120000'])
        vault.check_image(image)
        image.write_bytes(b'changed image')
        with self.assertRaises(ValueError): vault.check_image(image)

    def test_closed_image_health_detects_stale_corrupt_and_invalid_inventory(self):
        image = self.root / 'DotfilesSecrets.dmg'
        image.write_bytes(b'fixture image')
        now = datetime.now()
        for days, valid in [(0, True), (29, True), (31, False), (-25 / 24, True), (-27 / 24, False)]:
            with self.subTest(days=days):
                vault.sidecars(image, [(now - timedelta(days=days)).strftime('%Y%m%d-%H%M%S')])
                if valid:
                    vault.image_health(image, 30)
                else:
                    with self.assertRaises(ValueError): vault.image_health(image, 30)
        for names in ([], ['invalid'], ['20261301-000000']):
            vault.sidecars(image, names)
            with self.assertRaises(ValueError): vault.image_health(image, 30)
        vault.sidecars(image, [now.strftime('%Y%m%d-%H%M%S')])
        image.write_bytes(b'changed image')
        with self.assertRaises(ValueError): vault.image_health(image, 30)

    def test_unmounted_health_uses_destination_and_never_opens_image(self):
        image = self.root / 'DotfilesSecrets.dmg'
        image.write_bytes(b'fixture image')
        vault.sidecars(image, [datetime.now().strftime('%Y%m%d-%H%M%S')])
        state = self.root / 'state'
        state.mkdir()
        (state / 'backup.destination').write_text(str(self.root))
        env = {**os.environ, 'DOTFILES': str(ROOT), 'DOTFILES_LOCAL_DIR': str(state),
               'DOTFILES_RESTORE_SOURCE': str(self.root / 'unmounted')}
        env.pop('DOTFILES_BACKUP_DEST', None)
        before = {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        result = subprocess.run(['bash', str(ROOT / 'scripts/secrets-health.sh')],
                                env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('checksum verified', result.stdout)
        self.assertIn('replication and decryption are not established', result.stdout)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()})
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        portable = self.root / f'DotfilesSecrets-{stamp}.dmg'
        portable.write_bytes(b'portable fixture')
        vault.sidecars(portable, [stamp])
        metadata = json.loads(portable.with_suffix('.json').read_text())
        metadata.update(schema=1, snapshot=stamp, container='UDZO')
        del metadata['snapshots']
        portable.with_suffix('.json').write_text(json.dumps(metadata))
        with self.assertRaises(ValueError): vault.check_image(portable)
        vault.image_health(portable, 30)
        image.with_suffix('.sha256').unlink()
        result = subprocess.run(['bash', str(ROOT / 'scripts/secrets-health.sh'), '--published', str(self.root)],
                                env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        # A corrupt persistent set must not silently fall back. An absent one can.
        image.unlink()
        fallback = subprocess.run(['bash', str(ROOT / 'scripts/secrets-health.sh'), '--published', str(self.root)],
                                  env=env, capture_output=True, text=True)
        self.assertEqual(fallback.returncode, 0, fallback.stderr)

    def test_baseline_is_verified_but_never_pruned(self):
        baseline = self.snapshot('baselines/20260909-165053')
        for i in range(7): self.snapshot(f'20260910-12000{i}')
        subprocess.run(['python3', str(ROOT / 'scripts/vault-integrity.py'),
                        'prune', str(self.root), '--keep', '2'], check=True)
        self.assertEqual(len(vault.verified_snapshots(self.root)), 2)
        self.assertTrue(baseline.is_dir())
        (baseline / 'payload/secrets/value').write_text('damaged baseline')
        with self.assertRaises(ValueError): vault.verified_snapshots(self.root)

    def test_finder_metadata_does_not_invalidate_snapshot(self):
        root = self.snapshot('20260910-120000')
        (root / '.DS_Store').write_bytes(b'Finder state')
        (root / 'payload/secrets/.DS_Store').write_bytes(b'Finder state')
        vault.check(root)
        # Older imported receipts may include Finder metadata; tolerate its
        # removal/change while retaining every ordinary content check.
        receipt = json.loads((root / vault.RECEIPT).read_text())
        receipt['entries']['.DS_Store'] = 'old Finder metadata digest'
        (root / vault.RECEIPT).write_text(json.dumps(receipt))
        vault.check(root)
        (root / 'payload/secrets/value').write_text('real content changed')
        with self.assertRaises(ValueError): vault.check(root)

    def test_symlinks_rejected(self):
        root = self.snapshot('20260910-120000')
        (root / 'payload/secrets/link').symlink_to('/tmp')
        with self.assertRaises(ValueError): vault.check(root)

    def test_copy_checksum_follows_only_the_source_link(self):
        target = self.root / 'shell.env'
        target.write_bytes(b'first')
        source = self.root / 'env.sh'
        source.symlink_to(target)
        copied = self.root / 'saved-env.sh'
        shutil.copy2(source, copied)
        vault.check_copy(copied, source)
        target.write_bytes(b'other')
        os.utime(target, ns=(copied.stat().st_atime_ns, copied.stat().st_mtime_ns))
        with self.assertRaisesRegex(ValueError, 'differs from source'):
            vault.check_copy(copied, source)
        copied.unlink()
        copied.symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'contains a symlink'):
            vault.check_copy(copied, source)


@unittest.skipUnless(os.environ.get('DOTFILES_NATIVE_VAULT_TEST') == '1',
                     'opt-in native hdiutil fixture')
class NativeVaultTests(unittest.TestCase):
    def test_repeat_backup_identity_retention_browsing_and_failed_source(self):
        with tempfile.TemporaryDirectory(prefix='dotfiles-native-vault-') as temporary:
            root = Path(temporary).resolve()
            for name in ['state', 'secrets', 'destination', 'bin']:
                (root / name).mkdir()
            (root / 'secrets/value').write_bytes(b'fake data only\x00\xff')
            shell_env = root / 'secrets/config/env/shell.env'
            shell_env.parent.mkdir(parents=True)
            shell_env.write_bytes(b'fixture only\n')
            (root / 'secrets/env.sh').symlink_to(shell_env)
            excluded = root / 'secrets/node_modules/large-cache'
            excluded.parent.mkdir()
            with excluded.open('wb') as stream:
                for _ in range(8): stream.write(b'cache-data-xxxxx' * (1024 * 1024))

            # Canary Mail/Realm leaves FIFOs in the secrets tree. Both copy and
            # verification must skip these without mistaking notices for drift.
            os.mkfifo(root / 'secrets/runtime.note')
            (root / 'state/backup.manifest').write_text(str(root / 'secrets') + '\n')
            password = b'fixture-only-pass'
            (root / 'state/vault-recovery.confirmed').write_text(
                'passphrase_sha256=' + hashlib.sha256(password).hexdigest() + '\n')
            security = root / 'bin/security'
            security.write_text('#!/bin/sh\nprintf fixture-only-pass\n')
            security.chmod(0o700)
            # Exercise the stock macOS rsync even when Homebrew rsync is installed.
            (root / 'bin/rsync').symlink_to('/usr/bin/rsync')
            env = dict(os.environ, PATH=str(root / 'bin') + ':' + os.environ['PATH'],
                       DOTFILES_LOCAL_DIR=str(root / 'state'), DOTFILES_SECRETS_DIR=str(root / 'secrets'),
                       DOTFILES_BACKUP_DEST=str(root / 'destination'), DOTFILES_VAULT_SIZE='128m')
            image = root / 'destination/DotfilesSecrets.dmg'
            old_image = root / 'destination/DotfilesSecrets-20260901-120000.dmg'
            old_image.write_bytes(b'preserved old artifact')
            volume_ids = []
            for i in range(7):
                (root / 'secrets/value').write_bytes(bytes([i]) * (16 * 1024 * 1024))
                result = subprocess.run(['make', '-C', str(ROOT), 'secrets-backup'],
                                        env=env, text=True, capture_output=True, timeout=90)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(image.with_suffix(".json").exists(), result.stdout + result.stderr)
                self.assertEqual(stat.S_IMODE(image.stat().st_mode), 0o400)
                for suffix in ('.json', '.sha256'):
                    self.assertEqual(stat.S_IMODE(image.with_suffix(suffix).stat().st_mode), 0o600)
                vault.check_image(image)
                metadata = json.loads(image.with_suffix('.json').read_text())
                self.assertGreaterEqual(len(metadata['snapshots']), min(i + 1, 2))
                self.assertLessEqual(len(metadata['snapshots']), i + 1)
                if i > 1:
                    self.assertEqual(metadata['baselines'], ['20260909-165053'])
                # Use the default attachment mode, as for a Finder double-click.
                attachment = subprocess.run(['hdiutil', 'attach', str(image), '-stdinpass',
                                             '-nobrowse', '-mountpoint', str(root / 'browse'), '-plist'],
                                            input=password, capture_output=True, check=True)
                entities = plistlib.loads(attachment.stdout)['system-entities']
                device = next(e['dev-entry'] for e in entities if e.get('mount-point') == str(root / 'browse'))
                try:
                    info = subprocess.run(['diskutil', 'info', '-plist', device], capture_output=True, check=True)
                    volume_ids.append(plistlib.loads(info.stdout)['VolumeUUID'])
                    self.assertTrue(os.statvfs(root / 'browse').f_flag & os.ST_RDONLY)
                    vault.verified_snapshots(root / 'browse')
                    latest = vault.snapshots(root / 'browse')[0]
                    self.assertEqual((latest / 'payload/secrets/value').read_bytes(),
                                     (root / 'secrets/value').read_bytes())
                    for snapshot in vault.snapshots(root / 'browse'):
                        self.assertFalse((snapshot / 'payload/secrets/node_modules').exists())

                    if i == 0:
                        alias = latest / 'payload/secrets/env.sh'
                        self.assertFalse(alias.is_symlink())
                        self.assertEqual(alias.read_bytes(), shell_env.read_bytes())
                        blocked = subprocess.run(['/bin/bash', str(ROOT / 'scripts/secrets-backup.sh'), '--persistent'],
                                                 env=env, capture_output=True, timeout=90)
                        self.assertNotEqual(blocked.returncode, 0)
                        self.assertIn(b'eject the persistent vault', blocked.stderr)
                        self.assertTrue((root / 'browse').is_dir())
                finally:
                    subprocess.run(['hdiutil', 'detach', device], check=True, capture_output=True)
                vault.check_image(image)
                if i == 1:
                    # Seed a baseline like an older writable publication. The
                    # next backup must migrate it and reapply the 0400 mode.
                    image.chmod(0o600)
                    subprocess.run(['hdiutil', 'attach', str(image), '-stdinpass', '-nobrowse',
                                    '-mountpoint', str(root / 'browse')], input=password,
                                   capture_output=True, check=True)
                    try:
                        shutil.copytree(latest, root / 'browse/baselines/20260909-165053')
                        (latest / '.DS_Store').write_bytes(b'Finder fixture')
                    finally:
                        subprocess.run(['hdiutil', 'detach', str(root / 'browse')], check=True, capture_output=True)
                print(f'native snapshot {i + 1}: content, retention, read-only browsing passed', flush=True)
            self.assertLess(len(metadata['snapshots']), 7)
            self.assertEqual(len(set(volume_ids)), 1)
            self.assertEqual(old_image.read_bytes(), b'preserved old artifact')
            before_set = {suffix: vault.digest(image.with_suffix(suffix))
                          for suffix in ['.dmg', '.json', '.sha256']}
            (root / 'secrets/value').write_bytes(b'x' * (48 * 1024 * 1024))
            pressure = subprocess.run(['/bin/bash', str(ROOT / 'scripts/secrets-backup.sh'), '--persistent'],
                                      env=env, text=True, capture_output=True, timeout=90)
            self.assertNotEqual(pressure.returncode, 0, pressure.stdout + pressure.stderr)
            self.assertIn('free-space reserve', pressure.stderr)
            self.assertRegex(pressure.stdout, r'pruned [1-9]')
            self.assertEqual(before_set, {suffix: vault.digest(image.with_suffix(suffix))
                                         for suffix in before_set})
            (root / 'secrets/value').write_bytes(b'z' * (16 * 1024 * 1024))
            rsync = root / 'bin/rsync'
            rsync.unlink()
            # Corrupt only the copied alias. Size and mtime still match, and
            # the separately copied config/env/shell.env remains correct.
            rsync.write_text('#!/bin/bash\n/usr/bin/rsync "$@" || exit $?\n'
                             'if [[ $1 == -aL ]]; then\n'
                             '  alias="${!#}/env.sh"\n'
                             '  printf "changed only\\n" > "$alias"\n'
                             '  touch -r "$DOTFILES_SECRETS_DIR/config/env/shell.env" "$alias"\n'
                             'fi\n')
            rsync.chmod(0o700)
            try:
                changed = subprocess.run(['/bin/bash', str(ROOT / 'scripts/secrets-backup.sh'), '--persistent'],
                                         env=env, capture_output=True, timeout=90)
                self.assertNotEqual(changed.returncode, 0)
                self.assertIn(b'source changed or snapshot copy differs', changed.stderr)
                self.assertIn(b'snapshot copy differs from source', changed.stderr)
                self.assertEqual(before_set, {suffix: vault.digest(image.with_suffix(suffix))
                                             for suffix in before_set})
            finally:
                rsync.unlink()
            before = vault.digest(image)
            (root / 'state/backup.manifest').write_text(str(root / 'secrets') + '\n' + str(root / 'missing') + '\n')
            result = subprocess.run(['/bin/bash', str(ROOT / 'scripts/secrets-backup.sh'), '--persistent'],
                                    env=env, capture_output=True, timeout=90)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(before, vault.digest(image))
            self.assertFalse((root / 'state/secrets-backup.lock').exists())
            (root / 'state/backup.manifest').write_text(str(root / 'secrets') + '\n')
            # Deliberately allow writes to this disposable image to inject corruption.
            image.chmod(0o600)
            attachment = subprocess.run(['hdiutil', 'attach', str(image), '-stdinpass',
                                         '-nobrowse', '-mountpoint', str(root / 'browse'), '-plist'],
                                        input=password, capture_output=True, check=True)
            device = next(e['dev-entry'] for e in plistlib.loads(attachment.stdout)['system-entities']
                          if e.get('mount-point') == str(root / 'browse'))
            try:
                oldest = sorted(vault.snapshots(root / 'browse'))[0]
                (oldest / 'payload/secrets/value').write_text('fixture corruption')
            finally:
                subprocess.run(['hdiutil', 'detach', device], check=True, capture_output=True)
            damaged = vault.digest(image)
            blocked = subprocess.run(['/bin/bash', str(ROOT / 'scripts/secrets-backup.sh'), '--persistent'],
                                     env=env, capture_output=True, timeout=90)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn(b'snapshot content differs', blocked.stderr)
            self.assertEqual(damaged, vault.digest(image))
            self.assertFalse((root / 'state/secrets-backup.lock').exists())


if __name__ == '__main__':
    unittest.main()
