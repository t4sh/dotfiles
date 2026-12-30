# Preserving files before cleanup

Read when the user chose to move, commit or stash a row. Keep the original until its preserved copy is verified. A same-filesystem rename has no second copy, so verify it at the destination.

## Move to Downloads

1. Create a new folder in Downloads named for the project and the session that created the file, or the date if that is unknown.
2. On the same filesystem, rename without overwriting. `mv -n` can skip silently, so confirm that the source is gone and the destination has the same content. This reclaims about zero bytes, so report it that way.
3. Across filesystems, copy into the new folder, compare relative paths and contents, recheck that the source is unchanged, then delete the source. On any mismatch keep it.

Use this for files outside Git. To keep a document in a repository instead, propose the destination checkout and relative path first.

## Commit

1. Follow the repository's own commit, staging and signing rules. Selecting "commit" authorizes the approved paths only, and never a push.
2. Inspect the paths for private data. Leave unrelated staged changes staged and out of the commit.
3. Compare the committed content with the original before removing any temporary copy.

## Stash

1. Stash only the selected paths, naming untracked files explicitly.
2. Record the new stash's object ID and verify its contents by path, including the untracked-files parent.
3. Leave existing stashes untouched. If conflicts or staged edits cannot be isolated, keep the files and report it.
