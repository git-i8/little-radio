# Upload to GitHub (one branch only)

Repository: https://github.com/git-i8/little-radio

1. Extract the ZIP.
2. Open your GitHub repository, on its default `main` branch.
3. For an empty repo, use the upload-existing-file link on the empty repository page, or create a placeholder README first and then choose Add file → Upload files.
4. Drag all extracted files and folders into the upload area, preserving the folder structure. If the ZIP extraction created an outer folder, upload its contents, not that folder.
5. Commit to `main`. The repository root must contain `repository.yaml` and the `little_radio_audio/` directory. The directory must contain `config.yaml` and `Dockerfile`. No additional branch or Marketplace repository is needed.
6. Add https://github.com/git-i8/little-radio to Settings → Apps → Install app → Repositories in Home Assistant. Install Little Radio, start it, restart Home Assistant Core once, then confirm the discovered device.

For an old two-branch upload, replace the prior main branch layout with this layout (remove obsolete root `custom_components/` and `hacs.json` only if present). The old addon branch is no longer needed; stop using it. Keep backups if replacing an existing installation.
