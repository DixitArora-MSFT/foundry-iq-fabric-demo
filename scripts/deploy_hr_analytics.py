"""Prepare HR Fabric assets locally; --apply explicitly permits paid deployment."""

import argparse
import sys

import build_hr_analytics as hr
import deploy_support_semantic_model as deployment


def stage_files(workspace, lakehouse, *, deadline):
    storage = deployment.Api(
        "https://onelake.dfs.fabric.microsoft.com", "https://storage.azure.com/",
        deadline=deadline, headers={"x-ms-version": "2021-06-08"},
    )
    directory = f"{storage.base}/{workspace}/{lakehouse}/Files/hr-fixture"
    try:
        storage.request("PUT", directory + "?resource=directory")
    except deployment.ServiceError as error:
        if error.status != 409 or error.code != "PathAlreadyExists":
            raise
    for physical in hr.ALL_SCHEMAS:
        content = (hr.OUTPUT_DIR / "csv" / f"{physical}.csv").read_bytes()
        path = directory + f"/{physical}.csv"
        try:
            existing = storage.request("GET", path, raw_response=True)[2]
        except deployment.ServiceError as error:
            if error.status != 404 or error.code != "PathNotFound":
                raise
        else:
            if existing == content:
                continue
        storage.request("PUT", path + "?resource=file")
        storage.request("PATCH", path + "?action=append&position=0", content,
                        headers={"Content-Type": "application/octet-stream"})
        storage.request("PATCH", path + f"?action=flush&position={len(content)}")
        headers = storage.request("HEAD", path)[1]
        if int(headers.get("content-length", "-1")) != len(content):
            raise RuntimeError(f"OneLake CSV length verification failed: {physical}")
    print("Verified 50 corrected CSV files in OneLake staging.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true")
    action.add_argument("--pause", action="store_true")
    parser.add_argument("--connect-iq", action="store_true")
    parser.add_argument("--leave-active", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--lakehouse-only", action="store_true",
                        help="Use Lakehouse SQL directly; do not publish or query a Power BI model.")
    args = parser.parse_args()
    if (args.connect_iq or args.leave_active) and not args.apply:
        parser.error("--connect-iq/--leave-active require --apply.")
    if args.pause:
        deployment.pause_capacity()
        return
    data = hr.build_dataset()
    if args.apply:
        deployment.apply(args, data, profile=hr, stage_files=stage_files)
    else:
        print("Fabric publication is deferred; no capacity was created or resumed.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1) from None
