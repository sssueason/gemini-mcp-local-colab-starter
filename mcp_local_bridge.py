import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def safe_resolve(workspace_root: Path, rel_or_abs: str) -> Path:
    root = workspace_root.resolve()
    target = (root / rel_or_abs).resolve() if not os.path.isabs(rel_or_abs) else Path(rel_or_abs).resolve()
    if root != target and root not in target.parents:
        raise PermissionError(f"Path outside workspace boundary: {target}")
    return target


def tool_list_files(cfg: dict[str, Any], sub_dir: str = ".") -> list[str]:
    root = Path(cfg.get("workspace_root", "./sandbox_workspace"))
    root.mkdir(parents=True, exist_ok=True)
    target = safe_resolve(root, sub_dir)
    if not target.exists():
        return []
    return sorted(str(p.relative_to(root)) for p in target.rglob("*") if p.is_file())


def tool_read_file(cfg: dict[str, Any], rel_path: str) -> str:
    root = Path(cfg.get("workspace_root", "./sandbox_workspace"))
    target = safe_resolve(root, rel_path)
    return target.read_text(encoding="utf-8")


def tool_write_file(cfg: dict[str, Any], rel_path: str, content: str) -> str:
    root = Path(cfg.get("workspace_root", "./sandbox_workspace"))
    root.mkdir(parents=True, exist_ok=True)
    target = safe_resolve(root, rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return str(target.relative_to(root))


def tool_run_local_cmd(cfg: dict[str, Any], args_list: list[str], confirm: bool = True) -> dict[str, Any]:
    if cfg.get("require_confirmation_for_exec", True) and not confirm:
        raise PermissionError("Execution requires explicit confirmation.")
    if not args_list:
        raise ValueError("Empty command.")
    allowed = set(cfg.get("allowed_commands", []))
    cmd_name = Path(args_list[0]).name.lower()
    if cmd_name not in allowed and args_list[0] not in allowed:
        raise PermissionError(f"Command '{args_list[0]}' is not in allowed_commands: {sorted(allowed)}")

    root = Path(cfg.get("workspace_root", "./sandbox_workspace"))
    root.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        args_list,
        cwd=str(root.resolve()),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout[-4000:],
        "stderr": proc.stderr[-4000:],
    }


def run_colab_闭环(cfg: dict[str, Any], script_rel_path: str) -> dict[str, Any]:
    """Minimal template demonstrating headless Colab dispatch, bounded error-log retry, and cleanup."""
    colab_cfg = cfg.get("colab", {})
    max_retries = int(colab_cfg.get("max_retries", 2))
    auto_release = bool(colab_cfg.get("auto_release_on_finish", True))

    attempts = 0
    last_result: dict[str, Any] = {}
    while attempts <= max_retries:
        attempts += 1
        # Replace this local dry-run hook with your headless Colab runner command (avoid interactive drive.mount()).
        last_result = tool_run_local_cmd(cfg, ["python", script_rel_path], confirm=True)
        if last_result["returncode"] == 0:
            return {
                "status": "SUCCEEDED",
                "attempts": attempts,
                "released": auto_release,
                "result": last_result,
            }

    return {
        "status": "FAILED_AFTER_RETRIES",
        "attempts": attempts,
        "released": auto_release,
        "result": last_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal MCP local execution & Colab workflow helper.")
    parser.add_argument("--config", default="mcp.example.json", help="Path to MCP config JSON")
    parser.add_argument("--check-boundary", action="store_true", help="Verify workspace boundary and sample tools")
    parser.add_argument("--colab-demo", default="", help="Optional relative script path inside workspace_root to test loop")
    args = parser.parse_args()

    cfg = load_config(Path(args.config).resolve())
    token_env = cfg.get("auth", {}).get("token_env", "MCP_ACCESS_TOKEN")
    has_token = bool(os.environ.get(token_env, "").strip())

    print("MCP_SERVER:", cfg.get("server_name"), f"({cfg.get('host')}:{cfg.get('port')})")
    print("AUTH_TOKEN_ENV:", token_env, "SET:", has_token)
    print("WORKSPACE_ROOT:", str(Path(cfg.get("workspace_root", "./sandbox_workspace")).resolve()))

    if args.check_boundary:
        sample = tool_write_file(cfg, "hello.txt", "ready for Gemini Web/App MCP tool call\n")
        files = tool_list_files(cfg)
        content = tool_read_file(cfg, sample)
        print("SAMPLE_WRITTEN:", sample, "FILES:", files, "CONTENT:", content.strip())

    if args.colab_demo:
        out = run_colab_闭环(cfg, args.colab_demo)
        print("COLAB_LOOP_RESULT:", json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
