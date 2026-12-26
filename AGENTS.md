# NodeMesh compute entry point

NodeMesh manages infrastructure for external business projects. Read `docs/QUICKSTART.md`,
`docs/WORKSPACE.md` and `docs/OPERATIONS.md` for the operator workflow.

- Locate the private cluster inventory via `NODEMESH_CONFIG` or `cluster/machines.json` in this repository. The public example contains reserved documentation addresses.
- From a business project, invoke `mesh.py` using its absolute path. Use `health`, `status` and `storage` to refresh live information before scheduling work.
- Check scheduler records and actual NVML activity together. If fleet records are absent, failed or inconsistent with observed processes, investigate without duplicating tasks or restarting services.
- Use the business project's dstack task YAML with `submit --project-dir ... --task ...`. Existing fleet instances are reused. Keep the source revision, resolved configuration, input version, task ID and output location in the business project.
- Confirm image availability, intended Docker engine, workspace filesystem ID, free space and actual GPU needs. Multi-node jobs require a distributed program and a validated network.
- Use `sync` followed by `sync-verify` for model and dataset versions. The workspace alias maps each machine's own storage to `/work` in the supplied task examples. Requests targeting a different version use a different directory.
- Prefer the pre-existing scheduler and verified SSH host keys. Administrative registration, mounting, network configuration and runtime installation require an authorized operator.
- Keep credentials, real inventories, model/data files, runtime databases and logs out of this repository. Use only the relevant private inventory. Do not place management credentials inside task containers.
- Record any temporary remote deployment and verify its hashes and references before cleanup. Retain results, run logs and relevant source snapshots.
