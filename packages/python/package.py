"""Stage the exported alias and empty prefix marker with the SDK's package tools."""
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
    # The SDK strips and inspects each export as a distinct ELF. Only python3 is a file.
    files = sdk_port.build(root, sdk, driver, work, {**project, "exports": ["python3"]}, args.archives, commands, inputs)
    stage = work / "stage"
    (stage / "lib/python3.15/lib-dynload").mkdir(parents=True)
    blob = sdk_project.pack(root, project, args.arch, files, stage)
    oap.admit_bytes("package", blob)
    record = oap.producer_record(blob, [root, tools, Path.cwd(), out, args.archives])
    record.update(app_sdk=app_sdk.package_target(sdk), project=inputs)
    oap.check_producer(filename, blob, record)
    database = work / "compile_commands.json"
    database.write_bytes(app_sdk.encoded(commands))
    app_build.publish(out, filename, blob, record, {
        stage / "bin/python": out / "bin/python", stage / "bin/python3": out / "bin/python3",
        work / "python3.debug": out / "symbols/python3.debug", database: out / database.name})
    print(out / "repo" / filename, record["sha256"])


if __name__ == "__main__":
    app_build.clean_environment()
    for profile in oksdk["profiles"](oksdk["arguments"]()):
        package(profile)
