# Mac recovery vault

Keep credentials and licensed exports under `~/.secrets/`, outside Git. Configure
the local backup manifest with `make secrets-manifest`, review its paths, and
select a destination folder when first running `make secrets-backup`.

The default backup updates `DotfilesSecrets.dmg`, an AES-256 encrypted APFS
UDRW image, retaining verified dated snapshots according to available
capacity. Each run edits a local encrypted copy, verifies copied content and
every retained snapshot, ejects and reopens the copy read-only, then publishes
the closed image and completion sidecars. Existing baselines under
`baselines/` are verified and never pruned.
Missing sources or damaged receipts stop publication and preserve the destination.

Before first backup, store the vault passphrase in an independently synchronized
password manager and verify recovery from another device. The login Keychain
item alone is not a recovery copy. `make secrets-pass` copies the local password;
`make secrets-pass-import` imports a recovered password into the local Keychain.
Only the operator can confirm that independent recovery storage is ready.

| Command | Purpose |
| --- | --- |
| `make secrets-backup` | Update the persistent image with capacity-based retention |
| `make secrets-backup-portable` | Publish a separate immutable compressed recovery DMG |
| `make secrets-backup-legacy` | Append to the preserved legacy sparseimage |
| `make secrets-mount` | Verify the image and open the read-only mounted volume in Finder, with a completed portable fallback |
| `make secrets-restore` | Check the newest mounted snapshot without restoring |
| `make secrets-restore-apply` | Explicitly replace the local secrets tree from that snapshot |

Eject the persistent vault before backup and leave it closed until publication
finishes. New persistent images have a fixed capacity of `1g` by default.
`DOTFILES_VAULT_SIZE` sets the initial capacity. Existing images keep their
capacity. Allow disk space for the destination, working copy and publication copy.

Default retention is automatic. Preserve baselines and at least the newest two
rolling snapshots once available, keep older snapshots while capacity permits,
and reserve space for two additional snapshots with 10% headroom.
`DOTFILES_BACKUP_KEEP` can cap rolling retention at an integer of at least two.
Use `auto` for capacity-based retention. All retained snapshots are verified
before pruning the oldest rolling snapshots from the working copy. If the
required snapshots and free-space reserve cannot fit, the backup stops and
preserves the published vault.

Successful persistent backups publish the image with owner-read-only mode
`0400` and both sidecars with mode `0600`. Downloaded and synced copies can
have different permissions. A writable Finder mount can change filesystem
metadata and invalidate the outer checksum.

Use `make secrets-mount` for browsing. It verifies the persistent image's
sidecars before attaching it read-only, checks both media and volume are
read-only and opens the mounted volume in Finder. When the persistent image is
absent, it selects a completed portable image and verifies its checksum.
If verification fails, stop and inspect recovery integrity before continuing.
Avoid opening the persistent DMG directly. A subsequent backup can recover a
valid image by checking all internal receipts before refreshing the sidecars.
Receipts ignore `.DS_Store` metadata and reject other added, changed or removed
payload files. The image, JSON metadata and checksum are published sequentially.
Cloud upload completion is controlled by the sync application.

On a replacement Mac, recover the independently stored password and set
`DOTFILES_BACKUP_DEST` to the folder holding the image and its sidecars. Run
`make secrets-mount`, unlock it, then `make secrets-restore` before choosing
`make secrets-restore-apply`. Restore checks available receipts and stages the
canonical payload before replacing `~/.secrets/`. Legacy snapshots without
receipts remain supported. Other absolute-path manifest mirrors require manual
recovery; they are not automatically restored over application data.

The Python fixtures use dummy files and never open a live vault. Disposable
native backup, read-only browsing and recovery checks cover the scripted
workflows. Independently verify actual recovery material and off-device
retrieval. Finder auto-unlock, older-macOS compatibility, cloud synchronization
and recovery of a production vault on another machine require separate
operator verification. Windows uses its independent `.tar.age` workflow
described in [SECRETS-WINDOWS.md](SECRETS-WINDOWS.md).
