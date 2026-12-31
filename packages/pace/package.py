"""Stage the multicall alias with the SDK after checking its target ELF."""
import json
import os
from pathlib import Path
import runpy
import tempfile

# Use the SDK's profile selection and admission, including the toolchain and PPC frontend.
oksdk = runpy.run_path(Path(os.environ["OK_APP_SDK"]) / "bin/oksdk")
import app_build
import app_sdk
import oap
import sdk_guest
import sdk_port
import sdk_project


def package(args):
    sdk = oksdk["admit"](args)
    root, out = args.sdk.resolve(), args.out.resolve()
    if not args.toolchain or out.is_relative_to(root) or Path.cwd().is_relative_to(root):
        raise ValueError("set OK_APP_TOOLCHAIN and build outside the SDK")
    tools = args.toolchain.resolve()
    project = json.loads(Path("app.json").read_bytes())
    sdk_project.lint(root, project, args.arch)
    filename = oap.package_filename(project["name"], project["version"])
    inputs = {key: project[key] for key in ("name", "version", "license", "archives")}
    inputs.update(app_json_sha256=app_sdk.digest(Path("app.json")), recipe_sha256=app_sdk.digest(Path("recipe.py")))
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=out, prefix="port-"))
    driver = app_build.profile(root, sdk, tools, args.ppc_clang, work)
    commands = []
    # Only the regular file can pass the SDK strip and ELF checks.
    files = sdk_port.build(root, sdk, driver, work, {**project, "exports": ["paced"]}, args.archives, commands, inputs)
    stage = work / "stage"
    # Keep paced first for the guest tests and list the store commands alphabetically.
    blob = sdk_project.pack(root, {**project, "exports": sorted(project["exports"])}, args.arch, files, stage)
    oap.admit_bytes("package", blob)
    record = oap.producer_record(blob, [root, tools, Path.cwd(), out, args.archives])
    record.update(app_sdk=app_sdk.package_target(sdk), project=inputs)
    oap.check_producer(filename, blob, record)
    database = work / "compile_commands.json"
    database.write_bytes(app_sdk.encoded(commands))
    app_build.publish(out, filename, blob, record, {
        stage / "bin/pace-get": out / "bin/pace-get", stage / "bin/paced": out / "bin/paced",
        work / "paced.debug": out / "symbols/paced.debug", database: out / database.name})
    print(out / "repo" / filename, record["sha256"])


def test(args):
    # oksdk test would rebuild and try to strip the symlink. Test the published package in isolation.
    sdk = oksdk["admit"](args)
    project = json.loads(Path("app.json").read_bytes())
    name = oap.package_filename(project["name"], project["version"])
    record = json.loads((args.out / "records" / (name + ".json")).read_bytes())
    app_sdk.check_target(name, record, sdk)
    blob = (args.out / "repo" / name).read_bytes()
    oap.check_producer(name, blob, record)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "repo").mkdir()
        (work / "repo" / name).write_bytes(blob)
        sdk_guest.boot(args, project, work)


if __name__ == "__main__":
    app_build.clean_environment()
    for profile in oksdk["profiles"](oksdk["arguments"]()):
        if profile.command not in ("package", "test") or not profile.out:
            raise SystemExit("use package or test with --out DIR")
        if profile.command == "test":
            test(profile)
        else:
            package(profile)
