"""Read-only scope and built-in project findings before an audit."""

from . import c_config, c_engine, c_io, c_profile
from .profiles import PROFILE_TABLE


def preview(repo_root, *, full=False, profile=None):
    c_profile.validate_table(PROFILE_TABLE)
    with c_io.RepoRoot(repo_root) as repo:
        config = c_config.load_config(repo)
        c_engine._check_tolerated_paths(repo, config)
        c_profile.resolve(PROFILE_TABLE, profile, config.capability)
        entry = c_engine._check_entry(repo, config, profile, "full" if full else "incremental", PROFILE_TABLE)
        scope = entry.scope
        project_layer = "L-PROJECT" in entry.plan.enabledLayers
        return {
            "profileName": scope["profileName"],
            "mode": scope["mode"],
            "anchor": scope["anchor"]["runId"] if scope["anchor"] is not None else None,
            "changed": [row["path"] for row in scope["changed"]],
            "impacted": scope["impacted"],
            "projectLayer": project_layer,
            "checks": entry.checks,
            "projectChecksSkipped": len(config.facts["projectChecks"]) if project_layer else 0,
            "warnings": scope["warnings"],
            "entry": entry.notices,
            "ignoredNotTolerated": entry.ignored,
        }
